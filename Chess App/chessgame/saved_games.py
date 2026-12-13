"""Saves every game played or imported, each in its own PGN file, which other chess programs can open."""

import hashlib
import io
import os
import time
from dataclasses import dataclass
from pathlib import Path

import chess
import chess.pgn

from . import import_game
from .settings import PATH as SETTINGS_PATH

FOLDER = SETTINGS_PATH.parent / "saved games"


def pgn_text(board, white, black, event, date, result="*", ending=""):
    """A game as PGN. `board` holds the moves."""
    game = chess.pgn.Game.from_board(board)
    game.headers.clear()
    headers = {"Event": event or "?", "Site": "?", "Date": date or "????.??.??", "Round": "?",
               "White": white, "Black": black, "Result": result, "PlyCount": str(len(board.move_stack))}
    if ending:
        headers["Termination"] = ending
    root = board.root()
    if root.chess960:
        headers["Variant"] = "Chess960"
    if root.chess960 or root.fen() != chess.STARTING_FEN:
        headers["SetUp"], headers["FEN"] = "1", root.fen()
    game.headers.update(headers)
    return str(game) + "\n"


@dataclass(frozen=True)
class SavedGame:
    path: Path
    title: str
    summary: str


class SavedGames:
    def __init__(self, folder=FOLDER):
        self.folder = Path(folder)
        self._known = {}  # path -> SavedGame, so each file is read once

    def paths(self):
        """Every saved game, newest first (the file names start with the date and time)."""
        return sorted(self.folder.glob("*.pgn"), key=lambda path: path.name, reverse=True)

    def describe(self, path):
        if path not in self._known:
            self._known[path] = self._read(path)
        return self._known[path]

    def _read(self, path):
        when = path.name[:16].replace(".", ":")
        try:
            headers = chess.pgn.read_headers(io.StringIO(import_game.read_file(path)))
        except (OSError, ValueError, import_game.ImportProblem):
            headers = None
        if not headers:
            return SavedGame(path, path.stem, "This file can't be read.")
        plies = headers.get("PlyCount", "")
        moves = (int(plies) + 1) // 2 if plies.isdecimal() else 0
        count = f"{moves} move{'' if moves == 1 else 's'}" if moves else ""
        ending = import_game.ENDINGS.get(headers.get("Result"), "Not finished")
        event = headers.get("Event", "?").strip("?")
        parts = [ending, count, event, f"saved {when}"]
        return SavedGame(path, f"{headers.get('White', 'White')} vs {headers.get('Black', 'Black')}",
                         ", ".join(part for part in parts if part))

    def open(self, path):
        """The game, ready to review. Raises ImportProblem if the file is damaged."""
        try:
            return import_game.read_games(import_game.read_file(path))[0]
        except OSError as error:
            raise import_game.ImportProblem(f"That game can't be opened: {error.strerror}") from error

    def delete(self, path):
        path.unlink(missing_ok=True)
        self._known.pop(path, None)

    def add_import(self, game):
        """Saves an imported game, unless the same one was imported before."""
        result = next((key for key, text in import_game.ENDINGS.items() if text == game.ending), "*")
        text = pgn_text(game.board, game.white, game.black, game.event, game.date, result)
        mark = f"[{hashlib.sha256(text.encode()).hexdigest()[:8]}].pgn"
        if not any(path.name.endswith(mark) for path in self.paths()):
            self.write(self.new_path(game.white, game.black, " " + mark), text)

    def new_path(self, white, black, ending=".pgn"):
        names = "".join(c for c in f"{white} vs {black}" if c.isalnum() or c in " -_()").strip()
        start = f"{time.strftime('%Y-%m-%d %H.%M.%S')} {names}"
        path, number = self.folder / (start + ending), 2
        while path.exists():
            path, number = self.folder / f"{start} {number}{ending}", number + 1
        return path

    def write(self, path, text):
        """Replaces the file in one step, so a crash can't leave half a game."""
        self.folder.mkdir(parents=True, exist_ok=True)
        unfinished = path.with_suffix(".part")
        unfinished.write_text(text, encoding="utf-8", newline="\n")
        os.replace(unfinished, path)
        self._known.pop(path, None)


class Recorder:
    """Keeps the file of the game on screen up to date. Call update() often."""

    def __init__(self, saved, event, original=None):
        self._saved, self._event = saved, event
        self._original = original   # an imported or saved game that needs no second copy
        self._path = None
        self._date = time.strftime("%Y.%m.%d")
        self._game = None           # which of the session's games the file holds
        self._seen = None
        self.problem = None         # shown to the user

    def update(self, session):
        state = (session.game_number, session.board.move_stack, session.result, session.error)
        if state == self._seen:
            return
        self._seen = (session.game_number, list(session.board.move_stack), session.result, session.error)
        if session.game_number != self._game:  # a new game was started on the same screen
            self._game, self._path = session.game_number, None
        moves = session.board.move_stack
        if not moves or (self._path is None and self._original and moves == self._original.board.move_stack
                         and session.board.root().fen() == self._original.board.root().fen()):
            return
        white, black = (session.players[color].name for color in (chess.WHITE, chess.BLACK))
        result, ending = "*", session.error or ""
        if session.result:
            winner, ending = session.result
            result = "1/2-1/2" if winner is None else "1-0" if winner else "0-1"
        try:
            if self._path is None:
                self._path = self._saved.new_path(white, black)
            self._saved.write(self._path, pgn_text(session.board, white, black, self._event, self._date,
                                                   result, ending))
            self.problem = None
        except OSError as error:
            self.problem = f"This game can't be saved: {error.strerror}"
