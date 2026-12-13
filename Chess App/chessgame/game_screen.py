"""The screen shown during a game: the board plus a side panel.

In every game the arrow keys step through earlier positions without undoing anything:
Left/Right one move, Up/Home to the start, Down/End back to the game.
"""

import chess
import pygame

from . import engine
from .board_view import BoardView
from .theme import theme
from .widgets import Button, draw_badge, draw_text, draw_wrapped

MARGIN = 20
MOVE_ROW = 26
WHITE_SIDE, DRAW_SIDE, BLACK_SIDE = (255, 255, 255), (160, 163, 168), (20, 20, 20)


class GameScreen:
    panel_width = 300

    def __init__(self, session, show_eval, leave, toggle_theme, recorder=None):
        self.session = session
        self.recorder = recorder   # saves the game after every move
        self.show_eval = show_eval
        self.remote = next((p for p in session.players.values() if p.is_remote), None)
        self.local_color = session.players[chess.WHITE].is_human
        self.board_view = BoardView(session)
        players = session.players
        self.board_view.flipped = players[chess.BLACK].is_human and not players[chess.WHITE].is_human
        self.hint_button = Button("Hint", self._ask_for_hint)
        self.undo_button = Button("Undo", self._undo)
        self.flip_button = Button("Flip board", self._flip)
        self.resign_button = Button("Resign", self._resign, confirm=True)
        self.menu_button = Button("Menu", leave)
        self.theme_button = Button("", toggle_theme)
        self.draw_button = Button("Offer draw", self._draw)
        if self.remote:  # no engine help or undo against a person elsewhere
            self.show_eval = show_eval = False
            self.rows = [[self.draw_button, self.resign_button],
                         [self.flip_button, self.theme_button], [self.menu_button]]
        else:
            self.rows = [[self.hint_button, self.undo_button], [self.flip_button, self.resign_button],
                         [self.menu_button, self.theme_button]]
        self._evaluator = None     # started only when a hint or the evaluation bar needs it
        self._evaluation = None
        self._evaluation_error = None
        self._hint_wanted = False
        self._scroll = 0           # rows scrolled up from the newest move
        self._move_rects = []      # (rect, number of moves played) for clicking the move list
        self.view_ply = None       # moves played in the position on screen, or None for now
        self._seen = list(session.board.move_stack)
        self._root = session.board.root()
        if show_eval:
            self._evaluate()

    @property
    def buttons(self):
        return [button for row in self.rows for button in row]

    @property
    def viewing(self):
        return self.view_ply is not None

    # --- Actions ---

    def _ask_for_hint(self):
        self._hint_wanted = True
        if self._evaluation is None and not self.show_eval:
            self._evaluate()

    def _undo(self):
        self.session.undo()

    def _flip(self):
        self.board_view.flipped = not self.board_view.flipped
        self.board_view.reset()

    def _resign(self):
        self.session.resign()
        self.board_view.reset()

    def _draw(self):
        self.session.offer_or_accept_draw(self.local_color)

    def _evaluate(self):
        if self._evaluation_error or (self.session.result and not self.viewing):
            return
        if self._evaluator is None:
            self._evaluator = engine.evaluation_worker()
        self._evaluator.request(self.board_view.board)

    # --- Looking at earlier positions ---

    def show_ply(self, ply):
        """Shows the position after `ply` moves; the latest position (or None) returns to the game."""
        total = len(self.session.board.move_stack)
        if ply is not None:
            ply = max(0, min(ply, total))
            if ply == total:
                ply = None
        if ply == self.view_ply:
            return
        self.view_ply = ply
        if ply is None:
            self.board_view.view_board = None
        else:
            board = self.session.board.copy()
            for _ in range(total - ply):
                board.pop()
            self.board_view.view_board = board
        self.board_view.reset()
        self.board_view.clear_marks()
        self._view_changed()

    def _view_changed(self):
        self.board_view.hints = []
        self._evaluation = None
        self._hint_wanted = False
        if self._evaluator:
            self._evaluator.cancel()
        if self.show_eval:
            self._evaluate()

    def _shown_ply(self):
        return len(self.session.board.move_stack) if self.view_ply is None else self.view_ply

    def _handle_key(self, key):
        """Arrow keys step through the game. Returns whether the key was used."""
        shown = self._shown_ply()
        steps = {pygame.K_LEFT: shown - 1, pygame.K_RIGHT: shown + 1,
                 pygame.K_UP: 0, pygame.K_HOME: 0, pygame.K_DOWN: None, pygame.K_END: None}
        if key not in steps:
            return False
        self.show_ply(steps[key])
        self._keep_move_visible()
        return True

    def _keep_move_visible(self):
        self._scroll_to = self._shown_ply()

    # --- Every frame ---

    def handle(self, event):
        if event.type == pygame.KEYDOWN and self._handle_key(event.key):
            return
        if event.type == pygame.MOUSEWHEEL:
            self._scroll = max(0, self._scroll + event.y)
            return
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if any(button.click(event.pos) for button in self.buttons):
                return
            for rect, ply in self._move_rects:
                if rect.collidepoint(event.pos):
                    self.show_ply(ply)
                    return
            if self.viewing and self.board_view.rect.collidepoint(event.pos):
                self.show_ply(None)  # clicking the board goes back to the game
                return
        self.board_view.handle(event)

    def update(self):
        self.session.update()
        self._record()
        if self.session.board.move_stack != self._seen:
            self._position_changed()
        self._update_evaluation()
        active = self.session.active
        self.hint_button.enabled = (self.session.waiting_for_human and not self._evaluation_error
                                    and not self.viewing)
        self.undo_button.enabled = self.session.undo_count() > 0
        self.resign_button.enabled = active
        self.menu_button.confirm = active and bool(self.session.sans or self.remote)
        offers = self.session.draw_offers
        self.draw_button.label = "Accept draw" if offers[not self.local_color] else "Offer draw"
        self.draw_button.enabled = active and not (
            offers[self.local_color] and not offers[not self.local_color])

    def _position_changed(self):
        old, self._seen = self._seen, list(self.session.board.move_stack)
        self._root = self.session.board.root()
        self.board_view.reset()
        self._scroll = 0
        if self.viewing:
            # Keep looking at the same earlier position, unless it was undone or replaced.
            if self._seen[:self.view_ply] != old[:self.view_ply]:
                self.view_ply = None
                self.board_view.view_board = None
                self.board_view.clear_marks()
                self._view_changed()
            elif self.view_ply >= len(self._seen):
                self.show_ply(None)
            return
        self.board_view.clear_marks()
        self._view_changed()

    def _update_evaluation(self):
        if self._evaluator and not self._evaluation_error:
            try:
                self._evaluation = self._evaluator.poll() or self._evaluation
            except Exception as error:
                self._evaluation_error = str(error)
        if self._hint_wanted and self._evaluation:
            self.board_view.hints = self._evaluation.best_moves
            self._hint_wanted = False

    def _record(self):
        if self.recorder:
            self.recorder.update(self.session)

    def close(self):
        self._record()
        self.session.close()
        if self._evaluator:
            self._evaluator.close()

    # --- Drawing ---

    def draw(self, surface):
        surface.fill(theme.background)
        width, height = surface.get_size()
        space = min(height - 2 * MARGIN, width - self.panel_width - 3 * MARGIN)
        self.board_view.layout(MARGIN, MARGIN, space)
        panel = pygame.Rect(self.board_view.rect.right + MARGIN, MARGIN, self.panel_width,
                            height - 2 * MARGIN)
        self._draw_panel(surface, panel)
        self.board_view.draw(surface)

    def _draw_panel(self, surface, panel):
        y = draw_text(surface, self._names(), panel.topleft, 15, theme.muted).bottom + 4
        y = self._draw_status(surface, panel, y)
        if self.show_eval:
            y = self._draw_evaluation(surface, panel.left, y, self._evaluation) + 10
        if self._evaluation_error:
            line = pygame.Rect(panel.left, y, panel.width, 0)
            y = draw_wrapped(surface, f"Hints stopped: {self._evaluation_error}", line, 15, theme.warning) + 8
        top_of_buttons = self._draw_buttons(surface, panel)
        self._draw_moves(surface, pygame.Rect(panel.left, y, panel.width, top_of_buttons - y - 12))

    def _draw_status(self, surface, panel, y):
        line = pygame.Rect(panel.left, y, panel.width, 0)
        color = theme.warning if self.session.error else theme.text
        y = draw_wrapped(surface, self._status(), line, 21, color, bold=True) + 8
        for note in self._notes():
            if note:
                line.top = y
                y = draw_wrapped(surface, note, line, 16, theme.accent, bold=True) + 8
        return y

    def _notes(self):
        return self._view_text(), self._offer_text(), self.recorder and self.recorder.problem

    def _names(self):
        players = self.session.players
        return f"{players[chess.WHITE].name} (White) vs {players[chess.BLACK].name} (Black)"

    def _status(self):
        session = self.session
        if session.error:
            return session.error
        if session.result:
            winner, reason = session.result
            if winner is None:
                return f"Draw by {reason}"
            return f"{chess.COLOR_NAMES[winner].title()} wins by {reason}"
        if not session.current.is_human:
            return session.current.waiting_text
        check = " (check)" if session.board.is_check() else ""
        return f"{chess.COLOR_NAMES[session.board.turn].title()} to move{check}"

    def _view_text(self):
        if not self.viewing:
            return None
        if self.view_ply == 0:
            where = "the start"
        else:
            where = f"move {self._move_name(self.view_ply - 1)}"
        return f"Looking back at {where}. Press Right or Down, or click the board, to return."

    def _move_name(self, ply):
        """e.g. "12. Nf3" or "12... Nc6" for the move with this index."""
        slot = ply + (self._root.turn == chess.BLACK)
        number = self._root.fullmove_number + slot // 2
        dots = "." if slot % 2 == 0 else "..."
        return f"{number}{dots} {self.session.sans[ply]}"

    def _offer_text(self):
        if not self.session.active or not self.remote:
            return None
        if self.session.draw_offers[not self.local_color]:
            return f"{self.remote.name} offers a draw. Making a move declines it."
        if self.session.draw_offers[self.local_color]:
            return "You offered a draw."
        return None

    def _draw_evaluation(self, surface, left, top, evaluation, waiting_text="Evaluating..."):
        bar = pygame.Rect(left, top, self.panel_width, 18)
        if evaluation is None or getattr(evaluation, "finished", False):
            pygame.draw.rect(surface, theme.line, bar)
            over = (self.session.result and not self.viewing) or evaluation is not None
            text = "Game over" if over else waiting_text
        else:
            wdl = evaluation.wdl
            white = round(bar.width * wdl.wins / wdl.total())
            black = round(bar.width * wdl.losses / wdl.total())
            pygame.draw.rect(surface, DRAW_SIDE, bar)
            pygame.draw.rect(surface, WHITE_SIDE, (bar.left, bar.top, white, bar.height))
            pygame.draw.rect(surface, BLACK_SIDE, (bar.right - black, bar.top, black, bar.height))
            chances = [round(100 * n / wdl.total()) for n in (wdl.wins, wdl.draws, wdl.losses)]
            text = "{}   White {}%  Draw {}%  Black {}%".format(score_text(evaluation.score), *chances)
        pygame.draw.rect(surface, theme.muted, bar, 1)
        return draw_text(surface, text, (left, bar.bottom + 4), 15, theme.muted).bottom

    def _draw_buttons(self, surface, panel, height=40):
        self.theme_button.label = "Light mode" if theme.name == "dark" else "Dark mode"
        gap = 8
        half = (panel.width - gap) // 2
        top = panel.bottom - len(self.rows) * (height + gap) + gap
        for r, row in enumerate(self.rows):
            width = panel.width if len(row) == 1 else half
            for c, button in enumerate(row):
                button.rect = pygame.Rect(panel.left + c * (half + gap), top + r * (height + gap),
                                          width, height)
                button.draw(surface)
        return top

    def _draw_moves(self, surface, rect, labels=None):
        """The list of moves. `labels` maps a move's index to its review label."""
        self._move_rects = []
        if rect.height < MOVE_ROW:
            return
        pygame.draw.rect(surface, theme.panel, rect, border_radius=6)
        pygame.draw.rect(surface, theme.line, rect, 1, border_radius=6)
        sans = self.session.sans
        offset = int(self._root.turn == chess.BLACK)  # a set-up position may start with Black
        total = (len(sans) + offset + 1) // 2
        fits = max(1, (rect.height - 12) // MOVE_ROW)
        wanted = getattr(self, "_scroll_to", None)
        if wanted is not None:  # scroll so the move being looked at is visible
            row = max(0, wanted - 1 + offset) // 2
            first = max(0, total - fits - self._scroll)
            if row < first:
                self._scroll = total - fits - row
            elif row >= first + fits:
                self._scroll = max(0, total - fits - (row - fits + 1))
            self._scroll_to = None
        self._scroll = min(self._scroll, max(0, total - fits))
        first = max(0, total - fits - self._scroll)
        shown = self._shown_ply() - 1
        column_width = (rect.width - 56) // 2
        for i, row in enumerate(range(first, min(total, first + fits))):
            y = rect.top + 6 + i * MOVE_ROW
            draw_text(surface, f"{self._root.fullmove_number + row}.", (rect.left + 12, y), 17, theme.muted)
            for column in range(2):
                ply = 2 * row + column - offset
                if not 0 <= ply < len(sans):
                    continue
                cell = pygame.Rect(rect.left + 50 + column * column_width, y - 1, column_width - 6,
                                   MOVE_ROW - 2)
                if ply == shown and self.viewing:
                    pygame.draw.rect(surface, theme.hover, cell, border_radius=4)
                    pygame.draw.rect(surface, theme.accent, cell, 1, border_radius=4)
                x = cell.left + 6
                label = labels.get(ply) if labels else None
                if label:
                    draw_badge(surface, label, (x + 8, cell.centery), 8)
                if labels is not None:
                    x += 20
                draw_text(surface, sans[ply], (x, y), 17)
                self._move_rects.append((cell, ply + 1))


def score_text(score):
    """Score from White's side, e.g. '+0.4' or 'White mates in 3'."""
    if score.is_mate():
        if score.mate() == 0:
            return "Checkmate"
        return f"{'White' if score.mate() > 0 else 'Black'} mates in {abs(score.mate())}"
    return f"{score.score() / 100:+.1f}"
