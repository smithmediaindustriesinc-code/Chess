"""Talks to Stockfish in a background thread, so the window never freezes."""

import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

import chess
import chess.engine

ROOT = Path(__file__).resolve().parent.parent
MIN_ELO, MAX_ELO = 1320, 3190
HINT_LINES = 3


@dataclass(frozen=True)
class Level:
    name: str
    elo: int | None             # None means full strength
    random_chance: float = 0.0  # how often it plays a random legal move instead


LEVELS = [
    Level("Beginner", MIN_ELO, 0.45),
    Level("Novice", MIN_ELO, 0.25),
    Level("Casual", MIN_ELO, 0.10),
    *(Level(f"Elo {elo}", elo) for elo in
      (MIN_ELO, 1500, 1700, 1900, 2100, 2300, 2500, 2700, 2900, MAX_ELO)),
    Level("Maximum", None),
]


@dataclass(frozen=True)
class Evaluation:
    score: chess.engine.Score  # from White's side
    wdl: chess.engine.Wdl      # White's chances out of 1000
    best_moves: list


def find_stockfish():
    paths = sorted((ROOT / "stockfish").glob("stockfish*.exe"))
    if not paths:
        raise FileNotFoundError("no stockfish*.exe in the stockfish folder")
    return str(paths[0])


class Worker:
    """Runs one Stockfish process. Only the newest request matters; older ones are dropped."""

    def __init__(self, options, limit, finish, multipv=None, path=None):
        self._options = options
        self._limit = limit
        self._finish = finish  # turns a completed analysis into the result
        self._multipv = multipv
        self._path = path
        self._changed = threading.Condition()
        self._request_id = 0
        self._pending = None   # board waiting to be searched
        self._analysis = None  # search now running
        self._result = None
        self._error = None
        self._closed = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def request(self, board):
        with self._changed:
            self._replace(board.copy())

    def cancel(self):
        with self._changed:
            self._replace(None)

    def _replace(self, board):
        self._request_id += 1
        self._pending = board
        self._result = None
        if self._analysis:
            self._analysis.stop()
        self._changed.notify()

    def poll(self):
        """Returns the result once, or None. Raises if Stockfish failed."""
        with self._changed:
            if self._error:
                raise self._error
            result, self._result = self._result, None
            return result

    def close(self):
        with self._changed:
            self._closed = True
            self._replace(None)
        self._thread.join(timeout=5)

    def _run(self):
        try:
            engine = chess.engine.SimpleEngine.popen_uci(
                self._path or find_stockfish(),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception as error:
            self._fail(error)
            return
        try:
            engine.configure(self._options)
            while self._search_once(engine):
                pass
        except Exception as error:
            self._fail(error)
        finally:
            try:
                engine.quit()
            except Exception:
                pass
            engine.close()

    def _search_once(self, engine):
        with self._changed:
            while self._pending is None and not self._closed:
                self._changed.wait()
            if self._closed:
                return False
            board, self._pending = self._pending, None
            request_id = self._request_id
            self._analysis = engine.analysis(board, self._limit, multipv=self._multipv)
        try:
            result = self._finish(self._analysis)
        finally:
            with self._changed:
                self._analysis = None
        with self._changed:
            if request_id == self._request_id:
                self._result = result
        return True

    def _fail(self, error):
        with self._changed:
            if not self._closed:
                # Some engine errors have no text of their own.
                self._error = RuntimeError(str(error) or type(error).__name__)


def best_move_worker(level, think_time, threads, hash_mb):
    options = {"Threads": threads, "Hash": hash_mb, "UCI_LimitStrength": level.elo is not None}
    if level.elo is not None:
        options["UCI_Elo"] = level.elo
    return Worker(options, chess.engine.Limit(time=think_time), lambda a: a.wait().move)


def evaluation_worker(think_time=0.5):
    """Full-strength Stockfish for hints and the evaluation bar."""
    options = {"Threads": 1, "Hash": 32, "UCI_ShowWDL": True}
    return Worker(options, chess.engine.Limit(time=think_time), _evaluation, HINT_LINES)


def _evaluation(analysis):
    analysis.wait()
    lines = [line for line in analysis.multipv if "score" in line and line.get("pv")]
    if not lines:
        return None
    score = lines[0]["score"].white()
    wdl = lines[0]["wdl"].white() if "wdl" in lines[0] else score.wdl()
    return Evaluation(score, wdl, [line["pv"][0] for line in lines])
