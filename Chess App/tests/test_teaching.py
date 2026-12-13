"""Teaching mode, the move review, looking back with the arrow keys, and arrows on release."""

import unittest

import chess
import chess.engine
import pygame

from chessgame import review
from chessgame.review import Analysis, Line
from chessgame.teaching_screen import playable_copy, problem_with
from tests import test_screens  # not imported by name, so its tests don't run twice here


def line(uci, white_points):
    """A Stockfish line whose chances for White are `white_points` (0 to 1)."""
    wins = round(1000 * white_points)
    return Line(chess.Move.from_uci(uci), chess.engine.Cp(0), chess.engine.Wdl(wins, 0, 1000 - wins))


def analysis(*lines):
    return Analysis(list(lines), lines[0].wdl.expectation(), lines[0].score, lines[0].wdl)


AFTER = analysis(line("a7a6", 0.5))  # only used when the move isn't in the first list


class LabelTests(unittest.TestCase):
    def label(self, move, before, after=AFTER, fen=chess.STARTING_FEN):
        return review.classify(chess.Board(fen), chess.Move.from_uci(move), before, after)

    def test_labels_by_how_much_was_lost(self):
        before = analysis(line("e2e4", 0.60), line("d2d4", 0.59), line("g1f3", 0.56),
                          line("c2c4", 0.52), line("b1c3", 0.45), line("f2f3", 0.30))
        self.assertEqual(self.label("e2e4", before), review.BEST)
        self.assertEqual(self.label("d2d4", before), review.EXCELLENT)
        self.assertEqual(self.label("g1f3", before), review.GOOD)
        self.assertEqual(self.label("c2c4", before), review.INACCURACY)
        self.assertEqual(self.label("b1c3", before), review.MISTAKE)
        self.assertEqual(self.label("f2f3", before), review.BLUNDER)

    def test_move_outside_the_list_uses_the_next_position(self):
        before = analysis(line("e2e4", 0.6))
        after = analysis(line("e7e5", 0.15))  # White's chances after the move
        self.assertEqual(self.label("g2g4", before, after), review.BLUNDER)

    def test_black_moves_are_judged_from_blacks_side(self):
        fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
        before = analysis(line("c7c5", 0.45), line("d7d5", 0.47), line("f7f6", 0.75))
        self.assertEqual(self.label("c7c5", before, fen=fen), review.BEST)
        self.assertEqual(self.label("f7f6", before, fen=fen), review.BLUNDER)

    def test_lost_anyway_still_tells_moves_apart(self):
        def lost(uci, pawns):  # White has no chances left whatever it plays
            return Line(chess.Move.from_uci(uci), chess.engine.Cp(round(pawns * 100)),
                        chess.engine.Wdl(0, 0, 1000))
        before = analysis(lost("e2e4", -9), lost("d2d4", -9.05), lost("g1f3", -9.5), lost("a2a4", -12))
        self.assertEqual(self.label("e2e4", before), review.BEST)
        self.assertEqual(self.label("d2d4", before), review.BEST)   # as good as Stockfish's choice
        self.assertEqual(self.label("g1f3", before), review.EXCELLENT)
        self.assertEqual(self.label("a2a4", before), review.GOOD)   # three pawns worse

    def test_great_when_every_other_move_is_much_worse(self):
        before = analysis(line("e2e4", 0.5), line("d2d4", 0.2))
        self.assertEqual(self.label("e2e4", before), review.GREAT)

    def test_taking_back_is_not_great(self):
        board = chess.Board("4k3/8/8/8/1b6/2N5/1P6/4K3 b - - 0 1")
        board.push_uci("b4c3")  # Black's bishop takes the knight...
        before = analysis(line("b2c3", 0.5), line("e1d2", 0.2))
        # ...and taking back is clearly the only good move, but too obvious to be "great".
        self.assertEqual(review.classify(board, chess.Move.from_uci("b2c3"), before, AFTER), review.BEST)

    def test_brilliant_needs_a_real_sacrifice(self):
        board = chess.Board("6k1/8/5p2/8/8/8/8/4R1K1 w - - 0 1")
        sacrifice = chess.Move.from_uci("e1e5")  # the f6 pawn can take the rook for free
        self.assertTrue(review.is_sacrifice(board, sacrifice))
        self.assertFalse(review.is_sacrifice(board, chess.Move.from_uci("g1g2")))
        before = analysis(line("e1e5", 0.6), line("g1g2", 0.58))
        self.assertEqual(review.classify(board, sacrifice, before, AFTER), review.BRILLIANT)
        # Already completely winning: just the best move.
        before = analysis(line("e1e5", 0.99), line("g1g2", 0.98))
        self.assertEqual(review.classify(board, sacrifice, before, AFTER), review.BEST)
        # Losing after it: not brilliant either.
        before = analysis(line("e1e5", 0.3), line("g1g2", 0.29))
        self.assertEqual(review.classify(board, sacrifice, before, AFTER), review.BEST)

    def test_what_counts_as_a_sacrifice(self):
        board = chess.Board("6k1/8/3n4/8/4N3/8/8/6K1 w - - 0 1")
        self.assertFalse(review.is_sacrifice(board, chess.Move.from_uci("e4d6")))  # wins a knight
        board = chess.Board("6k1/8/8/8/3p4/8/2N5/6K1 w - - 0 1")
        self.assertTrue(review.is_sacrifice(board, chess.Move.from_uci("c2e3")))   # the d4 pawn takes it
        self.assertFalse(review.is_sacrifice(board, chess.Move.from_uci("c2a3")))  # nothing attacks a3
        board = chess.Board("6k1/8/8/8/3p4/8/2N5/4R1K1 w - - 0 1")
        # Defended by the rook: the pawn takes a knight and loses itself, so 3 - 1 = 2 given.
        self.assertTrue(review.is_sacrifice(board, chess.Move.from_uci("c2e3")))

    def test_finished_positions(self):
        mate = chess.Board("7k/6Q1/6K1/8/8/8/8/8 b - - 0 1")
        self.assertEqual(review.finished_analysis(mate).white_points, 1.0)
        stalemate = chess.Board("7k/8/6QK/8/8/8/8/8 b - - 0 1")
        self.assertEqual(review.finished_analysis(stalemate).white_points, 0.5)
        self.assertIsNone(review.finished_analysis(chess.Board()))


