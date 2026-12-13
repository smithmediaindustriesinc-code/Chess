"""The PC side of LanTest.kt: the real Chess App code, hosting or joining and playing random moves.

Usage: pc_player.py host|join GAME_PORT SEARCH_PORT SEED PLIES ENDING
After PLIES half-moves the PC side does ENDING ("resign", "offer", "leave" or "none").
"""

import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "Chess App"))

import chess

from chessgame import lan
from chessgame.players import HumanPlayer, RemotePlayer
from chessgame.session import Session, new_board

role, game_port, search_port, seed, plies, ending = sys.argv[1], *map(int, sys.argv[2:6]), sys.argv[6]
random.seed(seed)


def wait_for(get, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = get()
        if value:
            return value
        time.sleep(0.01)
    sys.exit("timed out")


if role == "host":
    meeting = lan.Host("PC host", chess.WHITE, new_board(seed % 2 == 1), game_port, search_port)
else:
    finder = lan.Finder(search_port)
    name, address, port = wait_for(finder.games)[0]
    finder.close()
    print("found", name, flush=True)
    meeting = lan.Joiner("PC guest", address, port)
match = wait_for(meeting.take_match)
print("opponent", match.opponent, flush=True)

you = HumanPlayer()
them = RemotePlayer(match.connection, match.opponent, not match.local_color)
game = Session(*((you, them) if match.local_color else (them, you)), board=match.board)
done = False
end = time.monotonic() + 60
while game.active and time.monotonic() < end:
    game.update()
    if not done and len(game.sans) >= plies:
        done = True
        if ending == "resign":
            game.resign()
        elif ending == "offer":
            game.offer_or_accept_draw(match.local_color)
        elif ending == "leave":
            break
    elif not done and game.waiting_for_human:
        game.human_move(random.choice(list(game.board.legal_moves)))
    time.sleep(0.002)
print("fen", game.board.fen(), flush=True)
print("result", game.result, flush=True)
print("error", game.error, flush=True)
game.close()
time.sleep(0.3)
