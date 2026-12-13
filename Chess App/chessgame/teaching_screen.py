"""Teaching mode: set up any position, let Stockfish play either side, and review every move live."""

import chess
import pygame

from . import review
from .game_screen import GameScreen
from .players import HumanPlayer, StockfishPlayer
from .theme import theme
from .widgets import Button, draw_badge, draw_text, draw_wrapped

PALETTE_CELL = 50
REVIEW_THINK_TIME = 0.6
TOP_ROW = 21
TOP_HEADER = 22
SUMMARY = 58          # height of the White/Black label counts
MOVES_AT_LEAST = 70   # keep room for a few rows of the move list

PROBLEMS = [  # what is wrong with a set-up position, most basic first
    (chess.STATUS_EMPTY, "The board is empty."),
    (chess.STATUS_NO_WHITE_KING, "White needs a king."),
    (chess.STATUS_NO_BLACK_KING, "Black needs a king."),
    (chess.STATUS_TOO_MANY_KINGS, "Each side can have only one king."),
    (chess.STATUS_PAWNS_ON_BACKRANK, "Pawns can't stand on the first or last row."),
    (chess.STATUS_TOO_MANY_WHITE_PAWNS, "White has more than 8 pawns."),
    (chess.STATUS_TOO_MANY_BLACK_PAWNS, "Black has more than 8 pawns."),
    (chess.STATUS_TOO_MANY_WHITE_PIECES, "White has more than 16 pieces."),
    (chess.STATUS_TOO_MANY_BLACK_PIECES, "Black has more than 16 pieces."),
    (chess.STATUS_OPPOSITE_CHECK, "The side that just moved can't be in check. Change who moves."),
    (chess.STATUS_TOO_MANY_CHECKERS, "That check can't happen in a real game."),
    (chess.STATUS_IMPOSSIBLE_CHECK, "That check can't happen in a real game."),
]


def problem_with(board):
    """Why a set-up position can't be played, or None if it can."""
    status = board.status()
    return next((text for flag, text in PROBLEMS if status & flag),
                None if status == chess.STATUS_VALID else "This position can't be played.")


def playable_copy(board):
    """The set-up position as a fresh game: castling allowed wherever king and rook are at home."""
    game = chess.Board(None)
    game.set_piece_map(board.piece_map())
    game.turn = board.turn
    game.set_castling_fen("KQkq")
    game.castling_rights = game.clean_castling_rights()
    return game


