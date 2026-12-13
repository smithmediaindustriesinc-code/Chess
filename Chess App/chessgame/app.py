"""The window, the main loop, and switching between the menu and a game."""

import random

import chess
import pygame

from . import lan
from .engine import ROOT
from .game_screen import GameScreen
from .import_screen import ImportScreen, SavedScreen
from .lan_screens import HostScreen, JoinScreen
from .menu import Menu
from .players import HumanPlayer, RemotePlayer, StockfishPlayer
from .saved_games import Recorder, SavedGames
from .session import Session, new_board
from .settings import Settings
from .teaching_screen import TeachingScreen
from .theme import theme

START_SIZE = (1080, 760)
MIN_SIZE = (860, 620)
FRAMES_PER_SECOND = 60
EVENTS = {"stockfish": "Game against Stockfish", "teaching": "Teaching", "same computer": "Two players here"}


def pick_color(settings):
    if settings.color == "random":
        return random.choice([chess.WHITE, chess.BLACK])
    return settings.color == "white"


def make_session(settings, chess960=None):
    """A game where both players are on this computer."""
    if settings.opponent == "same computer":
        white, black = HumanPlayer("Player 1"), HumanPlayer("Player 2")
    else:
        human = HumanPlayer()  # Stockfish, and Teaching to begin with
        stockfish = StockfishPlayer(settings.level_info(), settings.think_time,
                                    settings.threads, settings.hash_mb)
        white, black = (human, stockfish) if pick_color(settings) else (stockfish, human)
    return Session(white, black, settings.chess960 if chess960 is None else chess960)


def make_lan_session(match):
    human = HumanPlayer()
    remote = RemotePlayer(match.connection, match.opponent, not match.local_color)
    white, black = (human, remote) if match.local_color else (remote, human)
    return Session(white, black, board=match.board)


class App:
    def __init__(self):
        pygame.init()
        self.window = pygame.display.set_mode(START_SIZE, pygame.RESIZABLE)
        pygame.Window.from_display_module().minimum_size = MIN_SIZE
        pygame.display.set_caption("Chess")
        pygame.display.set_icon(pygame.image.load(ROOT / "ASSETS" / "white_pieces" / "white-knight.png"))
        self.settings = Settings.load()
        self.saved = SavedGames()
        self.screen = self._menu()
        self.running = True

    def start_game(self):
        self.settings.save()
        settings = self.settings
        if settings.opponent == "host lan":
            host = lan.Host(settings.player_name, pick_color(settings), new_board(settings.chess960))
            self._show(HostScreen(host, self._start_lan, self.show_menu))
        elif settings.opponent == "join lan":
            self._show(JoinScreen(settings.player_name, self._start_lan, self.show_menu))
        elif settings.opponent == "teaching":
            session = make_session(settings, chess960=False)  # set up any position instead
            self._show(TeachingScreen(session, settings, self.show_menu, self.toggle_theme,
                                      Recorder(self.saved, EVENTS["teaching"])))
        else:
            self._show_game(make_session(settings), EVENTS[settings.opponent])

    def _menu(self):
        return Menu(self.settings, self.start_game, self.start_import, self.show_saved)

    def start_import(self):
        self._show(ImportScreen(self._import, self.show_menu))

    def show_saved(self):
        self._show(SavedScreen(self.saved, self._review, self.show_menu))

    def _import(self, game):
        self._review(game)
        try:
            self.saved.add_import(game)
        except OSError as error:
            self.screen.recorder.problem = f"This game can't be saved: {error.strerror}"

    def _review(self, game):
        """Opens an imported game in Teaching mode, where Stockfish reviews every move."""
        session = Session(HumanPlayer(game.white), HumanPlayer(game.black), board=game.board.copy())
        self._show(TeachingScreen(session, self.settings, self.show_menu, self.toggle_theme,
                                  Recorder(self.saved, EVENTS["teaching"], game), game))

    def _start_lan(self, match):
        self._show_game(make_lan_session(match), "LAN game")

    def _show_game(self, session, event):
        self._show(GameScreen(session, self.settings.show_eval, self.show_menu, self.toggle_theme,
                              Recorder(self.saved, event)))

    def show_menu(self):
        self._show(self._menu())

    def toggle_theme(self):
        self.settings.step("theme", 1)
        self.settings.save()

    def _show(self, screen):
        self.screen.close()
        self.screen = screen

    def run(self):
        clock = pygame.time.Clock()
        while self.running:
            self.step()
            clock.tick(FRAMES_PER_SECOND)
        self.settings.save()
        self.screen.close()
        pygame.quit()

    def step(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            else:
                self.screen.handle(event)
        self.screen.update()
        theme.use(self.settings.theme)
        self.screen.draw(pygame.display.get_surface())
        pygame.display.flip()
