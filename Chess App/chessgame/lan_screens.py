"""Waiting for a guest, and finding a host."""

import pygame

from . import lan
from .theme import theme
from .widgets import Button, TextField, draw_text

ROW_HEIGHT = 48
WIDTH = 460
MAX_GAMES_SHOWN = 5


class HostScreen:
    def __init__(self, host, begin, leave):
        self._host = host
        self._begin = begin
        self._addresses = lan.local_addresses()
        self.cancel_button = Button("Cancel", leave)

    def handle(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.cancel_button.action()
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.cancel_button.click(event.pos)

    def update(self):
        match = self._host.take_match()
        if match:
            self._begin(match)

    def close(self):
        self._host.close()

    def draw(self, surface):
        surface.fill(theme.background)
        center, y = surface.get_width() // 2, surface.get_height() // 2 - 130
        if self._host.error:
            draw_text(surface, self._host.error, (center, y + 60), 20, theme.warning, anchor="midtop")
        else:
            draw_text(surface, "Waiting for someone to join...", (center, y), 30, bold=True,
                      anchor="midtop")
            draw_text(surface, 'On the other computer, choose "LAN: join a game".',
                      (center, y + 60), 18, theme.muted, anchor="midtop")
            address = " or ".join(self._addresses[:3]) or "unknown (are you connected?)"
            draw_text(surface, f"Your address: {address}", (center, y + 96), 20, anchor="midtop")
            draw_text(surface, "If Windows asks, allow Chess or Python on private networks.",
                      (center, y + 134), 16, theme.muted, anchor="midtop")
        self.cancel_button.rect = pygame.Rect(center - 90, y + 190, 180, 44)
        self.cancel_button.draw(surface)


class JoinScreen:
    def __init__(self, name, begin, leave, search_port=lan.SEARCH_PORT, game_port=lan.GAME_PORT):
        self._name = name
        self._begin = begin
        self._game_port = game_port
        self._finder = lan.Finder(search_port)
        self._joiner = None
        self.error = None
        self.game_buttons = []
        self.address_field = TextField("", 60, "Or type the host's address")
        self.connect_button = Button("Connect", self._connect_typed)
        self.cancel_button = Button("Cancel", leave)

    def _connect_typed(self):
        address = self.address_field.text.strip()
        if address:
            self._connect(address, self._game_port)

    def _connect(self, address, port):
        if self._joiner is None:
            self.error = None
            self._joiner = lan.Joiner(self._name, address, port)

    def handle(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.cancel_button.action()
            return
        if event.type == pygame.KEYDOWN and event.key == pygame.K_RETURN:
            self._connect_typed()
            return
        self.address_field.handle(event)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            buttons = [*self.game_buttons, self.connect_button, self.cancel_button]
            any(button.click(event.pos) for button in buttons)

    def update(self):
        self.game_buttons = [
            Button(f"{name}  ({address})", lambda a=address, p=port: self._connect(a, p))
            for name, address, port in self._finder.games()[:MAX_GAMES_SHOWN]
        ]
        self.connect_button.enabled = self._joiner is None
        if self._joiner is None:
            return
        match = self._joiner.take_match()
        if match:
            self._begin(match)
        elif self._joiner.error:
            self.error = self._joiner.error
            self._joiner = None

    def close(self):
        self._finder.close()
        if self._joiner:
            self._joiner.close()

    def draw(self, surface):
        surface.fill(theme.background)
        center = surface.get_width() // 2
        left = center - WIDTH // 2
        y = max(16, surface.get_height() // 2 - 270)
        draw_text(surface, "Join a LAN game", (center, y), 30, bold=True, anchor="midtop")
        y += 64
        if not self.game_buttons:
            draw_text(surface, "Looking for games on your network...", (center, y + 10), 18,
                      theme.muted, anchor="midtop")
        for i, button in enumerate(self.game_buttons):
            button.rect = pygame.Rect(left, y + i * ROW_HEIGHT, WIDTH, ROW_HEIGHT - 8)
            button.draw(surface)
        y += MAX_GAMES_SHOWN * ROW_HEIGHT + 16
        self.address_field.rect = pygame.Rect(left, y, WIDTH - 130, 40)
        self.address_field.draw(surface)
        self.connect_button.rect = pygame.Rect(left + WIDTH - 120, y, 120, 40)
        self.connect_button.draw(surface)
        message = "Connecting..." if self._joiner else self.error
        if message:
            color = theme.warning if self.error else theme.muted
            draw_text(surface, message, (center, y + 54), 18, color, anchor="midtop")
        self.cancel_button.rect = pygame.Rect(center - 90, y + 92, 180, 44)
        self.cancel_button.draw(surface)