class TeachingScreen(GameScreen):
    panel_width = 360

    def __init__(self, session, settings, leave, toggle_theme, recorder=None, imported=None):
        super().__init__(session, False, leave, toggle_theme, recorder)
        self.imported = imported  # the ImportedGame being reviewed, if any
        self.settings = settings
        self.reviewer = review.Reviewer(REVIEW_THINK_TIME, settings.threads, 64, claimed_draws=not imported)
        self.editing = False
        self.show_arrows = True
        self._labels = {}         # (position before, move) -> review label
        self._found = {}          # labels() from last time,
        self._found_for = None    # and the positions and number of results it was made from
        self._pressed_piece = None  # palette piece the mouse went down on
        self._palette = []        # (rect, piece)

        self.setup_button = Button("Set up board", self._start_editing)
        self.start_button = Button("Start position", self._start_position)
        self.side_buttons = {color: Button("", lambda c=color: self._switch_side(c))
                             for color in chess.COLORS}
        self.undo_button = Button("Undo", self._take_back)
        self.arrows_button = Button("", self._toggle_arrows)
        self.play_rows = [
            [self.setup_button, self.start_button],
            [self.side_buttons[chess.WHITE], self.side_buttons[chess.BLACK]],
            [self.undo_button, self.flip_button],
            [self.arrows_button, self.hint_button],
            [self.menu_button, self.theme_button],
        ]
        self.hint_button.label = "Top move"
        self.clear_button = Button("Clear board", self._clear_board)
        self.turn_button = Button("", self._switch_turn)
        self.done_button = Button("Play from here", self._finish_editing, primary=True)
        self.cancel_button = Button("Cancel", self._cancel_editing)
        self.edit_rows = [
            [self.start_button, self.clear_button],
            [self.turn_button, self.flip_button],
            [self.cancel_button, self.done_button],
            [self.menu_button, self.theme_button],
        ]
        self.rows = self.play_rows
        self._want_reviews()
        if imported:
            self.show_ply(0)
            self._keep_move_visible()

    @property
    def _is_imported(self):
        """Still the imported game, rather than something played or set up after it."""
        return self.imported and self.session.board.move_stack == self.imported.board.move_stack

    # --- Who plays ---

    def _switch_side(self, color):
        if self.session.players[color].is_human:
            player = StockfishPlayer(self.settings.level_info(), self.settings.think_time,
                                     self.settings.threads, self.settings.hash_mb)
        else:
            player = HumanPlayer("You")
        self.session.set_player(color, player)
        self.board_view.reset()

    def _take_back(self):
        if self.session.undo_count():
            self.session.undo()  # back to your own move, past Stockfish's reply
        else:
            self.session.take_back()

    def _toggle_arrows(self):
        self.show_arrows = not self.show_arrows

    def _ask_for_hint(self):
        analysis = self.reviewer.get(self.board_view.board)
        if analysis and analysis.lines:
            self.board_view.hints = analysis.best_moves[:1]

    def _start_position(self):
        if self.editing:
            self.board_view.edit_board = chess.Board()
        else:
            self._restart(chess.Board())

    def _restart(self, board):
        self.session.restart(board)
        self.view_ply = None
        self.board_view.view_board = None
        self._seen = None  # forces _position_changed
        self.update_position()

    def update_position(self):
        if self.session.board.move_stack != self._seen:
            self._position_changed()

    # --- Setting up a position ---

    def _start_editing(self):
        shown = self.board_view.board
        board = chess.Board(None)
        board.set_piece_map(shown.piece_map())
        board.turn = shown.turn
        self.session.current.cancel_turn()  # Stockfish waits while you set up
        self.editing = True
        self.board_view.reset()
        self.board_view.clear_marks()
        self.board_view.hints = []
        self.board_view.badge = None
        self.board_view.edit_board = board
        self.rows = self.edit_rows

    def _stop_editing(self):
        self.editing = False
        self.board_view.edit_board = None
        self.board_view.held_piece = None
        self.board_view._edit_drag = None
        self.rows = self.play_rows

    def _cancel_editing(self):
        self._stop_editing()
        if self.session.active:
            self.session.current.start_turn(self.session.board)  # Stockfish carries on

    def _finish_editing(self):
        board = self.board_view.edit_board
        if problem_with(board):
            return
        self._stop_editing()
        self._restart(playable_copy(board))

    def _clear_board(self):
        self.board_view.edit_board.clear()

    def _switch_turn(self):
        board = self.board_view.edit_board
        board.turn = not board.turn

    # --- Review ---

    def _positions(self):
        """Every position in the game, from the start."""
        board = self.session.board.root()
        positions = [board.copy()]
        for move in self.session.board.move_stack:
            board.push(move)
            positions.append(board.copy())
        return positions

    def _want_reviews(self):
        positions = self._positions()
        shown = self._shown_ply()
        # The position on screen and the move that led to it, then onwards, then backwards.
        order = [positions[shown], positions[max(0, shown - 1)]] + positions[shown:] + positions[:shown][::-1]
        self.reviewer.want(order)
        self._all_positions = positions

    def _view_changed(self):
        super()._view_changed()
        self._want_reviews()

    def _position_changed(self):
        super()._position_changed()
        self._want_reviews()

    def label_for(self, ply):
        """The review label of move number `ply` (from 0), once both positions are analysed."""
        positions = self._all_positions
        if ply + 1 >= len(positions):
            return None
        before = positions[ply]
        move = self.session.board.move_stack[ply]
        key = (review.position_key(before), move)
        if key not in self._labels:
            first = self.reviewer.get(before)
            second = self.reviewer.get(positions[ply + 1])
            if not (first and second):
                return None
            self._labels[key] = review.classify(before, move, first, second)
        return self._labels[key]

    def labels(self):
        """Every label so far. Worked out again only when there are new moves or new results."""
        state = self._all_positions, self.reviewer.count
        if self._found_for is None or self._found_for[0] is not state[0] or self._found_for[1] != state[1]:
            self._found = {}
            for ply in range(len(self.session.sans)):
                label = self.label_for(ply)
                if label:
                    self._found[ply] = label
            self._found_for = state
        return self._found

    # --- Every frame ---

    def handle(self, event):
        if self.editing:
            self._handle_editing(event)
            return
        super().handle(event)

    def _handle_editing(self, event):
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if any(button.click(event.pos) for button in self.buttons):
                return
            for rect, piece in self._palette:
                if rect.collidepoint(event.pos):
                    self._pressed_piece = piece
                    self.board_view.start_palette_drag(piece)
                    return
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1 and self._pressed_piece:
            piece, self._pressed_piece = self._pressed_piece, None
            for rect, palette_piece in self._palette:
                if rect.collidepoint(event.pos) and palette_piece == piece:
                    # A click on the palette picks the piece up for placing by clicking.
                    self.board_view._edit_drag = None
                    held = self.board_view.held_piece
                    self.board_view.held_piece = None if held == piece else piece
                    return
        self.board_view.handle(event)

    def update(self):
        if self.editing:
            board = self.board_view.edit_board
            self.turn_button.label = f"{chess.COLOR_NAMES[board.turn].title()} to move"
            self.done_button.enabled = problem_with(board) is None
            return
        super().update()
        self.undo_button.enabled = bool(self.session.board.move_stack)
        self.hint_button.enabled = not self.reviewer.error
        self.arrows_button.label = f"Best arrows: {'On' if self.show_arrows else 'Off'}"
        for color, button in self.side_buttons.items():
            who = "You" if self.session.players[color].is_human else "Stockfish"
            button.label = f"{chess.COLOR_NAMES[color].title()}: {who}"
        analysis = self.reviewer.get(self.board_view.board)
        if self.show_arrows:
            self.board_view.hints = analysis.best_moves[:3] if analysis else []
        shown = self._shown_ply()
        label = self.label_for(shown - 1) if shown else None
        self.board_view.badge = (self.session.board.move_stack[shown - 1].to_square, label) \
            if label else None

    def close(self):
        super().close()
        self.reviewer.close()

    # --- Drawing ---

    def _names(self):
        return ("Imported: " if self._is_imported else "Teaching: ") + super()._names()

    def _view_text(self):
        if self._is_imported:
            return None if self.view_ply else "Use the arrow keys, or click a move, to step through the game."
        return super()._view_text()

    def _notes(self):
        if self._is_imported:
            total, done = len(self.session.sans), len(self.labels())
            if done < total and not self.reviewer.error:
                return f"Reviewed {done} of {total} moves...", *super()._notes()
        return super()._notes()

    def _status(self):
        if self.editing:
            return "Set up the position"
        if self._is_imported and self.imported.ending and not (self.session.result or self.session.error):
            return self.imported.ending  # e.g. by resignation, which the board doesn't show
        return super()._status()

    def _draw_panel(self, surface, panel):
        if self.editing:
            self._draw_editing_panel(surface, panel)
            return
        y = draw_text(surface, self._names(), panel.topleft, 15, theme.muted).bottom + 4
        y = self._draw_status(surface, panel, y)
        shown = self.board_view.board
        analysis = self.reviewer.get(shown)
        waiting = "Stockfish is reviewing..."
        if self.reviewer.error:
            waiting = f"Review stopped: {self.reviewer.error}"
        y = self._draw_evaluation(surface, panel.left, y, analysis, waiting) + 8
        y = self._draw_verdict(surface, panel, y, shown) + 6
        # In a small window: shorter buttons, then fewer top moves, then no summary.
        top_of_buttons = self._draw_buttons(surface, panel, 40 if panel.height >= 680 else 34)
        room = top_of_buttons - y
        rows = 5 if room >= TOP_HEADER + 5 * TOP_ROW + SUMMARY + MOVES_AT_LEAST else 3
        y = self._draw_top_moves(surface, panel, y, shown, analysis, rows) + 10
        summary_top = top_of_buttons
        if top_of_buttons - y >= SUMMARY + MOVES_AT_LEAST:
            summary_top = self._draw_summary(surface, panel, top_of_buttons)
        self._draw_moves(surface, pygame.Rect(panel.left, y, panel.width, summary_top - y - 8),
                         self.labels())

    def _draw_verdict(self, surface, panel, y, shown):
        """What the last move shown was, e.g. "14. Qxd5 is a blunder. Best was Nf3."."""
        ply = self._shown_ply() - 1
        if ply < 0:
            return y
        label = self.label_for(ply)
        name = self._move_name(ply)
        if label is None:
            text = f"{name}: reviewing..."
        else:
            text = f"{name} is {_a(label[0])}."
            before = self._all_positions[ply]
            analysis = self.reviewer.get(before)
            best = analysis.lines[0].move if analysis and analysis.lines else None
            if best and best != self.session.board.move_stack[ply] and label not in (
                    review.BRILLIANT, review.GREAT, review.BEST):
                text += f" Best was {before.san(best)}."
            draw_badge(surface, label, (panel.left + 10, y + 11), 10)
        line = pygame.Rect(panel.left + (24 if label else 0), y, panel.width - 24, 0)
        return draw_wrapped(surface, text, line, 16, label[2] if label else theme.muted, bold=True)

    def _draw_top_moves(self, surface, panel, y, shown, analysis, rows=5):
        draw_text(surface, "Stockfish's top moves", (panel.left, y), 15, theme.muted, bold=True)
        y += TOP_HEADER
        box = pygame.Rect(panel.left, y, panel.width, rows * TOP_ROW + 10)
        pygame.draw.rect(surface, theme.panel, box, border_radius=6)
        pygame.draw.rect(surface, theme.line, box, 1, border_radius=6)
        if analysis is None or not analysis.lines:
            text = "Game over" if analysis else "Thinking..."
            draw_text(surface, text, (box.left + 12, box.top + 8), 16, theme.muted)
            return box.bottom
        half = box.width // 2
        for i, line in enumerate(analysis.lines[:2 * rows]):
            x = box.left + 10 + (i // rows) * half
            row_y = box.top + 5 + (i % rows) * TOP_ROW
            draw_text(surface, f"{i + 1}.", (x, row_y), 15, theme.muted)
            draw_text(surface, shown.san(line.move), (x + 26, row_y), 15, bold=i == 0)
            draw_text(surface, short_score(line.score), (x + half - 22, row_y), 15, theme.muted,
                      anchor="topright")
        return box.bottom

    def _draw_summary(self, surface, panel, bottom):
        """How many of each label each side has, just above the buttons. Returns its top."""
        labels = self.labels()
        counts = {color: {} for color in chess.COLORS}
        root_turn = self._root.turn
        for ply, label in labels.items():
            color = root_turn if ply % 2 == 0 else not root_turn
            counts[color][label] = counts[color].get(label, 0) + 1
        top = bottom - 2 * 24 - 10
        for row, color in enumerate((chess.WHITE, chess.BLACK)):
            y = top + row * 24
            draw_text(surface, chess.COLOR_NAMES[color].title(), (panel.left, y + 2), 15, theme.muted)
            x = panel.left + 50
            for label in review.LABELS:
                count = counts[color].get(label)
                if not count:
                    continue
                draw_badge(surface, label, (x + 9, y + 11), 9)
                x = draw_text(surface, str(count), (x + 21, y + 2), 15).right + 8
        return top

    def _draw_editing_panel(self, surface, panel):
        y = draw_text(surface, "Teaching", panel.topleft, 15, theme.muted).bottom + 4
        y = draw_text(surface, "Set up the position", (panel.left, y), 21, bold=True).bottom + 8
        line = pygame.Rect(panel.left, y, panel.width, 0)
        y = draw_wrapped(surface, "Drag pieces anywhere. Drag one off the board or right-click it "
                         "to remove it. Click a piece below, then click squares to place it.",
                         line, 15, theme.muted) + 10
        self._palette = []
        for row, color in enumerate((chess.WHITE, chess.BLACK)):
            for column, kind in enumerate((chess.KING, chess.QUEEN, chess.ROOK, chess.BISHOP,
                                           chess.KNIGHT, chess.PAWN)):
                piece = chess.Piece(kind, color)
                rect = pygame.Rect(panel.left + column * (PALETTE_CELL + 6), y + row * (PALETTE_CELL + 6),
                                   PALETTE_CELL, PALETTE_CELL)
                held = self.board_view.held_piece == piece
                pygame.draw.rect(surface, theme.hover if held else theme.panel, rect, border_radius=6)
                pygame.draw.rect(surface, theme.accent if held else theme.line, rect,
                                 3 if held else 1, border_radius=6)
                image = pygame.transform.smoothscale(self.board_view.piece_image(piece),
                                                     (PALETTE_CELL - 6, PALETTE_CELL - 6))
                surface.blit(image, image.get_rect(center=rect.center))
                self._palette.append((rect, piece))
        y += 2 * (PALETTE_CELL + 6) + 8
        problem = problem_with(self.board_view.edit_board)
        line.top = y
        draw_wrapped(surface, problem or "Ready to play.", line, 16,
                     theme.warning if problem else theme.accent, bold=True)
        self._draw_buttons(surface, panel)


def short_score(score):
    """Score from White's side in a few letters: "+0.4", "M3" (White mates), "-M3" (Black mates)."""
    if score.is_mate():
        return f"{'' if score.mate() > 0 else '-'}M{abs(score.mate())}"
    return f"{score.score() / 100:+.1f}"


def _a(word):
    """ "a blunder", "an inaccuracy", "the best move", "a brilliant move"."""
    if word == "Best":
        return "the best move"
    if word in ("Brilliant", "Great", "Excellent", "Good"):
        word = f"{word.lower()} move"
        return f"{'an' if word[0] in 'aeiou' else 'a'} {word}"
    return f"{'an' if word[0] in 'AEIOU' else 'a'} {word.lower()}"
