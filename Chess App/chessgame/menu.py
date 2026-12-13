"""The start screen."""

import pygame

from .settings import MAX_NAME
from .theme import theme
from .widgets import Button, TextField, draw_text

ROW_HEIGHT = 44
WIDTH = 560

OPPONENT_NAMES = {
    "stockfish": "Stockfish",
    "teaching": "Teaching",
    "same computer": "Someone here",
    "host lan": "LAN: host a game",
    "join lan": "LAN: join a game",
}
START_LABELS = {"host lan": "Host game", "join lan": "Find games"}

ANY = set(OPPONENT_NAMES)
ENGINE = {"stockfish", "teaching"}
LOCAL = {"stockfish", "same computer"}
LAN = {"host lan", "join lan"}


def _on_off(value):
    return "On" if value else "Off"


def _seconds(value):
    return f"{value:g} second" + ("" if value == 1 else "s")


# setting name, label, how to show the value, which opponents it applies to
ROWS = [
    ("opponent", "Play against", OPPONENT_NAMES.get, ANY),
    ("player_name", "Your name", str, LAN),
    ("color", "Your color", str.title, ENGINE | {"host lan"}),  # in Teaching, the side you start with
    ("level", "Difficulty", str, ENGINE),
    ("think_time", "Thinking time", _seconds, ENGINE),
    ("threads", "CPU threads", str, ENGINE),
    ("hash_mb", "Engine memory", lambda v: f"{v} MB", ENGINE),
    ("show_eval", "Evaluation bar", _on_off, LOCAL),
    ("chess960", "Chess960", _on_off, LOCAL | {"host lan"}),
    ("theme", "Appearance", str.title, ANY),
]


class Menu:
    def __init__(self, settings, start, start_import, show_saved):
        self.settings = settings
        self._start = start
        self.start_button = Button("Start game", self._start_game, primary=True)
        self.import_button = Button("Import a game", start_import)
        self.saved_button = Button("Saved games", show_saved)
        self.name_field = TextField(settings.player_name, MAX_NAME)
        self.steppers = {
            name: (Button("<", lambda n=name: settings.step(n, -1)),
                   Button(">", lambda n=name: settings.step(n, 1)))
            for name, *_ in ROWS if name != "player_name"
        }

    def visible_rows(self):
        return [row for row in ROWS if self.settings.opponent in row[3]]

    def _start_game(self):
        self.settings.set_name(self.name_field.text)
        self._start()

    def handle(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_RETURN:
            self._start_game()
            return
        if self.settings.opponent in LAN:
            self.name_field.handle(event)
        if event.type != pygame.MOUSEBUTTONDOWN or event.button != 1:
            return
        buttons = [self.start_button, self.import_button, self.saved_button]
        for name, *_ in self.visible_rows():
            buttons.extend(self.steppers.get(name, ()))
        any(button.click(event.pos) for button in buttons)

    def update(self):
        pass

    def close(self):
        self.settings.set_name(self.name_field.text)

    def draw(self, surface):
        surface.fill(theme.background)
        rows = self.visible_rows()
        width, height = surface.get_size()
        left = (width - WIDTH) // 2
        y = max(16, (height - (ROW_HEIGHT * len(rows) + 210)) // 2)
        draw_text(surface, "Chess", (width // 2, y), 44, bold=True, anchor="midtop")
        y += 84
        for name, label, show, _ in rows:
            middle = y + ROW_HEIGHT // 2
            draw_text(surface, label, (left, middle), 20, anchor="midleft")
            area = pygame.Rect(left + 230, middle - 18, WIDTH - 230, 36)
            if name == "player_name":
                self.name_field.rect = area
                self.name_field.draw(surface)
            else:
                back, forward = self.steppers[name]
                back.rect = pygame.Rect(area.left, area.top, 40, 36)
                forward.rect = pygame.Rect(area.right - 40, area.top, 40, 36)
                draw_text(surface, show(getattr(self.settings, name)), area.center, 20,
                          bold=True, anchor="center")
                back.draw(surface)
                forward.draw(surface)
            y += ROW_HEIGHT
        draw_text(surface, self._note(), (width // 2, y + 8), 16, theme.muted, anchor="midtop")
        self.start_button.label = START_LABELS.get(self.settings.opponent, "Start game")
        for i, button in enumerate((self.start_button, self.import_button, self.saved_button)):
            button.rect = pygame.Rect(left + i * (WIDTH + 12) // 3, y + 44, (WIDTH - 24) // 3, 48)
            button.draw(surface)

    def _note(self):
        opponent = self.settings.opponent
        if opponent == "teaching":
            return "Set up any position, hand either side to Stockfish, and see every move reviewed."
        if opponent == "same computer":
            return "Two people take turns on this computer."
        if opponent == "host lan":
            return "Someone on your network joins you. Hints and evaluation are off."
        if opponent == "join lan":
            return "The host picks the colors. Hints and evaluation are off."
        level = self.settings.level_info()
        if level.random_chance:
            return f"Stockfish's weakest setting, with {level.random_chance:.0%} random moves."
        if level.elo:
            return f"Aims for an Elo rating of about {level.elo}."
        return "Stockfish at full strength."
