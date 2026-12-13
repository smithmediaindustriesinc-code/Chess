"""Light and dark colors. Read them at draw time, e.g. theme.text, so switching is instant."""

PALETTES = {
    "light": {
        "background": (233, 235, 238),
        "panel": (255, 255, 255),
        "hover": (236, 240, 245),
        "line": (190, 194, 200),
        "text": (28, 30, 33),
        "muted": (95, 99, 104),
        "accent": (46, 111, 64),
        "warning": (180, 40, 40),
        "board_dim": (255, 255, 255),
    },
    "dark": {
        "background": (32, 33, 36),
        "panel": (45, 47, 51),
        "hover": (58, 61, 66),
        "line": (84, 88, 94),
        "text": (232, 234, 237),
        "muted": (164, 169, 176),
        "accent": (62, 135, 82),
        "warning": (242, 120, 110),
        "board_dim": (190, 192, 198),  # multiplied into the board so it is less glaring
    },
}


class Theme:
    def __init__(self):
        self.use("light")

    def use(self, name):
        self.name = name
        self.__dict__.update(PALETTES[name])


theme = Theme()
