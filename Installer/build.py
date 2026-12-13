"""Builds the files people download, into the Downloads folder next to this one:

    Chess-Windows.zip     the PC app, which the installer unpacks
    Chess-Installer.exe   the installer
    Chess-Android.apk     copied from Chess Android, which Gradle builds

Run it with this folder's own Python:
    .venv\\Scripts\\python.exe build.py
"""

import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
APP = ROOT / "Chess App"
DOWNLOADS = ROOT / "Downloads"
APK = ROOT / "Chess Android" / "app" / "build" / "outputs" / "apk" / "release" / "app-release.apk"


def make_icon(path):
    """The white knight as a Windows icon."""
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    import pygame
    pygame.display.set_mode((1, 1))
    knight = pygame.image.load(APP / "ASSETS" / "white_pieces" / "white-knight.png")
    pictures = []
    for size in (16, 32, 48, 256):
        picture = pygame.Surface((size, size), pygame.SRCALPHA)
        pygame.draw.rect(picture, (46, 111, 64), picture.get_rect(), border_radius=size // 6)
        picture.blit(pygame.transform.smoothscale(knight.convert_alpha(), (size, size)), (0, 0))
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "icon.png"
            pygame.image.save(picture, str(file))
            pictures.append((size, file.read_bytes()))
    start = 6 + 16 * len(pictures)
    header, body = struct.pack("<HHH", 0, 1, len(pictures)), b""
    for size, data in pictures:
        header += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), start + len(body))
        body += data
    path.write_bytes(header + body)


def pyinstaller(script, name, work, *options):
    subprocess.check_call([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
                           "--log-level", "WARN", "--name", name, "--icon", str(HERE / "chess.ico"),
                           "--distpath", str(work / "dist"), "--workpath", str(work / "work"),
                           "--specpath", str(work), *options, str(script)])
    return work / "dist"


def main():
    DOWNLOADS.mkdir(exist_ok=True)
    make_icon(HERE / "chess.ico")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        work = Path(folder)
        engine, = (APP / "stockfish").glob("stockfish*.exe")
        data = [(APP / "ASSETS", "ASSETS"), (engine, "stockfish"),
                (APP / "stockfish" / "Copying.txt", "stockfish"), (APP / "stockfish" / "AUTHORS", "stockfish"),
                (ROOT / "LICENSE", ".")]
        options = [word for source, place in data for word in ("--add-data", f"{source}{os.pathsep}{place}")]
        app = pyinstaller(APP / "main.py", "Chess", work, "--paths", str(APP), *options) / "Chess"
        with zipfile.ZipFile(DOWNLOADS / "Chess-Windows.zip", "w", zipfile.ZIP_DEFLATED) as package:
            for path in sorted(app.rglob("*")):
                package.write(path, path.relative_to(app))
        built = pyinstaller(HERE / "installer.py", "Chess-Installer", work, "--onefile",
                            "--add-data", f"{HERE / 'chess.ico'}{os.pathsep}.")
        shutil.copy2(built / "Chess-Installer.exe", DOWNLOADS)
    if APK.exists():
        shutil.copy2(APK, DOWNLOADS / "Chess-Android.apk")
    for path in sorted(DOWNLOADS.iterdir()):
        print(f"{path.name}  {path.stat().st_size / 1_000_000:.1f} MB")


if __name__ == "__main__":
    main()
