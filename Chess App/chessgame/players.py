"""Everyone who can play. A Session only uses the methods on Player."""

import random
import time

import chess

from . import engine


class PlayerLeft(Exception):
    """The player cannot go on. The text is shown to the user."""


class Player:
    is_human = False     # True if this player moves with this computer's mouse
    is_remote = False    # True if this player is a person on another computer
    allows_undo = True
    name = "Player"
    waiting_text = "Opponent is thinking..."

    def game_started(self, board):
        """The game begins. The board object stays the same throughout."""

    def start_turn(self, board):
        """It is this player's turn."""

    def cancel_turn(self):
        """Forget about the current turn (the game was undone or ended)."""

    def poll(self):
        """Returns the chosen move, or None if still deciding. Must not block."""
        return None

    def position_changed(self, board):
        """A move was played or undone by either side."""

    def events(self):
        """What this player has done besides moving: "resign", "draw_offer" or "draw_accept"."""
        return []

    def opponent_resigned(self):
        """The other player resigned."""

    def opponent_offered_draw(self):
        """The other player offers a draw."""

    def opponent_accepted_draw(self):
        """The other player accepted this player's draw offer."""

    def close(self):
        """The game is being left."""


class HumanPlayer(Player):
    is_human = True

    def __init__(self, name="You"):
        self.name = name


class StockfishPlayer(Player):
    RANDOM_MOVE_DELAY = 0.6

    def __init__(self, level, think_time, threads, hash_mb):
        self.name = f"Stockfish ({level.name})"
        self.level = level
        self._random_move = None  # (time to play it, move)
        self._worker = engine.best_move_worker(level, think_time, threads, hash_mb)

    def start_turn(self, board):
        if random.random() < self.level.random_chance:
            move = random.choice(list(board.legal_moves))
            self._random_move = (time.monotonic() + self.RANDOM_MOVE_DELAY, move)
        else:
            self._worker.request(board)

    def cancel_turn(self):
        self._random_move = None
        self._worker.cancel()

    def poll(self):
        if self._random_move:
            ready_at, move = self._random_move
            if time.monotonic() < ready_at:
                return None
            self._random_move = None
            return move
        return self._worker.poll()

    def close(self):
        self._worker.close()


class RemotePlayer(Player):
    """A person on another computer, reached through a lan.Connection."""

    is_remote = True
    allows_undo = False

    def __init__(self, connection, name, color):
        self.name = name
        self.waiting_text = f"{name} is thinking..."
        self._connection = connection
        self._color = color
        self._board = None
        self._last_sent = 0  # move count after our latest move

    def game_started(self, board):
        self._board = board

    def position_changed(self, board):
        if board.turn == self._color:  # the person on this computer just moved
            self._last_sent = len(board.move_stack)
            self._connection.send("move", uci=board.peek().uci(), ply=self._last_sent)

    def events(self):
        found = []
        lost = self._connection.lost  # read first: messages may still be waiting
        while (message := self._connection.peek()) and message["type"] != "move":
            kind = message["type"]
            if kind == "leave":
                if found:
                    return found  # e.g. resigned, then left: the resignation counts
                raise PlayerLeft(f"{self.name} left the game.")
            self._connection.pop()
            if kind in ("resign", "draw_accept"):
                found.append(kind)
            elif kind == "draw_offer" and self._is_current(message.get("ply")):
                found.append(kind)
        if message and self._board.turn != self._color:
            raise PlayerLeft(f"{self.name} moved out of turn.")
        if lost and not message and not found:
            raise PlayerLeft(f"Lost the connection to {self.name}.")
        return found

    def _is_current(self, ply):
        """False for an offer sent before our latest move arrived: that move declined it."""
        return type(ply) is int and ply >= self._last_sent

    def poll(self):
        message = self._connection.peek()
        if not message or message["type"] != "move":
            return None
        self._connection.pop()
        try:
            if message.get("ply") != len(self._board.move_stack) + 1:
                raise ValueError("wrong move number")
            return chess.Move.from_uci(message["uci"])
        except (KeyError, TypeError, ValueError):
            raise PlayerLeft(f"{self.name} sent a move that made no sense.") from None

    def opponent_resigned(self):
        self._connection.send("resign")

    def opponent_offered_draw(self):
        self._connection.send("draw_offer", ply=len(self._board.move_stack))

    def opponent_accepted_draw(self):
        self._connection.send("draw_accept")

    def close(self):
        self._connection.send("leave")
        self._connection.close()
