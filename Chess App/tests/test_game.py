import json
import tempfile
import time
import unittest
from pathlib import Path

import chess
import chess.engine

from chessgame import engine
from chessgame.players import HumanPlayer, Player, StockfishPlayer
from chessgame.session import Session
from chessgame.settings import CHOICES, Settings


def move(text):
    return chess.Move.from_uci(text)


def humans():
    return Session(HumanPlayer("White"), HumanPlayer("Black"))


def play(session, text):
    for uci in text.split():
        assert session.human_move(move(uci)), uci


class FakeRemote(Player):
    """Stands in for an opponent elsewhere."""
    name = "Remote"
    allows_undo = False

    def __init__(self):
        self.seen, self.incoming, self.closed = [], [], False

    def position_changed(self, board):
        self.seen.append(board.peek().uci())

    def poll(self):
        return self.incoming.pop(0) if self.incoming else None

    def close(self):
        self.closed = True


class SessionTests(unittest.TestCase):
    def test_checkmate(self):
        game = humans()
        play(game, "f2f3 e7e5 g2g4 d8h4")
        self.assertEqual(game.result, (chess.BLACK, "checkmate"))
        self.assertEqual(game.sans, ["f3", "e5", "g4", "Qh4#"])
        self.assertFalse(game.human_move(move("e2e3")))

    def test_illegal_move_refused(self):
        game = humans()
        self.assertFalse(game.human_move(move("e2e5")))
        self.assertEqual(game.sans, [])

    def test_castling_en_passant_and_promotion(self):
        game = humans()
        play(game, "e2e4 a7a6 e4e5 d7d5 e5d6 a6a5 g1f3 a5a4 f1e2 a4a3 e1g1 a3b2 d6c7 b2a1q")
        self.assertEqual(game.sans[4], "exd6")
        self.assertEqual(game.sans[10], "O-O")
        self.assertEqual(game.sans[-1], "bxa1=Q")

    def test_threefold_only_when_it_has_happened(self):
        game = humans()
        play(game, "g1f3 g8f6 f3g1 f6g8 g1f3 g8f6 f3g1")
        self.assertIsNone(game.result)
        play(game, "f6g8")
        self.assertEqual(game.result, (None, "threefold repetition"))

    def test_stalemate_and_fifty_moves(self):
        game = humans()
        game.board.set_fen("7k/8/8/6Q1/8/8/8/K7 w - - 0 1")
        play(game, "g5g6")
        self.assertEqual(game.result, (None, "stalemate"))
        game = humans()
        game.board.set_fen("7k/8/8/8/8/8/R7/K7 w - - 99 80")
        play(game, "a2b2")
        self.assertEqual(game.result, (None, "fifty-move rule"))

    def test_undo_two_humans_takes_one_move(self):
        game = humans()
        self.assertFalse(game.undo())
        play(game, "e2e4 e7e5")
        self.assertTrue(game.undo())
        self.assertEqual(game.sans, ["e4"])
        self.assertEqual(game.board.turn, chess.BLACK)

    def test_undo_reopens_finished_game(self):
        game = humans()
        play(game, "f2f3 e7e5 g2g4 d8h4")
        game.undo()
        self.assertTrue(game.waiting_for_human)

    def test_resign_two_humans(self):
        game = humans()
        play(game, "e2e4")
        game.resign()
        self.assertEqual(game.result, (chess.WHITE, "resignation"))

    def test_remote_style_player(self):
        remote = FakeRemote()
        game = Session(HumanPlayer(), remote)
        play(game, "e2e4")
        self.assertFalse(game.human_move(move("e7e5")))  # not our turn
        remote.incoming.append(move("e7e5"))
        game.update()
        self.assertEqual(game.sans, ["e4", "e5"])
        self.assertEqual(remote.seen, ["e2e4", "e7e5"])
        self.assertFalse(game.undo())
        play(game, "g1f3")
        remote.incoming.append(move("a1a8"))  # cheating
        game.update()
        self.assertIn("illegal", game.error)
        game.close()
        self.assertTrue(remote.closed)

    def test_chess960_has_castling_rights(self):
        game = Session(HumanPlayer(), HumanPlayer(), chess960=True)
        self.assertTrue(game.board.chess960)
        self.assertTrue(game.board.has_castling_rights(chess.WHITE))


