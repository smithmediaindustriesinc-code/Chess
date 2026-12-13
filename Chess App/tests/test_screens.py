"""Plays through the real screens with simulated mouse events, without opening a window."""

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import chess
import pygame

from chessgame.app import App
from chessgame.saved_games import SavedGames
from chessgame.settings import Settings

SHOTS = os.environ.get("CHESS_SHOTS")  # set to a folder to save pictures of the screens


class ScreenTests(unittest.TestCase):
    def setUp(self):
        self.app = App()
        self.app.settings = Settings(think_time=0.1, threads=1, hash_mb=16, level="Maximum")
        self.app.settings.save = lambda *a: None
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.app.saved = SavedGames(folder.name)
        self.app.show_menu()
        self.frames()
        self.addCleanup(lambda: self.app.screen.close())

    def frames(self, count=2):
        for _ in range(count):
            self.app.step()

    def wait(self, condition, seconds=15):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.frames(1)
            if condition():
                return
            time.sleep(0.01)
        self.fail("timed out")

    def post(self, kind, position, button=1):
        pygame.event.post(pygame.event.Event(
            kind, {"pos": position, "button": button, "buttons": (1, 0, 0), "rel": (0, 0)}))
        self.frames(1)

    def click(self, position):
        self.post(pygame.MOUSEBUTTONDOWN, position)
        self.post(pygame.MOUSEBUTTONUP, position)

    def square(self, name):
        return self.board.square_rect(chess.parse_square(name)).center

    def click_move(self, start, end):
        self.click(self.square(start))
        self.click(self.square(end))

    def drag_move(self, start, end):
        self.post(pygame.MOUSEBUTTONDOWN, self.square(start))
        self.post(pygame.MOUSEMOTION, self.square(end))
        self.post(pygame.MOUSEBUTTONUP, self.square(end))

    def shot(self, name):
        if SHOTS:
            pygame.image.save(pygame.display.get_surface(), str(Path(SHOTS) / f"{name}.png"))

    def start(self, **settings):
        for name, value in settings.items():
            setattr(self.app.settings, name, value)
        self.frames()
        self.click(self.app.screen.start_button.rect.center)
        self.frames()

    @property
    def board(self):
        return self.app.screen.board_view

    @property
    def session(self):
        return self.app.screen.session

    def test_menu_steppers(self):
        self.shot("menu")
        self.click(self.app.screen.steppers["level"][1].rect.center)
        self.assertEqual(self.app.settings.level, "Beginner")
        self.click(self.app.screen.steppers["opponent"][1].rect.center)
        self.assertEqual(self.app.settings.opponent, "teaching")
        self.frames()
        self.shot("menu_two_players")

    def test_game_against_stockfish(self):
        self.start(show_eval=True)
        self.click(self.square("e2"))
        self.shot("selected")
        self.click(self.square("e4"))
        self.wait(lambda: len(self.session.sans) == 2)
        self.click(self.app.screen.hint_button.rect.center)
        self.wait(lambda: self.board.hints)
        self.frames()
        self.shot("hints")
        self.drag_move("g1", "f3")
        self.wait(lambda: len(self.session.sans) == 4)
        self.assertEqual(self.board.hints, [])
        self.click(self.app.screen.undo_button.rect.center)
        self.assertEqual(len(self.session.sans), 2)
        self.click(self.app.screen.resign_button.rect.center)
        self.assertIsNone(self.session.result)  # first click only asks
        self.click(self.app.screen.resign_button.rect.center)
        self.assertEqual(self.session.result, (chess.BLACK, "resignation"))
        self.frames()
        self.shot("resigned")
        self.click(self.app.screen.menu_button.rect.center)
        self.assertTrue(hasattr(self.app.screen, "start_button"))

    def test_playing_black_flips_board_and_stockfish_starts(self):
        self.start(color="black")
        self.assertTrue(self.board.flipped)
        self.wait(lambda: len(self.session.sans) == 1)
        self.drag_move("e7", "e5")
        self.assertEqual(len(self.session.sans), 2)
        self.shot("black")

    def test_hint_without_evaluation_bar(self):
        self.start()
        self.click(self.app.screen.hint_button.rect.center)
        self.wait(lambda: self.board.hints)

    def test_same_computer_with_castling_and_promotion(self):
        self.start(opponent="same computer")
        for text in "e2e4 a7a6 g1f3 a6a5 f1e2 a5a4 e1g1 a4a3 h2h3 a3b2 h3h4".split():
            self.click_move(text[:2], text[2:])
        self.assertIn("O-O", self.session.sans)
        self.drag_move("b2", "a1")
        self.assertEqual(len(self.board.promoting), 4)
        self.frames()
        self.shot("promotion")
        knight = next(r for m, r in self.board._promotion_choices() if m.promotion == chess.KNIGHT)
        self.click(knight.center)
        self.assertEqual(self.session.sans[-1], "bxa1=N")

    def test_bad_drops_and_deselect(self):
        self.start(opponent="same computer")
        self.drag_move("e2", "e6")
        self.assertEqual(self.session.sans, [])
        self.click(self.square("d2"))
        self.assertEqual(self.board.selected, chess.D2)
        self.click(self.square("d2"))
        self.assertIsNone(self.board.selected)
        self.click_move("e7", "e5")  # not Black's turn
        self.assertEqual(self.session.sans, [])

    def test_checkmate_message_and_leaving(self):
        self.start(opponent="same computer")
        for text in "f2f3 e7e5 g2g4 d8h4".split():
            self.click_move(text[:2], text[2:])
        self.frames()
        self.shot("checkmate")
        self.assertEqual(self.app.screen._status(), "Black wins by checkmate")
        self.click(self.app.screen.undo_button.rect.center)
        self.assertEqual(self.app.screen._status(), "Black to move")

    def test_small_window_and_long_game(self):
        pygame.display.set_mode((860, 620), pygame.RESIZABLE)
        self.start(opponent="same computer", chess960=False)
        for text in "g1f3 g8f6 f3g1 f6g8 g1f3 g8f6 f3g1".split() + ["f6d5", "b1c3", "d5c3", "d2c3"]:
            self.click_move(text[:2], text[2:4])
        self.frames()
        self.shot("small")

    def test_chess960_castling_by_clicking_rook(self):
        self.start(opponent="same computer", chess960=True)
        self.session.board.set_chess960_pos(518)
        for text in "e2e4 e7e5 g1f3 g8f6 f1e2 f8e7".split():
            self.click_move(text[:2], text[2:])
        self.click_move("e1", "h1")
        self.assertEqual(self.session.sans[-1], "O-O")

    def right_drag(self, start, end):
        self.post(pygame.MOUSEBUTTONDOWN, self.square(start), 3)
        self.post(pygame.MOUSEMOTION, self.square(end))
        self.post(pygame.MOUSEBUTTONUP, self.square(end), 3)

    def test_right_click_marks(self):
        self.start(opponent="same computer")
        arrows = "g1f3 b1c3 d2d4 c1g5 e5c6 e5g6 e5f7 e5d7 h3f4".split()
        for text in arrows:
            self.right_drag(text[:2], text[2:])
        self.right_drag("e4", "e4")
        self.right_drag("a7", "a7")
        self.assertEqual(len(self.board.arrows), len(arrows))
        self.assertEqual(self.board.marked, {chess.E4, chess.A7})
        self.frames()
        self.shot("marks_light")
        self.click(self.app.screen.theme_button.rect.center)
        self.assertEqual(self.app.settings.theme, "dark")
        self.frames()
        self.shot("marks_dark")
        self.right_drag("e4", "e4")
        self.right_drag("g1", "f3")
        self.assertEqual(self.board.marked, {chess.A7})
        self.assertEqual(len(self.board.arrows), len(arrows) - 1)
        self.assertEqual(self.session.sans, [])  # marking never moves anything
        self.click(self.square("e5"))
        self.assertEqual((self.board.arrows, self.board.marked), ([], set()))

    def test_marks_clear_when_a_move_is_played_and_ignore_off_board(self):
        self.start()
        self.click_move("e2", "e4")
        self.right_drag("e2", "e4")
        self.assertTrue(self.board.arrows)
        self.wait(lambda: len(self.session.sans) == 2)
        self.assertEqual(self.board.arrows, [])
        self.post(pygame.MOUSEBUTTONDOWN, self.square("e4"), 3)
        self.post(pygame.MOUSEBUTTONUP, (1, 1), 3)
        self.assertEqual((self.board.arrows, self.board.marked), ([], set()))

    def test_right_click_cancels_a_drag(self):
        self.start(opponent="same computer")
        self.post(pygame.MOUSEBUTTONDOWN, self.square("e2"))
        self.post(pygame.MOUSEMOTION, self.square("e4"))
        self.post(pygame.MOUSEBUTTONDOWN, self.square("e4"), 3)
        self.post(pygame.MOUSEBUTTONUP, self.square("e4"), 3)
        self.post(pygame.MOUSEBUTTONUP, self.square("e4"))
        self.assertEqual(self.session.sans, [])
        self.assertEqual(self.board.marked, set())

    def test_dark_menu_and_promotion(self):
        self.app.settings.theme = "dark"
        self.frames()
        self.shot("menu_dark")
        self.start(opponent="same computer", show_eval=True)
        for text in "e2e4 a7a5 e4e5 a5a4 e5e6 a4a3 h2h3 a3b2 h3h4".split():
            self.click_move(text[:2], text[2:])
        self.wait(lambda: self.app.screen._evaluation)
        self.click_move("b2", "a1")
        self.frames()
        self.assertEqual(len(self.board.promoting or []), 4)
        self.shot("promotion_dark")


if __name__ == "__main__":
    unittest.main()
