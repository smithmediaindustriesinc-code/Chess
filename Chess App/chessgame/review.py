"""Game review: Stockfish's top moves for each position, and a label for every move played.

Labels work like chess.com's: a move is judged by how much of its side's winning chances
it threw away compared with Stockfish's best move. Chances come from Stockfish's
win/draw/loss figures, counted as "expected points" (a win is 1, a draw is half).
"""

import subprocess
import threading
from dataclasses import dataclass

import chess
import chess.engine

from .engine import find_stockfish

TOP_MOVES = 10

# name, symbol drawn in its badge, color. Best first.
BRILLIANT = ("Brilliant", "!!", (27, 172, 166))
GREAT = ("Great", "!", (92, 139, 176))
BEST = ("Best", "star", (129, 182, 76))
EXCELLENT = ("Excellent", "check", (129, 182, 76))
GOOD = ("Good", "check", (149, 175, 138))
INACCURACY = ("Inaccuracy", "?!", (240, 194, 66))
MISTAKE = ("Mistake", "?", (229, 143, 42))
BLUNDER = ("Blunder", "??", (202, 52, 49))
LABELS = [BRILLIANT, GREAT, BEST, EXCELLENT, GOOD, INACCURACY, MISTAKE, BLUNDER]

# Largest loss of expected points (0 to 1) for each label.
EXCELLENT_LOSS = 0.02
GOOD_LOSS = 0.05
INACCURACY_LOSS = 0.10
MISTAKE_LOSS = 0.20

SAME_AS_BEST = 0.1          # pawns: a move this close to Stockfish's choice also counts as best
EXCELLENT_PAWNS = 1.0       # pawns: losing more than this is at most "good", even when won anyway

ONLY_MOVE_GAP = 0.15        # "great": every other move is at least this much worse
SACRIFICE = 2               # "brilliant": gives up at least this much material (pawn = 1)
ALREADY_WINNING = 0.97      # no "brilliant" when the game was already won
STILL_OK = 0.45             # ...or when the sacrifice leaves you worse off

VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9,
          chess.KING: 0}


@dataclass(frozen=True)
class Line:
    move: chess.Move
    score: chess.engine.Score  # from White's side
    wdl: chess.engine.Wdl      # from White's side

    def points(self, color):
        return self.wdl.expectation() if color == chess.WHITE else 1 - self.wdl.expectation()


@dataclass(frozen=True)
class Analysis:
    """Stockfish's view of one position. Finished games have no lines."""
    lines: list
    white_points: float     # White's expected points with best play
    score: chess.engine.Score
    wdl: chess.engine.Wdl
    finished: bool = False

    def points(self, color):
        return self.white_points if color == chess.WHITE else 1 - self.white_points

    @property
    def best_moves(self):
        return [line.move for line in self.lines]


def position_key(board):
    return board.fen()


def finished_analysis(board, claimed_draws=True):
    """Positions where the game is over need no engine.

    Real games can go on after a repetition or fifty quiet moves, because a player has to claim
    those draws. Pass claimed_draws=False to review such games to the end.
    """
    if board.is_checkmate():
        white_wins = board.turn == chess.BLACK
        wdl = chess.engine.Wdl(1000, 0, 0) if white_wins else chess.engine.Wdl(0, 0, 1000)
        return Analysis([], 1.0 if white_wins else 0.0, chess.engine.Mate(0), wdl, finished=True)
    if (board.is_stalemate() or board.is_insufficient_material()
            or claimed_draws and (board.is_repetition(3) or board.is_fifty_moves())):
        return Analysis([], 0.5, chess.engine.Cp(0), chess.engine.Wdl(0, 1000, 0), finished=True)
    return None


def _analysis_from(infos):
    lines = []
    for info in infos:
        if "score" not in info or not info.get("pv"):
            continue
        score = info["score"].white()
        wdl = info["wdl"].white() if "wdl" in info else score.wdl()
        lines.append(Line(info["pv"][0], score, wdl))
    if not lines:
        return None
    return Analysis(lines, lines[0].wdl.expectation(), lines[0].score, lines[0].wdl)