class SettingsTests(unittest.TestCase):
    def test_round_trip_and_bad_values(self):
        path = Path(tempfile.mkdtemp()) / "s.json"
        self.assertEqual(Settings.load(path), Settings())
        Settings(level="Maximum", chess960=True).save(path)
        self.assertEqual(Settings.load(path), Settings(level="Maximum", chess960=True))
        path.write_text(json.dumps({"level": "Godlike", "hash_mb": 256, "junk": 1}))
        self.assertEqual(Settings.load(path), Settings(hash_mb=256))
        path.write_text("not json")
        self.assertEqual(Settings.load(path), Settings())

    def test_defaults_are_choices_and_steps_wrap(self):
        for name, choices in CHOICES.items():
            settings = Settings()
            self.assertIn(getattr(settings, name), choices)
            for _ in choices:
                settings.step(name, 1)
            self.assertEqual(settings, Settings())


def wait_for(condition, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return False


class StockfishTests(unittest.TestCase):
    def stockfish(self, level="Maximum", think=0.1):
        info = next(l for l in engine.LEVELS if l.name == level)
        player = StockfishPlayer(info, think, 1, 16)
        self.addCleanup(player.close)
        return player

    def update_until(self, game, count):
        def ready():
            game.update()
            return game.error or len(game.sans) >= count
        self.assertTrue(wait_for(ready))
        self.assertIsNone(game.error)

    def test_replies_then_undo_returns_to_human(self):
        game = Session(HumanPlayer(), self.stockfish())
        play(game, "e2e4")
        self.update_until(game, 2)
        self.assertEqual(game.board.turn, chess.WHITE)
        game.undo()
        self.assertEqual(game.sans, [])

    def test_undo_while_thinking_drops_the_reply(self):
        game = Session(HumanPlayer(), self.stockfish(think=10))
        play(game, "e2e4")
        time.sleep(1)
        started = time.monotonic()
        game.undo()
        self.assertLess(time.monotonic() - started, 0.5)
        play(game, "d2d4")
        game.undo()
        time.sleep(0.5)
        game.update()
        self.assertEqual(game.sans, [])

    def test_moves_first_as_white_and_not_undoable_past_start(self):
        game = Session(self.stockfish(), HumanPlayer())
        self.update_until(game, 1)
        self.assertEqual(game.undo_count(), 0)

    def test_resign_to_stockfish_on_its_turn(self):
        game = Session(HumanPlayer(), self.stockfish(think=10))
        play(game, "e2e4")
        game.resign()
        self.assertEqual(game.result, (chess.BLACK, "resignation"))

    def test_every_level_works(self):
        for level in engine.LEVELS:
            with self.subTest(level.name):
                game = Session(self.stockfish(level.name), HumanPlayer())
                self.update_until(game, 1)

    def test_full_games_stockfish_against_itself(self):
        for chess960 in (False, True):
            beginner = self.stockfish("Beginner", 0.02)
            beginner.RANDOM_MOVE_DELAY = 0
            game = Session(beginner, self.stockfish("Maximum", 0.02), chess960)

            def over():
                game.update()
                return game.result or game.error
            self.assertTrue(wait_for(over, 90))
            self.assertIsNone(game.error)
            self.assertEqual(game.result, (chess.BLACK, "checkmate"))

    def test_finds_mate_in_one(self):
        player = self.stockfish()
        board = chess.Board("6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1")
        player.start_turn(board)
        found = []
        self.assertTrue(wait_for(lambda: found.append(player.poll()) or found[-1]))
        self.assertEqual(found[-1].uci(), "a1a8")

    def test_evaluation(self):
        worker = engine.evaluation_worker(0.1)
        self.addCleanup(worker.close)
        worker.request(chess.Board("4k3/8/8/8/8/8/8/QQ2K3 b - - 0 1"))
        found = []
        self.assertTrue(wait_for(lambda: found.append(worker.poll()) or found[-1]))
        self.assertGreater(found[-1].wdl.wins, 900)
        self.assertTrue(1 <= len(found[-1].best_moves) <= 3)

    def test_missing_engine_is_reported(self):
        player = self.stockfish()
        player.close()
        player._worker = engine.Worker({}, chess.engine.Limit(time=1), None, path="nope.exe")
        game = Session(HumanPlayer(), player)
        play(game, "e2e4")
        self.assertTrue(wait_for(lambda: game.update() or game.error))
        self.assertIn("stopped working", game.error)


if __name__ == "__main__":
    unittest.main()
