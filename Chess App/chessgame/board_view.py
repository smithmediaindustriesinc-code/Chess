"""Draws the board and turns mouse actions into moves."""

import math

import chess
import pygame

from .engine import ROOT
from .theme import theme
from .widgets import draw_badge, draw_text

ASSETS = ROOT / "ASSETS"
BORDER = 5  # width of the black frame inside chess_board.png
PROMOTIONS = [chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT]

LAST_MOVE = (246, 214, 74, 120)
SELECTED = (98, 160, 70, 150)
CHECK = (220, 50, 50, 150)
TARGET = (60, 120, 40, 150)
HINTS = [(40, 110, 200, 210), (40, 110, 200, 130), (40, 110, 200, 80)]  # best move first
MARKED = (235, 70, 60, 170)
ARROW = (255, 160, 0, 200)
CHOICE = (235, 235, 235)
DRAG_DISTANCE = 5


class BoardView:
    LABELS = 24  # room for the coordinates on the left and bottom

    def __init__(self, session):
        self.session = session
        self.flipped = False
        self.hints = []
        self.arrows = []        # (from, to) squares drawn with the right mouse button
        self.marked = set()     # squares marked red with the right mouse button
        self._arrow_from = None  # where the right button went down
        self.view_board = None   # an earlier position to show instead of the game's
        self.edit_board = None   # a position being set up, pieces go anywhere
        self.held_piece = None   # piece picked from the setup palette, placed by clicking
        self._edit_drag = None   # (square it came from or None, piece) while dragging in setup
        self.badge = None        # (square, review label) drawn in the corner of a square
        self.selected = None
        self.promoting = None   # legal promotion moves waiting for a choice
        self._drag_start = None
        self._dragging = False
        self._was_selected = False
        self._board_image = pygame.image.load(ASSETS / "chess_board.png").convert()
        self._piece_images = {
            chess.Piece(kind, color): pygame.image.load(
                ASSETS / f"{side}_pieces" / f"{side}-{chess.piece_name(kind)}.png").convert_alpha()
            for color, side in ((chess.WHITE, "white"), (chess.BLACK, "black"))
            for kind in chess.PIECE_TYPES
        }
        self._drawn_for = None  # size and theme the images were prepared for

    # --- Layout ---

    def layout(self, left, top, space):
        """Fits the board and its labels into a square of the given size."""
        size = max(160, space - self.LABELS)
        self.rect = pygame.Rect(left + self.LABELS, top, size, size)
        if (size, theme.name) == self._drawn_for:
            return
        self._drawn_for = (size, theme.name)
        scale = size / self._board_image.get_width()
        self._inset = BORDER * scale
        self._square = (size - 2 * self._inset) / 8
        self._scaled_board = pygame.transform.smoothscale(self._board_image, (size, size))
        self._scaled_board.fill(theme.board_dim, special_flags=pygame.BLEND_RGB_MULT)
        pixels = round(self._square)
        self._scaled_pieces = {
            piece: pygame.transform.smoothscale(image, (pixels, pixels))
            for piece, image in self._piece_images.items()
        }

    def square_rect(self, square):
        column, row = chess.square_file(square), 7 - chess.square_rank(square)
        if self.flipped:
            column, row = 7 - column, 7 - row
        left = self.rect.left + self._inset + column * self._square
        top = self.rect.top + self._inset + row * self._square
        # Round both edges so neighbouring squares always meet exactly.
        x, y = round(left), round(top)
        return pygame.Rect(x, y, round(left + self._square) - x, round(top + self._square) - y)

    def square_at(self, position):
        column = math.floor((position[0] - self.rect.left - self._inset) / self._square)
        row = math.floor((position[1] - self.rect.top - self._inset) / self._square)
        if not (0 <= column < 8 and 0 <= row < 8):
            return None
        if self.flipped:
            column, row = 7 - column, 7 - row
        return chess.square(column, 7 - row)

    @property
    def board(self):
        """The position on screen."""
        if self.edit_board is not None:
            return self.edit_board
        if self.view_board is not None:
            return self.view_board
        return self.session.board

    @property
    def can_move(self):
        return self.edit_board is None and self.view_board is None and self.session.waiting_for_human

    # --- Choosing moves ---

    def reset(self):
        """Forget any half-made move, e.g. after the position changed."""
        self.selected = None
        self.promoting = None
        self._drag_start = None
        self._dragging = False

    def _targets(self):
        """Where the selected piece can go. In Chess960, castle by moving the king onto the rook."""
        targets = {}
        if self.selected is not None and self.can_move:
            for move in self.session.board.legal_moves:
                if move.from_square == self.selected:
                    targets.setdefault(move.to_square, []).append(move)
        return targets

    def _try_move(self, square):
        moves = self._targets().get(square)
        if not moves:
            return False
        if moves[0].promotion:
            self.promoting = moves
            self._drag_start = None
            self._dragging = False
        else:
            self.reset()
            self.session.human_move(moves[0])
        return True

    def _select(self, square):
        board = self.session.board
        own = square is not None and board.color_at(square) == board.turn
        self.selected = square if own and self.can_move else None

    def handle(self, event):
        if self.edit_board is not None:
            self._handle_edit(event)
        elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.reset()
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:
            self._start_mark(event.pos)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 3:
            self._finish_mark(event.pos)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self._press(event.pos)
        elif event.type == pygame.MOUSEMOTION and self._drag_start:
            if math.dist(event.pos, self._drag_start) >= DRAG_DISTANCE:
                self._dragging = True
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self._release(event.pos)

    def _press(self, position):
        if self.promoting:
            for move, rect in self._promotion_choices():
                if rect.collidepoint(position):
                    self.reset()
                    self.session.human_move(move)
                    return
            self.reset()
            return
        square = self.square_at(position)
        if square is not None:
            self.clear_marks()
            if self._try_move(square):
                return
        self._was_selected = square is not None and square == self.selected
        self._select(square)
        if self.selected is not None:
            self._drag_start = position

    def _release(self, position):
        if self._drag_start is None:
            return
        dragged = self._dragging
        self._drag_start, self._dragging = None, False
        if dragged:
            square = self.square_at(position)
            if square is not None:
                self._try_move(square)
        elif self._was_selected:
            self.selected = None

    # --- Right-click marks ---

    def clear_marks(self):
        self.arrows = []
        self.marked = set()
        self._arrow_from = None

    def _start_mark(self, position):
        if self._drag_start is not None:  # right-clicking puts a dragged piece back
            self.reset()
        elif not self.promoting:
            self._arrow_from = self.square_at(position)

    def _finish_mark(self, position):
        start, end = self._arrow_from, self.square_at(position)
        self._arrow_from = None  # the arrow appears only now, when the button is let go
        if start is None or end is None:
            return
        if start == end:
            self.marked ^= {start}
        elif (start, end) in self.arrows:  # drawing the same thing again removes it
            self.arrows.remove((start, end))
        else:
            self.arrows.append((start, end))

    # --- Setting up a position ---

    def _handle_edit(self, event):
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self._edit_press(event.pos)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self._edit_release(event.pos)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:
            square = self.square_at(event.pos)
            if square is not None:  # right-click takes a piece off
                self.edit_board.remove_piece_at(square)

    def _edit_press(self, position):
        square = self.square_at(position)
        if square is None:
            return
        board = self.edit_board
        if self.held_piece:
            if board.piece_at(square) == self.held_piece:
                board.remove_piece_at(square)
            else:
                board.set_piece_at(square, self.held_piece)
        elif board.piece_at(square):
            self._edit_drag = (square, board.piece_at(square))

    def start_palette_drag(self, piece):
        """A piece is being dragged in from the setup palette."""
        self._edit_drag = (None, piece)

    def _edit_release(self, position):
        if not self._edit_drag:
            return
        start, piece = self._edit_drag
        self._edit_drag = None
        end = self.square_at(position)
        if start == end:
            return
        if start is not None:  # dropping off the board removes the piece
            self.edit_board.remove_piece_at(start)
        if end is not None:
            self.edit_board.set_piece_at(end, piece)

    def _promotion_choices(self):
        size = round(self._square * 1.2)
        left = self.rect.centerx - 2 * size
        top = self.rect.centery - size // 2
        by_kind = {move.promotion: move for move in self.promoting}
        return [(by_kind[kind], pygame.Rect(left + i * size, top, size, size))
                for i, kind in enumerate(PROMOTIONS)]

    # --- Drawing ---

    def draw(self, surface):
        surface.blit(self._scaled_board, self.rect)
        self._draw_labels(surface)
        self._draw_highlights(surface)
        self._draw_pieces(surface)
        for move, color in reversed(list(zip(self.hints, HINTS))):
            self._draw_arrow(surface, move.from_square, move.to_square, color)
        for start, end in self.arrows:
            self._draw_arrow(surface, start, end, ARROW)
        if self.badge:
            square, label = self.badge
            rect = self.square_rect(square)
            radius = max(8, round(self._square * 0.17))
            draw_badge(surface, label, (rect.right - radius * 0.6, rect.top + radius * 0.6), radius)
        if self._edit_drag:
            image = self._scaled_pieces[self._edit_drag[1]]
            surface.blit(image, image.get_rect(center=pygame.mouse.get_pos()))
        if self._dragging and self.selected is not None:
            piece = self.board.piece_at(self.selected)
            if piece:
                image = self._scaled_pieces[piece]
                surface.blit(image, image.get_rect(center=pygame.mouse.get_pos()))
        if self.promoting:
            self._draw_promotion(surface)

    def _draw_labels(self, surface):
        for i in range(8):
            rank = self.square_rect(chess.square(7 if self.flipped else 0, i))
            draw_text(surface, str(i + 1), (self.rect.left - 12, rank.centery), 15, theme.muted,
                      anchor="center")
            file = self.square_rect(chess.square(i, 7 if self.flipped else 0))
            draw_text(surface, "abcdefgh"[i], (file.centerx, self.rect.bottom + 12), 15, theme.muted,
                      anchor="center")

    def _tint(self, surface, square, color):
        rect = self.square_rect(square)
        shade = pygame.Surface(rect.size, pygame.SRCALPHA)
        shade.fill(color)
        surface.blit(shade, rect)

    def _draw_highlights(self, surface):
        board = self.board
        if board.move_stack and self.edit_board is None:
            last = board.peek()
            self._tint(surface, last.from_square, LAST_MOVE)
            self._tint(surface, last.to_square, LAST_MOVE)
        if self.edit_board is None and board.is_check():
            self._tint(surface, board.king(board.turn), CHECK)
        if self.selected is not None:
            self._tint(surface, self.selected, SELECTED)
        for square in self.marked:
            self._tint(surface, square, MARKED)

    def _draw_pieces(self, surface):
        for square, piece in self.board.piece_map().items():
            if self._dragging and square == self.selected:
                continue
            if self._edit_drag and square == self._edit_drag[0]:
                continue
            image = self._scaled_pieces[piece]
            surface.blit(image, image.get_rect(center=self.square_rect(square).center))
        for square in self._targets():
            rect = self.square_rect(square)
            marker = pygame.Surface(rect.size, pygame.SRCALPHA)
            center = marker.get_rect().center
            if self.board.piece_at(square):
                pygame.draw.circle(marker, TARGET, center, rect.width * 0.46, max(3, rect.width // 14))
            else:
                pygame.draw.circle(marker, TARGET, center, rect.width * 0.15)
            surface.blit(marker, rect)

    def piece_image(self, piece):
        return self._scaled_pieces[piece]

    def _draw_arrow(self, surface, from_square, to_square, color):
        """Draws a straight arrow, or an L for a knight's move (the long leg first)."""
        start = pygame.Vector2(self.square_rect(from_square).center)
        end = pygame.Vector2(self.square_rect(to_square).center)
        shaft, head = self._square * 0.09, self._square * 0.22
        path = [start, end]
        if from_square in chess.SquareSet(chess.BB_KNIGHT_ATTACKS[to_square]):
            across, down = end - start
            corner = (end.x, start.y) if abs(across) > abs(down) else (start.x, end.y)
            path.insert(1, pygame.Vector2(corner))

        # One side of the outline; the other is its mirror image around the path.
        sides = [(b - a).normalize().rotate(90) * shaft for a, b in zip(path, path[1:])]
        along = (path[-1] - path[-2]).normalize()
        neck = end - along * self._square * 0.36
        outline = [(start, sides[0])]
        if len(path) == 3:
            outline.append((path[1], sides[0] + sides[1]))
        outline += [(neck, sides[-1]), (neck, along.rotate(90) * head)]
        points = [p + side for p, side in outline] + [end] + [p - side for p, side in reversed(outline)]
        layer = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        pygame.draw.polygon(layer, color, points)
        surface.blit(layer, (0, 0))

    def _draw_promotion(self, surface):
        shade = pygame.Surface(self.rect.size, pygame.SRCALPHA)
        shade.fill((0, 0, 0, 120))
        surface.blit(shade, self.rect)
        for move, rect in self._promotion_choices():
            pygame.draw.rect(surface, CHOICE, rect)
            pygame.draw.rect(surface, (0, 0, 0), rect, 1)
            image = self._scaled_pieces[chess.Piece(move.promotion, self.board.turn)]
            surface.blit(image, image.get_rect(center=rect.center))
