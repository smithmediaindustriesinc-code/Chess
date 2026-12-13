"""Importing games and reviewing them."""

import os
import tempfile
import time
import unittest
from unittest import mock

import chess
import pygame

from chessgame import import_screen
from chessgame.import_game import ImportProblem, read_file, read_games
from chessgame.import_screen import ImportScreen
from chessgame.teaching_screen import TeachingScreen
from tests import test_screens

PGN = """[Event "Club night"]
[Site "?"]
[Date "2024.05.01"]
[White "Ann"]
[Black "Bob"]
[Result "1-0"]

1. e4 {best by test} e5 2. Bc4 (2. Nf3 Nc6 (2... d6)) 2... Nc6 3. Qh5 $1 Nf6?? ; oh no
4. Qxf7# 1-0
"""
RESIGNED = PGN.replace("4. Qxf7# 1-0", "0-1").replace('"1-0"', '"0-1"').replace("Ann", "Cat")


class ReadTests(unittest.TestCase):
    def problem(self, text):
        with self.assertRaises(ImportProblem) as caught:
            read_games(text)
        return str(caught.exception)

    def test_a_game_with_comments_and_variations(self):
        game, = read_games(PGN)
        self.assertEqual((game.title, game.ending), ("Ann vs Bob", "White won"))
        self.assertEqual(game.summary, "White won, 4 moves, Club night, 2024.05.01")
        self.assertTrue(game.board.is_checkmate())
        self.assertEqual(len(game.board.move_stack), 7)

    def test_just_the_moves(self):
        game, = read_games("1. d4 d5 2. c4")
        self.assertEqual((game.title, game.ending, game.event), ("White vs Black", None, ""))
        self.assertEqual(len(game.board.move_stack), 3)

    def test_several_games_and_windows_line_endings(self):
        games = read_games((PGN + "\n" + RESIGNED).replace("\n", "\r\n"))
        self.assertEqual([game.white for game in games], ["Ann", "Cat"])

    def test_set_up_position_and_chess960(self):
        game, = read_games('[FEN "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"]\n[SetUp "1"]\n\n1. e4 Kd7')
        self.assertEqual(game.board.root().fen(), "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1")
        fen = chess.Board.from_chess960_pos(0).fen()
        game, = read_games(f'[Variant "Chess960"]\n[FEN "{fen}"]\n[SetUp "1"]\n\n1. e4 e5')
        self.assertTrue(game.board.chess960)

    def test_bad_text_is_explained(self):
        self.assertIn("nothing", self.problem("  \n"))
        self.assertIn("No chess game", self.problem("hello there, https://example.com"))
        self.assertIn("could not be read", self.problem("1. e4 e5 2. Qh8"))
        self.assertIn("normal chess", self.problem('[Variant "Atomic"]\n\n1. e4 e5'))
        for junk in ("\0\x01\x02", "[" * 5000, "(" * 5000, "1. e4 " * 3000, '[FEN "x"]\n\n1. e4'):
            self.problem(junk)

    def test_files(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "game.pgn")
            with open(path, "wb") as file:
                file.write(PGN.replace("Ann", "Zoë").encode("latin-1"))
            self.assertEqual(read_games(read_file(path))[0].white, "Zoë")
            with open(path, "wb") as file:
                file.write(b"x" * 5_000_001)
            with self.assertRaises(ImportProblem):
                read_file(path)


