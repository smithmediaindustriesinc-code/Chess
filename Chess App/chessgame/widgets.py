"""Colors, text and buttons shared by the screens."""

import math
import time
from functools import lru_cache

import pygame

from .theme import theme


@lru_cache(maxsize=None)
def font(size, bold=False):
    return pygame.font.SysFont("segoeui,arial", size, bold=bold)


def draw_text(surface, text, position, size=18, color=None, bold=False, anchor="topleft"):
    image = font(size, bold).render(text, True, color or theme.text)
    rect = image.get_rect(**{anchor: position})
    surface.blit(image, rect)
    return rect


def draw_wrapped(surface, text, rect, size=18, color=None, bold=False):
    """Draws text over as many lines as needed and returns the bottom edge."""
    face, line, y = font(size, bold), "", rect.top
    for word in text.split() + [None]:
        longer = f"{line} {word}".strip()
        if word is not None and (not line or face.size(longer)[0] <= rect.width):
            line = longer
            continue
        draw_text(surface, line, (rect.left, y), size, color, bold)
        y += face.get_linesize()
        line = word
    return y


class TextField:
    """One line of typing. Click it first to type."""

    def __init__(self, text, max_length, hint=""):
        self.text, self.max_length, self.hint = text, max_length, hint
        self.focused = False
        self.rect = pygame.Rect(0, 0, 0, 0)

    def handle(self, event):
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.focused = self.rect.collidepoint(event.pos)
        elif event.type == pygame.KEYDOWN and self.focused:
            if event.key == pygame.K_BACKSPACE:
                self.text = self.text[:-1]
            elif event.unicode and event.unicode.isprintable():
                self.text = (self.text + event.unicode)[:self.max_length]

    def draw(self, surface):
        pygame.draw.rect(surface, theme.panel, self.rect, border_radius=6)
        pygame.draw.rect(surface, theme.accent if self.focused else theme.line, self.rect,
                         2 if self.focused else 1, border_radius=6)
        inside = self.rect.inflate(-20, -4)
        clip = surface.get_clip()
        surface.set_clip(inside)
        end = inside.left
        if self.text:
            wide = font(18).size(self.text)[0] > inside.width - 4
            spot = (inside.right - 4, inside.centery) if wide else (inside.left, inside.centery)
            end = draw_text(surface, self.text, spot, 18, anchor="midright" if wide else "midleft").right
        elif not self.focused:
            draw_text(surface, self.hint, (inside.left, inside.centery), 18, theme.muted, anchor="midleft")
        if self.focused and time.monotonic() % 1 < 0.5:
            pygame.draw.line(surface, theme.text, (end + 1, inside.top + 5), (end + 1, inside.bottom - 5))
        surface.set_clip(clip)


class Button:
    """A clickable button. With confirm=True it must be clicked twice."""

    CONFIRM_SECONDS = 3

    def __init__(self, label, action, confirm=False, primary=False):
        self.label, self.action = label, action
        self.confirm, self.primary = confirm, primary
        self.enabled = True
        self.rect = pygame.Rect(0, 0, 0, 0)
        self._armed_until = 0

    @property
    def _armed(self):
        return time.monotonic() < self._armed_until

    def click(self, position):
        if not self.enabled or not self.rect.collidepoint(position):
            return False
        if self.confirm and not self._armed:
            self._armed_until = time.monotonic() + self.CONFIRM_SECONDS
        else:
            self._armed_until = 0
            self.action()
        return True

    def draw(self, surface):
        hovering = self.enabled and self.rect.collidepoint(pygame.mouse.get_pos())
        fill, color = (theme.hover if hovering else theme.panel), theme.text
        if self.primary:
            fill, color = theme.accent, (255, 255, 255)
        if not self.enabled:
            color = theme.line
        pygame.draw.rect(surface, fill, self.rect, border_radius=6)
        if not self.primary:
            pygame.draw.rect(surface, theme.line, self.rect, 1, border_radius=6)
        label = "Are you sure?" if self._armed else self.label
        draw_text(surface, label, self.rect.center, 17, theme.warning if self._armed else color,
                  bold=self.primary, anchor="center")


def draw_badge(surface, label, center, radius):
    """A review label's round colored badge, e.g. "??" for a blunder or a star for the best move."""
    _, symbol, color = label
    x, y = center
    pygame.draw.circle(surface, color, (x, y), radius)
    pygame.draw.circle(surface, (255, 255, 255), (x, y), radius, max(1, radius // 7))
    white = (255, 255, 255)
    if symbol == "star":
        points = []
        for i in range(10):
            reach = radius * (0.62 if i % 2 == 0 else 0.26)
            angle = math.radians(-90 + 36 * i)
            points.append((x + reach * math.cos(angle), y + reach * math.sin(angle)))
        pygame.draw.polygon(surface, white, points)
    elif symbol == "check":
        width = max(2, round(radius / 4))
        pygame.draw.lines(surface, white, False, [(x - radius * 0.45, y + radius * 0.02),
                                                  (x - radius * 0.12, y + radius * 0.35),
                                                  (x + radius * 0.48, y - radius * 0.35)], width)
    else:
        size = round(radius * (1.15 if len(symbol) == 1 else 0.95))
        draw_text(surface, symbol, (x, y + 1), size, white, bold=True, anchor="center")
