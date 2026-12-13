"""Two sides playing over real sockets on this computer."""

import json
import os
import socket
import time
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import chess

from chessgame import lan
from chessgame.app import make_lan_session
from chessgame.session import new_board
from chessgame.settings import Settings, clean_name


def wait_for(condition, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = condition()
        if found:
            return found
        time.sleep(0.01)
    return None


def free_port(kind):
    with socket.socket(socket.AF_INET, kind) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class LanTests(unittest.TestCase):
    def host(self, color=chess.WHITE, chess960=False, **ports):
        ports = {"port": 0, "search_port": free_port(socket.SOCK_DGRAM), **ports}
        host = lan.Host("Hannah", color, new_board(chess960), **ports)
        self.addCleanup(host.close)
        return host

    def pair(self, **options):
        host = self.host(**options)
        joiner = lan.Joiner("Gus", "127.0.0.1", host.port)
        self.addCleanup(joiner.close)
        sides = wait_for(host.take_match), wait_for(joiner.take_match)
        self.assertTrue(all(sides), joiner.error)
        self.a, self.b = (make_lan_session(side) for side in sides)
        self.addCleanup(self.a.close)
        self.addCleanup(self.b.close)
        return self.a, self.b

    def sync(self, condition):
        def check():
            self.a.update()
            self.b.update()
            return condition()
        self.assertTrue(wait_for(check), (self.a.error, self.b.error, self.a.sans, self.b.sans))

    def play(self, text):
        for uci in text.split():
            side = self.a if self.a.waiting_for_human else self.b
            count = len(side.sans) + 1
            self.assertTrue(side.human_move(chess.Move.from_uci(uci)), uci)
            self.sync(lambda: len(self.a.sans) == len(self.b.sans) == count)

    def settle(self):
        """Gives messages time to arrive."""
        for _ in range(30):
            self.a.update()
            self.b.update()
            time.sleep(0.01)

    def test_whole_game(self):
        a, b = self.pair()
        self.assertEqual(a.players[chess.BLACK].name, "Gus")
        self.assertEqual(b.players[chess.WHITE].name, "Hannah")
        self.assertFalse(b.human_move(chess.Move.from_uci("e2e4")))
        self.play("f2f3 e7e5 g2g4 d8h4")
        self.assertEqual(a.result, (chess.BLACK, "checkmate"))
        self.assertEqual(b.result, a.result)
        a.close()
        self.settle()
        self.assertIsNone(b.error)  # leaving after the game is fine

    def test_host_as_black_and_chess960(self):
        a, b = self.pair(color=chess.BLACK, chess960=True)
        self.assertEqual(a.board.fen(), b.board.fen())
        self.assertTrue(b.board.chess960)
        self.assertTrue(b.waiting_for_human)
        while len(a.sans) < 40 and a.active:
            side = a if a.waiting_for_human else b
            moves = sorted(side.board.legal_moves, key=lambda m: not side.board.is_castling(m))
            self.play(moves[0].uci())
        self.assertEqual(a.board.fen(), b.board.fen())

    def test_promotion(self):
        self.pair()
        self.play("e2e4 a7a5 e4e5 a5a4 e5e6 a4a3 e6f7 e8f7 h2h3 a3b2 h3h4 b2a1n")
        self.assertEqual(self.a.sans[-1], "bxa1=N")

    def test_resign_on_either_turn(self):
        a, b = self.pair()
        b.resign()  # not Black's turn
        self.sync(lambda: a.result)
        self.assertEqual(a.result, (chess.WHITE, "resignation"))
        self.assertEqual(b.result, a.result)

    def test_draw_offer_accepted(self):
        a, b = self.pair()
        self.play("e2e4")
        a.offer_or_accept_draw(chess.WHITE)
        self.sync(lambda: b.draw_offers[chess.WHITE])
        b.offer_or_accept_draw(chess.BLACK)
        self.sync(lambda: a.result)
        self.assertEqual(a.result, (None, "agreement"))
        self.assertEqual(b.result, a.result)

    def test_moving_declines_a_draw(self):
        a, b = self.pair()
        self.play("e2e4")
        a.offer_or_accept_draw(chess.WHITE)
        self.sync(lambda: b.draw_offers[chess.WHITE])
        self.play("e7e5")
        self.assertFalse(a.draw_offers[chess.WHITE] or b.draw_offers[chess.WHITE])

    def test_offer_crossing_a_move_is_dropped_by_both(self):
        a, b = self.pair()
        b.offer_or_accept_draw(chess.BLACK)
        a.human_move(chess.Move.from_uci("e2e4"))  # a has not seen the offer yet
        self.sync(lambda: len(b.sans) == 1)
        self.settle()
        self.assertFalse(a.draw_offers[chess.BLACK] or b.draw_offers[chess.BLACK])
        self.assertTrue(a.active and b.active)

    def test_accept_crossing_the_offerers_move(self):
        a, b = self.pair()
        a.offer_or_accept_draw(chess.WHITE)
        self.sync(lambda: b.draw_offers[chess.WHITE])
        a.human_move(chess.Move.from_uci("e2e4"))
        b.offer_or_accept_draw(chess.BLACK)  # b has not seen the move yet
        self.sync(lambda: a.result and b.result)
        self.assertEqual((a.result, b.result), ((None, "agreement"),) * 2)

    def test_leaving_is_reported(self):
        a, b = self.pair()
        self.play("e2e4")
        b.close()
        self.sync(lambda: a.error)
        self.assertEqual(a.error, "Gus left the game.")

    def test_resigning_then_leaving_at_once(self):
        a, b = self.pair()
        b.resign()
        b.close()
        time.sleep(0.5)  # both messages are waiting before a looks
        a.update()
        self.assertEqual(a.result, (chess.WHITE, "resignation"))

    def test_lost_connection_is_reported(self):
        a, b = self.pair()
        b.players[chess.WHITE]._connection.close()
        self.sync(lambda: a.error)
        self.assertEqual(a.error, "Lost the connection to Gus.")

    def test_final_move_arrives_even_if_the_sender_leaves(self):
        a, b = self.pair()
        self.play("f2f3 e7e5 g2g4")
        b.human_move(chess.Move.from_uci("d8h4"))
        b.close()
        self.sync(lambda: a.result or a.error)
        self.assertEqual(a.result, (chess.BLACK, "checkmate"))

    def test_undo_not_allowed(self):
        self.pair()
        self.play("e2e4")
        self.assertFalse(self.a.undo())

    def test_idle_connection_stays_open(self):
        old = lan.PING_SECONDS, lan.LOST_SECONDS
        lan.PING_SECONDS, lan.LOST_SECONDS = 0.2, 0.8
        try:
            self.pair()
            time.sleep(2)
            self.settle()
            self.assertTrue(self.a.active and self.b.active)
        finally:
            lan.PING_SECONDS, lan.LOST_SECONDS = old

    # --- Finding and joining ---

    def test_search_finds_the_game_and_forgets_it(self):
        port = free_port(socket.SOCK_DGRAM)
        host = self.host(search_port=port)
        finder = lan.Finder(port)
        finder.EXPIRE_SECONDS = 1.5
        self.addCleanup(finder.close)
        games = wait_for(finder.games)
        self.assertEqual(len(games), 1)
        self.assertEqual((games[0][0], games[0][2]), ("Hannah", host.port))
        time.sleep(1.5)
        self.assertEqual(len(finder.games()), 1)
        host.close()
        self.assertTrue(wait_for(lambda: not finder.games()))

    def test_nobody_there(self):
        joiner = lan.Joiner("Gus", "127.0.0.1", free_port(socket.SOCK_STREAM))
        self.assertTrue(wait_for(lambda: joiner.error))
        for bad in ("not an address", "a" * 300, "é..x"):
            joiner = lan.Joiner("Gus", bad, 5)
            self.assertTrue(wait_for(lambda: joiner.error, 12), bad)

    def test_two_hosts_on_one_port(self):
        first = self.host()
        second = self.host(port=first.port)
        self.assertIn("already", second.error)
        self.assertIsNone(second.take_match())

    def test_cancelled_host_stops_listening(self):
        host = self.host()
        host.close()
        time.sleep(0.6)
        joiner = lan.Joiner("Gus", "127.0.0.1", host.port)
        self.assertTrue(wait_for(lambda: joiner.error))

    # --- Bad data ---

    def raw(self, port):
        sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.addCleanup(sock.close)
        return sock

    def test_bad_greetings_do_not_stop_the_host(self):
        host = self.host()
        for junk in (b"GET / HTTP/1.1\r\n\r\n", b"x" * 5000 + b"\n", b"[" * 2000 + b"\n", b"\xff\xfe\n",
                     b'{"type": 5}\n', b'{"type": "hello", "version": 99}\n', b""):
            sock = self.raw(host.port)
            sock.sendall(junk)
            sock.close()
        joiner = lan.Joiner("Gus", "127.0.0.1", host.port)
        self.addCleanup(joiner.close)
        self.assertTrue(wait_for(joiner.take_match, 15), joiner.error)

    def test_different_versions_are_explained(self):
        host = self.host()
        sock = self.raw(host.port)
        sock.sendall(b'{"type": "hello", "version": 99}\n')
        self.assertIn(b"different versions", sock.makefile("rb").readline())

    def test_bad_game_messages_end_the_game_cleanly(self):
        ply = {"ply": 2}
        for message, text in [
            ({"type": "move", "uci": "e7e2", **ply}, "illegal"),
            ({"type": "move", "uci": "0000", **ply}, "illegal"),
            ({"type": "move", "uci": "zz", **ply}, "no sense"),
            ({"type": "move", "uci": 7, **ply}, "no sense"),
            ({"type": "move", "uci": "e7e5", "ply": 9}, "no sense"),
            ({"type": "move"}, "no sense"),
        ]:
            with self.subTest(message):
                host = self.host()
                sock = self.raw(host.port)
                sock.sendall(b'{"type": "hello", "version": 1, "name": "Bad\\u0000\\nname"}\n')
                game = make_lan_session(wait_for(host.take_match))
                self.assertEqual(game.players[chess.BLACK].name, "Badname")
                game.human_move(chess.Move.from_uci("e2e4"))
                sock.sendall(b'{"type": "mystery"}\n{"type": "draw_offer", "ply": "x"}\n{"type": "draw_accept"}\n')
                sock.sendall(json.dumps(message).encode() + b"\n")
                self.assertTrue(wait_for(lambda: game.update() or game.error))
                self.assertIn(text, game.error)
                self.assertFalse(any(game.draw_offers.values()))
                game.close()

    def test_moving_out_of_turn_and_flooding(self):
        for data, text in [(b'{"type": "move", "uci": "e2e4", "ply": 1}\n', "out of turn"),
                           (b'{"type": "x"}\n' * 5000, "Lost")]:
            host = self.host()
            sock = self.raw(host.port)
            sock.sendall(b'{"type": "hello", "version": 1}\n')
            game = make_lan_session(wait_for(host.take_match))
            try:
                sock.sendall(data)
            except OSError:
                pass
            time.sleep(0.3)
            self.assertTrue(wait_for(lambda: game.update() or game.error))
            self.assertIn(text, game.error)
            game.close()

    def test_bad_hosts_are_refused(self):
        good = {"type": "start", "version": 1, "name": "H", "fen": chess.STARTING_FEN,
                "chess960": False, "guest_color": "white"}
        for change in ({"fen": "junk"}, {"fen": "7k/8/8/6Q1/8/8/8/K7 w - - 0 1"}, {"fen": 3},
                       {"guest_color": "purple"}, {"guest_color": []}, {"version": 2}, {"type": "x"}):
            with self.subTest(change), socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen()
                joiner = lan.Joiner("Gus", "127.0.0.1", listener.getsockname()[1])
                sock, _ = listener.accept()
                sock.sendall(json.dumps({**good, **change}).encode() + b"\n")
                self.assertTrue(wait_for(lambda: joiner.error))
                self.assertIsNone(joiner.take_match())
                sock.close()

    def test_names(self):
        self.assertEqual(clean_name("  Ann\n\x00 "), "Ann")
        self.assertEqual(clean_name("x" * 50), "x" * 16)
        for empty in ("", "   ", None, 5):
            self.assertEqual(clean_name(empty), "Player")
        self.assertEqual(Settings().player_name, "Player")


if __name__ == "__main__":
    unittest.main()
