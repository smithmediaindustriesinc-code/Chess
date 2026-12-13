"""Connects two copies of the game on the same network.

The host listens for a guest (TCP) and answers searches for games (UDP). Once joined, the
two sides exchange one JSON message per line. Nothing received is trusted: messages are
size-limited and checked, and Session verifies that every move is legal.
"""

import json
import queue
import secrets
import socket
import threading
import time
from collections import deque
from dataclasses import dataclass

import chess

from .settings import clean_name

VERSION = 1
GAME_PORT = 52734
SEARCH_PORT = 52735
MAX_MESSAGE = 2048      # bytes
MAX_WAITING = 200       # unread messages before the other side is cut off
PING_SECONDS = 3
LOST_SECONDS = 12       # silence after which the connection counts as lost
HANDSHAKE_SECONDS = 5
SEARCH = b"chess-lan-search"


@dataclass
class Match:
    """A guest and host that have agreed to play."""
    connection: "Connection"
    opponent: str
    board: chess.Board
    local_color: chess.Color


class Connection:
    def __init__(self, sock):
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._socket = sock
        self._reader = sock.makefile("rb")
        self._inbox = deque()
        self._outbox = queue.Queue()
        self.lost = False   # True once nothing more can be received
        self._closed = False
        self._sender = threading.Thread(target=self._send, daemon=True)

    # Used directly only during the handshake, before start().
    def write(self, message):
        self._socket.sendall(json.dumps(message).encode() + b"\n")

    def read(self):
        line = self._reader.readline(MAX_MESSAGE + 1)
        if not line.endswith(b"\n"):
            raise ConnectionError("connection closed or message too long")
        message = json.loads(line)
        if not isinstance(message, dict) or not isinstance(message.get("type"), str):
            raise ValueError("not a message")
        return message

    def start(self):
        """Begins sending and receiving in the background."""
        self._socket.settimeout(LOST_SECONDS)
        threading.Thread(target=self._receive, daemon=True).start()
        self._sender.start()

    def send(self, kind, **details):
        if not self._closed:
            self._outbox.put({"type": kind, **details})

    def peek(self):
        return self._inbox[0] if self._inbox else None

    def pop(self):
        return self._inbox.popleft()

    def close(self):
        """Sends anything still waiting, then disconnects."""
        if not self._closed:
            self._closed = True
            self._outbox.put(None)
            self._sender.join(timeout=1)

    def abort(self):
        """Disconnects at once. For connections that never finished the handshake."""
        self._closed = True
        self._reader.close()
        self._socket.close()

    def _receive(self):
        try:
            while len(self._inbox) < MAX_WAITING:
                message = self.read()
                if message["type"] != "ping":
                    self._inbox.append(message)
        except (OSError, ValueError, RecursionError):
            pass
        self.lost = True
        self._reader.close()

    def _send(self):
        try:
            while True:
                try:
                    message = self._outbox.get(timeout=PING_SECONDS)
                except queue.Empty:
                    message = {"type": "ping"}
                if message is None:
                    break
                self.write(message)
            self._socket.shutdown(socket.SHUT_WR)
            time.sleep(0.1)  # lets the last message arrive before the line is cut
            self._socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._socket.close()