class Reviewer:
    """Analyses positions in a background thread and remembers every result.

    Call want() with the positions you care about, most important first. It works on the
    first one it has not analysed yet, so the position on screen is ready soonest.
    """

    def __init__(self, think_time=0.5, threads=1, hash_mb=64, path=None, claimed_draws=True):
        self._limit = chess.engine.Limit(time=think_time)
        self._options = {"Threads": threads, "Hash": hash_mb, "UCI_ShowWDL": True}
        self._path = path
        self._claimed_draws = claimed_draws
        self._changed = threading.Condition()
        self._wanted = []      # boards
        self._results = {}     # position key -> Analysis
        self._unfinished = set()  # keys of positions already known not to end the game
        self.error = None
        self._closed = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def want(self, boards):
        with self._changed:
            self._wanted = [board.copy() for board in boards]
            self._changed.notify()

    def get(self, board):
        key = position_key(board)
        with self._changed:
            if key in self._results or key in self._unfinished:
                return self._results.get(key)
            finished = finished_analysis(board, self._claimed_draws)
            if finished:
                self._results[key] = finished
            else:
                self._unfinished.add(key)
            return finished

    @property
    def count(self):
        """How many positions have a result so far."""
        return len(self._results)

    def close(self):
        with self._changed:
            self._closed = True
            self._changed.notify()
        self._thread.join(timeout=5)

    def _next_board(self):
        """The first wanted position still to analyse, or None. Call with the lock held."""
        for board in self._wanted:
            if position_key(board) not in self._results and not finished_analysis(
                    board, self._claimed_draws):
                return board
        return None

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
            while True:
                with self._changed:
                    while not self._closed and self._next_board() is None:
                        self._changed.wait()
                    if self._closed:
                        return
                    board = self._next_board()
                infos = engine.analyse(board, self._limit, multipv=TOP_MOVES)
                analysis = _analysis_from(infos)
                if analysis:
                    with self._changed:
                        self._results[position_key(board)] = analysis
        except Exception as error:
            self._fail(error)
        finally:
            try:
                engine.quit()
            except Exception:
                pass
            engine.close()

    def _fail(self, error):
        with self._changed:
            if not self._closed:
                self.error = str(error) or type(error).__name__


# --- Labelling moves ---

def classify(board, move, before, after):
    """The label for `move` played in `board`, given analyses of the positions before and after."""
    mover = board.turn
    if not before.lines:
        return None
    best = before.lines[0]
    played = next((line for line in before.lines if line.move == move), None)
    # The same search judged both moves, so compare inside it when the move is in the list.
    played_line = played or after
    loss = max(0.0, best.points(mover) - played_line.points(mover))
    # Once a game is clearly won or lost the chances stop moving, so pawns break the tie.
    pawns_lost = max(0, _centipawns(best.score, mover) - _centipawns(played_line.score, mover)) / 100

    if move == best.move or (loss <= 0.001 and pawns_lost <= SAME_AS_BEST):
        if _is_brilliant(board, move, best.points(mover), played_line.points(mover)):
            return BRILLIANT
        if move == best.move and _is_only_move(board, move, before, mover):
            return GREAT
        return BEST
    if loss <= EXCELLENT_LOSS:
        if _is_brilliant(board, move, best.points(mover), played_line.points(mover)):
            return BRILLIANT
        return EXCELLENT if pawns_lost <= EXCELLENT_PAWNS else GOOD
    if loss <= GOOD_LOSS:
        return GOOD
    if loss <= INACCURACY_LOSS:
        return INACCURACY
    if loss <= MISTAKE_LOSS:
        return MISTAKE
    return BLUNDER


def _centipawns(score, color):
    """A White-side score as hundredths of a pawn for `color`. Mates count as huge."""
    value = score.score(mate_score=100_000)
    return value if color == chess.WHITE else -value


def _is_only_move(board, move, before, mover):
    """Every other move is clearly worse. Taking back a piece just taken doesn't count."""
    if len(before.lines) < 2:
        return False
    if board.move_stack and board.is_capture(move) and board.peek().to_square == move.to_square:
        return False
    return before.lines[0].points(mover) - before.lines[1].points(mover) >= ONLY_MOVE_GAP


def _is_brilliant(board, move, points_before, points_after):
    if points_before >= ALREADY_WINNING or points_after < STILL_OK:
        return False
    return is_sacrifice(board, move)


def is_sacrifice(board, move):
    """After the move, can the opponent win at least SACRIFICE points of material?"""
    mover = board.turn
    taken = _captured_value(board, move)
    after = board.copy(stack=False)
    after.push(move)
    if after.is_checkmate():
        return False
    for square, piece in after.piece_map().items():
        if piece.color != mover or piece.piece_type in (chess.PAWN, chess.KING):
            continue
        captures = [m for m in after.legal_moves if m.to_square == square]
        if not captures:
            continue
        cheapest = min(VALUES[after.piece_type_at(m.from_square)] for m in captures)
        defended = bool(after.attackers(mover, square))
        lost = VALUES[piece.piece_type] - (cheapest if defended else 0)
        if lost - taken >= SACRIFICE:
            return True
    return False


def _captured_value(board, move):
    if board.is_en_passant(move):
        return VALUES[chess.PAWN]
    piece = board.piece_at(move.to_square)
    if piece and piece.color != board.turn:
        return VALUES[piece.piece_type]
    return 0
