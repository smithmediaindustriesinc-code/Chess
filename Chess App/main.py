"""Start the chess game.

Run this file with any Python 3. If that Python is missing the game's
libraries, this file switches to the project's own Python in .venv,
setting .venv up first if it does not exist yet.
"""

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VENV = HERE / ".venv"
VENV_PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
REQUIREMENTS = HERE / "requirements.txt"


def has_libraries():
    try:
        import chess  # noqa: F401
        import pygame  # noqa: F401
    except ImportError:
        return False
    return True


def running_in_venv():
    try:
        return Path(sys.executable).resolve() == VENV_PYTHON.resolve()
    except OSError:
        return False


def set_up_venv():
    print("Setting up the game's Python in .venv (first run only)...")
    subprocess.check_call([sys.executable, "-m", "venv", str(VENV)])
    subprocess.check_call([str(VENV_PYTHON), "-m", "pip", "install", "-r", str(REQUIREMENTS)])


def relaunch_in_venv():
    if not VENV_PYTHON.exists():
        set_up_venv()
    else:
        check = subprocess.run([str(VENV_PYTHON), "-c", "import chess, pygame"],
                               capture_output=True)
        if check.returncode != 0:
            print("Installing the game's libraries into .venv...")
            subprocess.check_call([str(VENV_PYTHON), "-m", "pip", "install", "-r", str(REQUIREMENTS)])
    result = subprocess.run([str(VENV_PYTHON), str(HERE / "main.py")] + sys.argv[1:], cwd=HERE)
    sys.exit(result.returncode)


if __name__ == "__main__":
    if not has_libraries():
        if running_in_venv():
            sys.exit("The game's libraries are missing. Run: pip install -r requirements.txt")
        relaunch_in_venv()
    os.chdir(HERE)
    sys.path.insert(0, str(HERE))
    from chessgame.app import App
    App().run()
