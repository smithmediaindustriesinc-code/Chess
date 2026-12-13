"""Writes app/src/test/resources/rules.txt: facts from python-chess that the Kotlin rules must match.

Run with the Chess App's Python:
    & "..\\Chess App\\.venv\\Scripts\\python.exe" "test tools\\make_rules_data.py"
"""

import random
from pathlib import Path

import chess

random.seed(7)
lines = [f"start960|{n}|{chess.Board.from_chess960_pos(n).fen()}" for n in range(960)]


def describe(board):
    moves = " ".join(sorted(f"{m.uci()}={board.san(m)}" for m in board.legal_moves))
    flags = "".join(c for c, on in (("c", board.is_check()), ("m", board.is_checkmate()),
                                    ("s", board.is_stalemate()), ("i", board.is_insufficient_material())) if on)
    return f"{board.fen()}|{int(board.chess960)}|{flags}|{moves}"


def play(board, plies):
    """A random game that likes castling, promotion and captures, so odd cases come up."""
    lines.append("game|" + describe(board))
    for _ in range(plies):
        moves = list(board.legal_moves)
        if not moves or board.is_insufficient_material():
            break
        special = [m for m in moves if board.is_castling(m) or m.promotion or board.is_en_passant(m)]
        captures = [m for m in moves if board.is_capture(m)]
        pool = special if special and random.random() < .5 else captures if captures and random.random() < .3 else moves
        move = random.choice(pool)
        board.push(move)
        lines.append(f"move|{move.uci()}|" + describe(board))


for i in range(40):
    play(chess.Board(), 200)
for i in range(40):
    play(chess.Board.from_chess960_pos(random.randrange(960)), 200)

for _ in range(1500):  # random set-ups: which are playable, and how drawn endings are judged
    board = chess.Board(None)
    squares = random.sample(range(64), random.randint(2, 7))
    for square, piece in zip(squares, "Kk" + "".join(random.choices("PNBRQpnbrq" if random.random() < .5 else "NBnb", k=5))):
        board.set_piece_at(square, chess.Piece.from_symbol(piece))
    board.turn = random.random() < .5
    lines.append(f"setup|{board.fen()}|{int(board.is_valid())}|{int(board.is_insufficient_material())}")

out = Path(__file__).resolve().parent.parent / "app/src/test/resources/rules.txt"
out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
print(len(lines), "lines")