def local_addresses():
    """This computer's addresses on the local network, the likeliest one first."""
    found = []
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))  # picks a network card; sends nothing
        found.append(probe.getsockname()[0])
    except OSError:
        pass
    finally:
        probe.close()
    try:
        found.extend(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    usable = [a for a in found if not a.startswith(("127.", "169.254.", "0."))]
    return list(dict.fromkeys(usable))


class Host:
    """Waits for one guest. Check `error` and `take_match()` every frame."""

    def __init__(self, name, color, board, port=GAME_PORT, search_port=SEARCH_PORT):
        self.error = None
        self._name, self._color, self._board = name, color, board
        self._match = None
        self._closed = False
        self._lock = threading.Lock()
        self._id = secrets.token_hex(8)
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            self._listener.bind(("", port))
            self._listener.listen(2)
        except OSError:
            self._listener.close()
            self.port = None
            self.error = "Could not host. Is another game already being hosted on this computer?"
            return
        self._listener.settimeout(0.3)
        self.port = self._listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()
        threading.Thread(target=self._answer_searches, args=(search_port,), daemon=True).start()

    def take_match(self):
        with self._lock:
            match, self._match = self._match, None
            return match

    def close(self):
        with self._lock:
            self._closed = True
            match, self._match = self._match, None
        if match:
            match.connection.close()

    def _accept(self):
        while not self._closed:
            try:
                sock, _ = self._listener.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            sock.settimeout(HANDSHAKE_SECONDS)
            connection = Connection(sock)
            try:
                match = self._greet(connection)
            except (OSError, ValueError, RecursionError):
                match = None
            if match is None:
                connection.abort()
                continue
            with self._lock:
                if self._closed:
                    connection.close()
                self._match = None if self._closed else match
                self._closed = True
            break
        self._listener.close()

    def _greet(self, connection):
        hello = connection.read()
        if hello["type"] != "hello":
            return None
        if hello.get("version") != VERSION:
            connection.write({"type": "refused", "reason": "The two games are different versions."})
            return None
        connection.write({
            "type": "start",
            "version": VERSION,
            "name": self._name,
            "fen": self._board.fen(),
            "chess960": self._board.chess960,
            "guest_color": chess.COLOR_NAMES[not self._color],
        })
        connection.start()
        return Match(connection, clean_name(hello.get("name")), self._board, self._color)

    def _answer_searches(self, port):
        answer = json.dumps({"game": "chess-lan", "version": VERSION, "id": self._id,
                             "name": self._name, "port": self.port}).encode()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            try:
                sock.bind(("", port))
            except OSError:
                return  # guests can still type the address
            sock.settimeout(0.3)
            while not self._closed:
                try:
                    data, address = sock.recvfrom(64)
                    if data == SEARCH:
                        sock.sendto(answer, address)
                except OSError:
                    pass


class Finder:
    """Searches the local network for hosted games."""

    EXPIRE_SECONDS = 4

    def __init__(self, search_port=SEARCH_PORT):
        self._port = search_port
        self._found = {}  # host id -> (name, address, port, last seen)
        self._lock = threading.Lock()
        self._closed = False
        threading.Thread(target=self._search, daemon=True).start()

    def games(self):
        """[(name, address, port)] for every game seen recently."""
        with self._lock:
            now = time.monotonic()
            return [(name, address, port) for name, address, port, seen in self._found.values()
                    if now - seen < self.EXPIRE_SECONDS]

    def close(self):
        self._closed = True

    def _search(self):
        targets = ["127.0.0.1", "255.255.255.255"]
        targets += [a.rsplit(".", 1)[0] + ".255" for a in local_addresses()]
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.settimeout(0.2)
            next_search = 0
            while not self._closed:
                if time.monotonic() >= next_search:
                    next_search = time.monotonic() + 1
                    for target in targets:
                        try:
                            sock.sendto(SEARCH, (target, self._port))
                        except OSError:
                            pass
                try:
                    data, address = sock.recvfrom(1024)
                    self._note(json.loads(data), address[0])
                except (OSError, ValueError, RecursionError):
                    pass

    def _note(self, reply, address):
        if not isinstance(reply, dict) or reply.get("game") != "chess-lan":
            return
        host, port = reply.get("id"), reply.get("port")
        if reply.get("version") != VERSION or not isinstance(host, str):
            return
        if type(port) is not int or not 0 < port < 65536:
            return
        with self._lock:
            if host in self._found:
                address = self._found[host][1]  # the same game can answer on several addresses
            elif len(self._found) >= 50:
                return
            self._found[host] = (clean_name(reply.get("name")), address, port, time.monotonic())


class Joiner:
    """Connects to a host. Check `error` and `take_match()` every frame."""

    def __init__(self, name, address, port=GAME_PORT):
        self.error = None
        self._name = name
        self._match = None
        self._closed = False
        self._lock = threading.Lock()
        threading.Thread(target=self._join, args=(address, port), daemon=True).start()

    take_match = Host.take_match
    close = Host.close

    def _join(self, address, port):
        try:
            sock = socket.create_connection((address, port), timeout=HANDSHAKE_SECONDS)
        except (OSError, ValueError):  # ValueError: text that cannot be an address
            self.error = f"Could not connect to {address}."
            return
        connection = Connection(sock)
        try:
            connection.write({"type": "hello", "version": VERSION, "name": self._name})
            match = self._read_start(connection)
        except (OSError, ValueError, RecursionError):
            connection.abort()
            self.error = self.error or f"{address} did not answer correctly."
            return
        with self._lock:
            if self._closed:
                connection.close()
            else:
                self._match = match

    def _read_start(self, connection):
        start = connection.read()
        if start["type"] == "refused":
            self.error = str(start.get("reason"))[:100]
            raise ValueError("refused")
        if start["type"] != "start" or start.get("version") != VERSION:
            raise ValueError("unexpected reply")
        fen, color = start.get("fen"), start.get("guest_color")
        if not isinstance(fen, str) or color not in chess.COLOR_NAMES:
            raise ValueError("bad start message")
        board = chess.Board(fen, chess960=start.get("chess960") is True)
        if board.chess960_pos() is None or (not board.chess960 and board.fen() != chess.STARTING_FEN):
            raise ValueError("bad position")
        connection.start()
        return Match(connection, clean_name(start.get("name")), board, color == "white")
