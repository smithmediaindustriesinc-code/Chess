"""Reads finished games from text in PGN, the format chess sites and programs use to share games."""

import io
from dataclasses import dataclass

import chess
import chess.pgn

MAX_FILE = 5_000_000   # bytes
MAX_GAMES = 500
MAX_NAME = 24
ENDINGS = {"1-0": "White won", "0-1": "Black won", "1/2-1/2": "Draw"}


class ImportProblem(Exception):
    """The text can't be used. The message is shown to the user."""


@dataclass(frozen=True)
class ImportedGame:
    board: chess.Board   # the final position, with every move in its move stack
    white: str
    black: str
    ending: str | None   # e.g. "White won", or None if the text doesn't say
    event: str           # e.g. "Club final", or "" if unknown
    date: str            # e.g. "2024.05.01", or ""

    @property
    def title(self):
        return f"{self.white} vs {self.black}"

    @property
    def summary(self):
        moves = (len(self.board.move_stack) + 1) // 2
        count = f"{moves} move{'' if moves == 1 else 's'}"
        return ", ".join(part for part in (self.ending, count, self.event, self.date) if part)


def read_file(path):
    with open(path, "rb") as file:
        data = file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise ImportProblem("That file is too big (more than 5 MB).")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def read_games(text):
    """Every game in the text that has moves. Raises ImportProblem if there are none."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\0", "").strip()
    if not text:
        raise ImportProblem("There is nothing to import.")
    stream, games, problem = io.StringIO(text), [], None
    while len(games) < MAX_GAMES:
        try:
            game = chess.pgn.read_game(stream)
        except (ValueError, KeyError) as error:
            raise ImportProblem(f"That game can't be read: {error}") from error
        if game is None:
            break
        try:
            found = _convert(game)
        except ImportProblem as error:
            problem = problem or error
            continue
        if found:
            games.append(found)
    if not games:
        raise problem or ImportProblem("No chess game was found in that text.")
    return games


def _convert(game):
    """One game as an ImportedGame, or None if it has no moves."""
    if game.errors:
        raise ImportProblem(f"A move could not be read: {game.errors[0]}"[:160])
    board = game.end().board()
    if type(board) is not chess.Board:
        raise ImportProblem("Only normal chess and Chess960 games can be imported.")
    if not board.move_stack:
        return None
    if not board.root().is_valid():
        raise ImportProblem("That game starts from a position that can't be played.")
    headers = game.headers
    return ImportedGame(board, _clean(headers.get("White"), MAX_NAME) or "White",
                        _clean(headers.get("Black"), MAX_NAME) or "Black",
                        ENDINGS.get(headers.get("Result")),
                        _clean(headers.get("Event"), 40), _clean(headers.get("Date"), 40))


def _clean(text, length):
    """Header text fit to show, or "" for PGN's ways of writing "unknown"."""
    text = "".join(c for c in (text or "")[:200] if c.isprintable()).strip()
    return "" if not text.strip("?.- ") else text[:length].strip()
