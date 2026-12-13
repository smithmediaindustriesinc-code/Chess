"""One game of chess between two players. Knows nothing about screens or Stockfish."""

import random

import chess

from .players import PlayerLeft


def new_board(chess960=False):
    if chess960:
        return chess.Board.from_chess960_pos(random.randrange(960))
    return chess.Board()


def _sans(board):
    """The moves already played on a board (an imported game has some)."""
    replay, sans = board.root(), []
    for move in board.move_stack:
        sans.append(replay.san_and_push(move))
    return sans


class Session:
    def __init__(self, white, black, chess960=False, board=None):
        self.board = board or new_board(chess960)
        self.players = {chess.WHITE: white, chess.BLACK: black}
        self.sans = _sans(self.board)       # moves so far, e.g. ["e4", "e5", "Nf3"]
        self.result = self._find_result()   # (winner or None, reason) once the game is over
        self.game_number = 1  # goes up when another game is started with restart()
        self.error = None    # message if a player failed, e.g. the engine crashed
        self.draw_offers = {chess.WHITE: False, chess.BLACK: False}
        for player in self.players.values():
            player.game_started(self.board)
        self._begin_turn()

    @property
    def current(self):
        return self.players[self.board.turn]

    @property
    def active(self):
        return self.result is None and self.error is None

    @property
    def waiting_for_human(self):
        return self.active and self.current.is_human

    def update(self):
        """Call every frame: plays the current player's move when it is ready."""
        for color, player in self.players.items():
            if not self.active:
                return
            try:
                events = player.events()
            except PlayerLeft as error:
                self.error = str(error)
                return
            for event in events:
                self._handle(color, event)
        if not self.active:
            return
        try:
            move = self.current.poll()
        except PlayerLeft as error:
            self.error = str(error)
            return
        except Exception as error:
            self.error = f"{self.current.name} stopped working: {error}"
            return
        if move is not None and not self._play(move):
            self.error = f"{self.current.name} sent an illegal move: {move.uci()}"

    def _handle(self, color, event):
        if not self.active:
            return
        if event == "resign":
            self.result = (not color, "resignation")
        elif event == "draw_offer":
            self.draw_offers[color] = True
        elif event == "draw_accept" and self.draw_offers[not color]:
            self.result = (None, "agreement")

    def human_move(self, move):
        """Plays a move made on this computer's board. Returns whether it was allowed."""
        return self.waiting_for_human and self._play(move)

    def _play(self, move):
        if move not in self.board.legal_moves:
            return False
        self.sans.append(self.board.san(move))
        self.draw_offers[not self.board.turn] = False  # moving declines the opponent's offer
        self.board.push(move)
        self.result = self._find_result()
        for player in self.players.values():
            player.position_changed(self.board)
        self._begin_turn()
        return True

    def _begin_turn(self):
        if self.active:
            self.current.start_turn(self.board)

    def _find_result(self):
        outcome = self.board.outcome()
        if outcome:
            reason = outcome.termination.name.lower().replace("_", " ")
            return outcome.winner, reason
        if self.board.is_repetition(3):
            return None, "threefold repetition"
        if self.board.is_fifty_moves():
            return None, "fifty-move rule"
        return None

    def undo_count(self):
        """How many half-moves Undo would take back (0 if it is not possible)."""
        if self.error or not all(p.allows_undo for p in self.players.values()):
            return 0
        turn = self.board.turn
        for count in range(1, min(2, len(self.sans)) + 1):
            turn = not turn
            if self.players[turn].is_human:
                return count
        return 0

    def undo(self):
        """Goes back to the latest earlier position where a human is to move."""
        count = self.undo_count()
        if not count:
            return False
        self.current.cancel_turn()
        for _ in range(count):
            self.board.pop()
            self.sans.pop()
        self.result = None
        for player in self.players.values():
            player.position_changed(self.board)
        self._begin_turn()
        return True

    def resign(self):
        """The human gives up (whoever is to move, if both are human)."""
        if not self.active:
            return
        loser = self.board.turn
        if not self.players[loser].is_human:
            loser = not loser
        self.current.cancel_turn()
        self.result = (not loser, "resignation")
        self.players[not loser].opponent_resigned()

    def offer_or_accept_draw(self, color):
        """The human playing this color wants a draw."""
        if not self.active:
            return
        opponent = self.players[not color]
        if self.draw_offers[not color]:
            self.result = (None, "agreement")
            opponent.opponent_accepted_draw()
        elif not self.draw_offers[color]:
            self.draw_offers[color] = True
            opponent.opponent_offered_draw()

    def set_player(self, color, player):
        """Hands one side to someone else mid-game (Teaching mode)."""
        old = self.players[color]
        if old is player:
            return
        if self.board.turn == color:
            old.cancel_turn()
        old.close()
        self.players[color] = player
        player.game_started(self.board)
        if self.board.turn == color:
            self._begin_turn()

    def restart(self, board):
        """Starts again from `board`, keeping the same players (Teaching mode)."""
        self.current.cancel_turn()
        self.game_number += 1
        self.board = board
        self.sans = _sans(board)
        self.result = self._find_result()
        self.error = None
        self.draw_offers = {chess.WHITE: False, chess.BLACK: False}
        for player in self.players.values():
            player.game_started(self.board)
        self._begin_turn()

    def take_back(self):
        """Takes back one move, whoever made it (Teaching mode)."""
        if not self.board.move_stack:
            return False
        self.current.cancel_turn()
        self.board.pop()
        self.sans.pop()
        self.result = None
        self.error = None
        for player in self.players.values():
            player.position_changed(self.board)
        self._begin_turn()
        return True

    def close(self):
        for player in self.players.values():
            player.close()