class SetupTests(unittest.TestCase):
    def test_problems(self):
        self.assertEqual(problem_with(chess.Board(None)), "The board is empty.")
        self.assertEqual(problem_with(chess.Board("8/8/8/8/8/8/8/4K3 w - - 0 1")), "Black needs a king.")
        self.assertIn("first or last row", problem_with(chess.Board("4k2P/8/8/8/8/8/8/4K3 w - - 0 1")))
        self.assertIn("Change who moves", problem_with(chess.Board("4k3/4R3/8/8/8/8/8/4K3 w - - 0 1")))
        self.assertIsNone(problem_with(chess.Board()))

    def test_castling_where_king_and_rook_are_home(self):
        board = chess.Board(None)
        for square, symbol in {"e1": "K", "h1": "R", "a1": "N", "e8": "k", "a8": "r"}.items():
            board.set_piece_at(chess.parse_square(square), chess.Piece.from_symbol(symbol))
        game = playable_copy(board)
        self.assertEqual(game.castling_xfen(), "Kq")
        self.assertEqual(game.move_stack, [])


class ReviewerTests(unittest.TestCase):
    def test_real_stockfish_finds_ten_moves_and_labels_a_blunder(self):
        reviewer = review.Reviewer(think_time=0.2)
        self.addCleanup(reviewer.close)
        start = chess.Board()
        # 1. e4 e5 2. Qf3, and now 3. Qf6?? puts the queen where the g7 pawn and g8 knight take it.
        board = chess.Board("rnbqkbnr/pppp1ppp/8/4p3/4P3/5Q2/PPPP1PPP/RNB1KBNR w KQkq - 0 2")
        after = board.copy()
        after.push_uci("f3f6")
        reviewer.want([start, board, after])
        wait_for(lambda: all(reviewer.get(b) for b in (start, board, after)))
        self.assertEqual(len(reviewer.get(start).lines), review.TOP_MOVES)
        label = review.classify(board, chess.Move.from_uci("f3f6"), reviewer.get(board), reviewer.get(after))
        self.assertEqual(label, review.BLUNDER)