class ImportScreenTests(test_screens.ScreenTests):
    """The real screens. Only the tests below run here, not the ones inherited from ScreenTests."""

    def paste(self, text):
        self.click(self.app.screen.import_button.rect.center)
        self.frames()
        self.assertIsInstance(self.app.screen, ImportScreen)
        with mock.patch.object(import_screen, "clipboard_text", return_value=text):
            self.click(self.app.screen.paste_button.rect.center)
        self.frames()

    def test_import_and_review(self):
        self.paste(PGN)
        screen = self.app.screen
        self.assertIsInstance(screen, TeachingScreen)
        self.assertEqual(screen.view_ply, 0)
        self.assertEqual(screen._names(), "Imported: Ann (White) vs Bob (Black)")
        self.assertIn("Reviewed", screen._notes()[0])
        self.shot("import_reviewing")
        self.wait(lambda: len(screen.labels()) == 7, 30)
        self.assertEqual(screen.label_for(5)[0], "Blunder")
        self.assertEqual(screen._status(), "White wins by checkmate")
        screen.show_ply(6)
        self.frames()
        self.shot("import_reviewed")
        screen.start_button.action()
        self.assertTrue(screen._names().startswith("Teaching"))

    def test_resigned_game_and_playing_on(self):
        self.paste(RESIGNED)
        screen = self.app.screen
        self.assertEqual(screen._status(), "Black won")
        screen.show_ply(None)
        self.click_move("h5", "f7")
        self.assertEqual(screen._status(), "White wins by checkmate")
        self.assertTrue(screen._names().startswith("Teaching"))

    def test_picking_from_several_and_errors(self):
        self.paste("nonsense")
        self.assertIn("No chess game", self.app.screen.error)
        self.shot("import_error")
        self.app.screen.load("\n".join([PGN, RESIGNED] * 20))
        self.frames()
        self.shot("import_list")
        self.click(self.app.screen.list.rows[1][0].center)
        self.assertEqual(self.app.screen.imported.white, "Cat")

    def test_moves_after_an_unclaimed_repetition_are_reviewed(self):
        self.paste("1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6 4. Ng1 Ng8 5. e4 e5")
        self.wait(lambda: len(self.app.screen.labels()) == 10, 30)

    def test_long_game_stays_smooth(self):
        board = chess.Board()
        import random
        random.seed(3)
        while len(board.move_stack) < 240 and not board.is_game_over():
            board.push(random.choice(list(board.legal_moves)))
        self.paste(chess.Board().variation_san(board.move_stack))
        self.frames()
        start = time.perf_counter()
        self.frames(20)
        per_frame = (time.perf_counter() - start) / 20
        self.assertLess(per_frame, 0.03, f"{len(board.move_stack)} moves")


    def saved(self):
        return [read_file(path) for path in self.app.saved.paths()]

    def test_played_games_are_saved_after_every_move(self):
        self.start(opponent="same computer")
        self.assertEqual(self.saved(), [])
        self.click_move("e2", "e4")
        self.assertIn("1. e4 *", self.saved()[0])
        self.click_move("e7", "e5")
        self.app.screen.resign_button.action()
        self.app.show_menu()
        text, = self.saved()
        self.assertIn("1. e4 e5 0-1", text)
        self.assertIn('[Termination "resignation"]', text)
        self.assertIn('[White "Player 1"]', text)

    def test_teaching_saves_each_game_separately(self):
        self.start(opponent="teaching", color="white")
        self.app.screen.side_buttons[chess.BLACK].action()
        self.click_move("e2", "e4")
        self.app.screen.start_button.action()
        self.click_move("d2", "d4")
        self.assertEqual(sorted(text.split("\n\n")[1].strip() for text in self.saved()), ["1. d4 *", "1. e4 *"])

    def test_chess960_and_set_up_games_open_again(self):
        self.start(opponent="same computer", chess960=True)
        self.click_move("e2", "e4")
        fen = self.session.board.fen()
        game = self.app.saved.open(self.app.saved.paths()[0])
        self.assertEqual((game.board.fen(), game.board.chess960), (fen, True))

    def test_imports_are_saved_once_and_playing_on_makes_a_new_game(self):
        self.paste(RESIGNED)
        self.app.show_menu()
        self.frames()
        self.paste(RESIGNED)
        self.assertEqual(len(self.saved()), 1)
        self.app.screen.show_ply(None)
        self.click_move("h5", "f7")
        self.assertEqual(len(self.saved()), 2)
        self.assertEqual(sum("Qxf7#" in text for text in self.saved()), 1)

    def test_saved_games_screen(self):
        for text in (PGN, RESIGNED):
            self.app.saved.add_import(read_games(text)[0])
        (self.app.saved.folder / "2020-01-01 broken.pgn").write_bytes(b"\xff\x00")
        self.frames()
        self.click(self.app.screen.saved_button.rect.center)
        self.frames()
        self.shot("saved")
        rows = self.app.screen.list.rows
        self.assertEqual(len(rows), 3)
        self.click((rows[2][0].left + 20, rows[2][0].centery))
        self.assertTrue(self.app.screen.error)  # the broken one
        delete = (rows[2][0].right - 60, rows[2][0].centery)
        self.click(delete)
        self.assertEqual(len(self.app.saved.paths()), 3)  # asks first
        self.click(delete)
        self.assertEqual(len(self.app.saved.paths()), 2)
        self.frames()
        self.click((rows[0][0].left + 20, rows[0][0].centery))
        self.assertIsInstance(self.app.screen, TeachingScreen)
        self.frames()
        self.app.show_menu()
        self.assertEqual(len(self.app.saved.paths()), 2)  # opening one doesn't copy it

    def test_a_full_or_locked_disk_is_reported(self):
        self.start(opponent="same computer")
        with mock.patch.object(self.app.saved, "write", side_effect=OSError(28, "No space left on device")):
            self.click_move("e2", "e4")
        self.assertIn("can't be saved", " ".join(filter(None, self.app.screen._notes())))


for name in dir(test_screens.ScreenTests):
    if name.startswith("test_"):
        setattr(ImportScreenTests, name, None)

if __name__ == "__main__":
    unittest.main()
