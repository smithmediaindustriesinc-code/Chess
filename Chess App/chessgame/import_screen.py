"""Importing a game (paste it, open a file, or drop one on the window), and the list of saved games."""

import os

import pygame

from . import import_game
from .import_game import ImportProblem
from .theme import theme
from .widgets import Button, draw_text, draw_wrapped, font

WIDTH = 640
ROW_HEIGHT = 58


def clipboard_text():
    try:
        return pygame.scrap.get_text()
    except pygame.error:
        return ""


def ask_for_file():
    """Windows' own "open file" window. Returns a path, or "" if it was cancelled."""
    import tkinter
    from tkinter import filedialog
    root = tkinter.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        return filedialog.askopenfilename(
            parent=root, title="Open a chess game",
            filetypes=[("Chess games", "*.pgn *.txt"), ("All files", "*.*")])
    finally:
        root.destroy()


class GameList:
    """Games to pick from. Only the ones on screen are described, so long lists stay quick."""

    def __init__(self, items, describe, pick, delete=None):
        self.items, self._describe, self._pick = items, describe, pick
        self._delete = delete
        self._first = 0      # first item shown
        self.rows = []       # (rect, item)
        self._buttons = {}   # item -> its Delete button, kept so it can ask "Are you sure?"

    def handle(self, event):
        if event.type == pygame.MOUSEWHEEL:
            self._first = max(0, self._first - event.y)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for rect, item in self.rows:
                if rect.collidepoint(event.pos):
                    if not (self._delete and self._buttons[item].click(event.pos)):
                        self._pick(item)
                    return

    def draw(self, surface, left, y):
        self.rows = []
        fits = max(1, (surface.get_height() - y - 50) // ROW_HEIGHT)
        total = len(self.items)
        self._first = min(self._first, max(0, total - fits))
        last = min(total, self._first + fits)
        more = " Scroll for more." if total > fits else ""
        draw_text(surface, f"Pick a game ({self._first + 1} to {last} of {total}).{more}", (left, y), 16,
                  theme.muted)
        y += 28
        text_width = WIDTH - 24 - (130 if self._delete else 0)
        for item in self.items[self._first:last]:
            rect = pygame.Rect(left, y, WIDTH, ROW_HEIGHT - 6)
            hovering = rect.collidepoint(pygame.mouse.get_pos())
            pygame.draw.rect(surface, theme.hover if hovering else theme.panel, rect, border_radius=6)
            pygame.draw.rect(surface, theme.line, rect, 1, border_radius=6)
            described = self._describe(item)
            draw_text(surface, _fit(described.title, 18, text_width), (left + 12, y + 4), 18, bold=True)
            draw_text(surface, _fit(described.summary, 15, text_width), (left + 12, y + 28), 15, theme.muted)
            if self._delete:
                button = self._buttons.setdefault(
                    item, Button("Delete", lambda item=item: self._delete(item), confirm=True))
                button.rect = pygame.Rect(rect.right - 128, rect.top + 8, 120, rect.height - 16)
                button.draw(surface)
            self.rows.append((rect, item))
            y += ROW_HEIGHT


class ImportScreen:
    def __init__(self, begin, leave):
        self._begin = begin
        self.list = None   # shown when the text holds more than one game
        self.error = None
        self.paste_button = Button("Paste", self._paste, primary=True)
        self.file_button = Button("Open a file", self._open_file)
        self.cancel_button = Button("Cancel", leave)

    def _paste(self):
        self.load(clipboard_text())

    def _open_file(self):
        path = ask_for_file()
        if path:
            self._load_file(path)

    def _load_file(self, path):
        try:
            self.load(import_game.read_file(path))
        except OSError as error:
            self.error = f"That file can't be opened: {error.strerror}"
        except ImportProblem as problem:
            self.error = str(problem)

    def load(self, text):
        self.list, self.error = None, None
        try:
            games = import_game.read_games(text)
        except ImportProblem as problem:
            self.error = str(problem)
            return
        if len(games) == 1:
            self._begin(games[0])
        else:
            self.list = GameList(games, lambda game: game, self._begin)

    def handle(self, event):
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.cancel_button.action()
            elif event.key == pygame.K_v and event.mod & (pygame.KMOD_CTRL | pygame.KMOD_META):
                self._paste()
        elif event.type == pygame.DROPFILE:
            self._load_file(event.file)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and any(
                b.click(event.pos) for b in (self.paste_button, self.file_button, self.cancel_button)):
            return
        elif self.list:
            self.list.handle(event)

    def update(self):
        pass

    def close(self):
        pass

    def draw(self, surface):
        surface.fill(theme.background)
        width, height = surface.get_size()
        left, center = (width - WIDTH) // 2, width // 2
        y = 36 if self.list else max(36, height // 2 - 190)
        draw_text(surface, "Import a game", (center, y), 30, bold=True, anchor="midtop")
        line = pygame.Rect(left, y + 54, WIDTH, 0)
        y = draw_wrapped(
            surface, "Copy a game's PGN (on most chess sites: Share, then Copy PGN) and press Paste, or open "
            "a .pgn file. You can also drop a file here. Stockfish then reviews every move of both players.",
            line, 17, theme.muted) + 14
        for i, button in enumerate((self.paste_button, self.file_button, self.cancel_button)):
            button.rect = pygame.Rect(left + i * (WIDTH + 10) // 3, y, (WIDTH - 20) // 3, 46)
            button.draw(surface)
        y += 62
        if self.error:
            draw_wrapped(surface, self.error, pygame.Rect(left, y, WIDTH, 0), 17, theme.warning, bold=True)
        elif self.list:
            self.list.draw(surface, left, y)


class SavedScreen:
    def __init__(self, saved, begin, leave):
        self._saved, self._begin = saved, begin
        self.error = None
        self.back_button = Button("Back", leave)
        self.folder_button = Button("Open the folder", self._open_folder)
        self.list = GameList(saved.paths(), saved.describe, self._open, self._delete)

    def _open(self, path):
        try:
            self._begin(self._saved.open(path))
        except ImportProblem as problem:
            self.error = str(problem)

    def _delete(self, path):
        try:
            self._saved.delete(path)
            self.list.items = self._saved.paths()
        except OSError as error:
            self.error = f"That game can't be deleted: {error.strerror}"

    def _open_folder(self):
        try:
            self._saved.folder.mkdir(parents=True, exist_ok=True)
            os.startfile(self._saved.folder)
        except (OSError, AttributeError):
            self.error = f"The games are in {self._saved.folder}"

    def handle(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.back_button.action()
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and any(
                b.click(event.pos) for b in (self.back_button, self.folder_button)):
            return
        else:
            self.list.handle(event)

    def update(self):
        pass

    def close(self):
        pass

    def draw(self, surface):
        surface.fill(theme.background)
        width = surface.get_width()
        left = (width - WIDTH) // 2
        draw_text(surface, "Saved games", (width // 2, 36), 30, bold=True, anchor="midtop")
        for i, button in enumerate((self.back_button, self.folder_button)):
            button.rect = pygame.Rect(left + i * (WIDTH + 10) // 2, 94, (WIDTH - 10) // 2, 44)
            button.draw(surface)
        if self.error:
            draw_wrapped(surface, self.error, pygame.Rect(left, 146, WIDTH, 0), 15, theme.warning, bold=True)
        if self.list.items:
            self.list.draw(surface, left, 172)
        else:
            draw_text(surface, "Every game you play or import is saved here.", (width // 2, 190), 18,
                      theme.muted, anchor="midtop")


def _fit(text, size, width):
    """The text, shortened with dots if it is too wide."""
    if font(size, True).size(text)[0] <= width:
        return text
    while text and font(size, True).size(text + "...")[0] > width:
        text = text[:-1]
    return text + "..."