def wait_for(condition, seconds=20):
    import time
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return
        time.sleep(0.02)
    raise AssertionError("timed out")


class TeachingScreenTests(test_screens.ScreenTests):
    """Reuses the screen helpers. Only the tests below run here."""

    def start_teaching(self):
        self.start(opponent="teaching", color="white", level="Maximum", think_time=0.1)
        self.assertEqual(type(self.app.screen).__name__, "TeachingScreen")

    def press(self, button):
        self.click(button.rect.center)

    def test_arrow_appears_only_when_the_button_is_let_go(self):
        self.start(opponent="same computer")
        self.post(pygame.MOUSEBUTTONDOWN, self.square("g1"), 3)
        self.post(pygame.MOUSEMOTION, self.square("f3"))
        self.assertEqual(self.board.arrows, [])
        self.post(pygame.MOUSEBUTTONUP, self.square("f3"), 3)
        self.assertEqual(self.board.arrows, [(chess.G1, chess.F3)])

    def key(self, key):
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, {"key": key, "unicode": "", "mod": 0}))
        self.frames(1)

    def test_arrow_keys_look_back_without_undoing(self):
        self.start(opponent="same computer")
        for text in "e2e4 e7e5 g1f3 b8c6".split():
            self.click_move(text[:2], text[2:])
        live = self.session.board.fen()
        self.key(pygame.K_LEFT)
        self.key(pygame.K_LEFT)
        self.assertEqual(self.app.screen.view_ply, 2)
        self.assertEqual(self.board.board.fen(), chess.Board(
            "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2").fen())
        self.assertEqual(len(self.session.sans), 4)  # nothing was undone
        self.frames()
        self.shot("looking_back")
        self.click_move("f1", "c4")  # can't move while looking back: the click returns instead
        self.assertIsNone(self.app.screen.view_ply)
        self.assertEqual(self.session.board.fen(), live)
        self.key(pygame.K_HOME)
        self.assertEqual(self.board.board.fen(), chess.Board().fen())
        self.key(pygame.K_RIGHT)
        self.assertEqual(self.app.screen.view_ply, 1)
        self.key(pygame.K_END)
        self.assertIsNone(self.app.screen.view_ply)
        self.key(pygame.K_RIGHT)  # already at the newest move
        self.assertIsNone(self.app.screen.view_ply)
        # Clicking a move in the list shows it.
        rect, ply = self.app.screen._move_rects[0]
        self.click(rect.center)
        self.assertEqual(self.app.screen.view_ply, 1)

    def test_looking_back_while_stockfish_moves(self):
        self.start()
        self.click_move("e2", "e4")
        self.key(pygame.K_LEFT)
        self.assertEqual(self.app.screen.view_ply, 0)
        self.wait(lambda: len(self.session.sans) == 2)
        self.frames()
        self.assertEqual(self.app.screen.view_ply, 0)  # still looking at the start
        self.key(pygame.K_DOWN)
        self.click_move("d2", "d4")
        self.assertEqual(len(self.session.sans), 3)

    def test_teaching_review_and_handing_sides_to_stockfish(self):
        self.start_teaching()
        screen = self.app.screen
        self.click_move("e2", "e4")
        self.wait(lambda: screen.label_for(0) is not None, 30)
        self.assertIn(screen.label_for(0), review.LABELS)
        self.wait(lambda: screen.reviewer.get(self.session.board), 30)
        self.assertEqual(len(screen.reviewer.get(self.session.board).lines), review.TOP_MOVES)
        self.assertTrue(self.board.hints)  # best-move arrows
        # You chose White, so Stockfish starts with Black.
        self.wait(lambda: len(self.session.sans) == 2, 30)
        self.press(screen.side_buttons[chess.WHITE])  # Stockfish takes over White as well
        self.wait(lambda: len(self.session.sans) >= 4, 30)
        self.press(screen.side_buttons[chess.WHITE])
        self.press(screen.side_buttons[chess.BLACK])
        self.assertTrue(all(p.is_human for p in self.session.players.values()))
        self.wait(lambda: screen.label_for(len(self.session.sans) - 1), 30)
        self.frames()
        self.shot("teaching")
        self.press(screen.start_button)
        self.assertEqual(self.session.board.fen(), chess.Board().fen())
        self.assertEqual(self.session.sans, [])

    def test_teaching_set_up_a_position(self):
        self.start_teaching()
        screen = self.app.screen
        self.press(screen.side_buttons[chess.BLACK])  # both sides yours
        self.press(screen.setup_button)
        self.assertTrue(screen.editing)
        self.press(screen.clear_button)
        self.frames()
        self.assertFalse(screen.done_button.enabled)
        palette = dict((piece.symbol(), rect) for rect, piece in screen._palette)
        self.click(palette["K"].center)           # pick up a white king and place it
        self.click(self.square("g1"))
        self.click(palette["K"].center)           # put it back down
        self.click(palette["k"].center)
        self.click(self.square("g8"))
        self.click(palette["k"].center)
        self.post(pygame.MOUSEBUTTONDOWN, palette["Q"].center)  # drag a queen in
        self.post(pygame.MOUSEMOTION, self.square("d4"))
        self.post(pygame.MOUSEBUTTONUP, self.square("d4"))
        self.post(pygame.MOUSEBUTTONDOWN, self.square("d4"))   # move it on the board
        self.post(pygame.MOUSEBUTTONUP, self.square("d5"))
        self.click(palette["p"].center)
        self.click(self.square("a1"))             # pawn on the last row: not allowed
        self.frames()
        self.assertFalse(screen.done_button.enabled)
        self.post(pygame.MOUSEBUTTONDOWN, self.square("a1"), 3)  # right-click removes it
        self.post(pygame.MOUSEBUTTONUP, self.square("a1"), 3)
        self.click(palette["p"].center)
        self.press(screen.turn_button)
        self.frames()
        self.shot("teaching_setup")
        self.assertEqual(self.board.edit_board.board_fen(), "6k1/8/8/3Q4/8/8/8/6K1")
        self.assertTrue(screen.done_button.enabled)
        self.press(screen.done_button)
        self.assertFalse(screen.editing)
        self.assertEqual(self.session.board.fen(), "6k1/8/8/3Q4/8/8/8/6K1 b - - 0 1")
        self.click_move("g8", "h7")
        self.assertEqual(self.session.sans, ["Kh7"])
        self.assertEqual(screen._move_name(0), "1... Kh7")
        self.wait(lambda: screen.label_for(0), 30)
        self.frames()
        self.shot("teaching_from_setup")

    def test_cancel_setup_lets_stockfish_carry_on(self):
        self.start_teaching()
        screen = self.app.screen
        self.press(screen.side_buttons[chess.WHITE])  # Stockfish plays White, and it's White's turn
        self.press(screen.setup_button)
        self.frames(20)
        self.assertEqual(self.session.sans, [])       # waits while you set up
        self.press(screen.cancel_button)
        self.wait(lambda: len(self.session.sans) >= 1, 30)


# Don't run the inherited screen tests a second time.
for name in [n for n in dir(test_screens.ScreenTests) if n.startswith("test_")]:
    if name not in TeachingScreenTests.__dict__:
        setattr(TeachingScreenTests, name, None)

if __name__ == "__main__":
    unittest.main()
