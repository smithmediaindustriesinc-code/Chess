"""The Chess installer: shows every download in the GitHub repo, and installs the Windows app.

Run it with --uninstall to remove the app (Windows' own "Installed apps" list does that).
"""

import hashlib
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

REPO = "smithmediaindustriesinc-code/Chess"
RELEASES = f"https://api.github.com/repos/{REPO}/releases?per_page=100"
HEADERS = {"User-Agent": "Chess-Installer", "Accept": "application/vnd.github+json"}
LOCAL = Path(os.environ.get("LOCALAPPDATA") or Path.home())
APP_FOLDER = LOCAL / "Programs" / "Chess"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Chess"
UNINSTALLER = "Uninstall Chess.exe"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Problem(Exception):
    """Something the user should read."""


# --- What the repo offers ---

@dataclass(frozen=True)
class Download:
    version: str
    name: str            # e.g. "Chess for Windows"
    about: str
    file: str            # the name to save it as
    url: str
    size: int            # bytes, or 0 if unknown
    sha256: str | None
    installs: bool       # the Windows app, which this program can install


def read_releases(releases):
    """Turns GitHub's answer into downloads, newest release first."""
    found = []
    for release in releases:
        if release.get("draft"):
            continue
        version = release["tag_name"].removeprefix("v")
        offered = []
        for asset in release.get("assets", []):
            file = Path(asset["name"]).name
            lower = file.lower()
            if "installer" in lower and lower.endswith(".exe"):
                continue  # that's this program
            installs = "windows" in lower and lower.endswith(".zip")
            if installs:
                name, about = "Chess for Windows", "The PC app. Installs on this computer."
            elif lower.endswith(".apk"):
                name, about = "Chess for Android", "Saved to Downloads. Copy it to your phone and tap it there."
            else:
                name, about = file, "Saved to Downloads."
            digest = asset.get("digest") or ""
            sha256 = digest.removeprefix("sha256:") if digest.startswith("sha256:") else None
            offered.append(Download(version, name, about, file, asset["browser_download_url"],
                                    asset.get("size", 0), sha256, installs))
        found += sorted(offered, key=lambda download: not download.installs)  # the Windows app first
        found.append(Download(version, "Source code", "For programmers. Saved to Downloads.",
                              f"Chess-{Path(version).name}-source.zip",
                              f"https://github.com/{REPO}/archive/refs/tags/{release['tag_name']}.zip", 0, None, False))
    return found


def open_url(url, timeout=30):
    if not url.startswith("https://"):
        raise Problem("That download has an unsafe address.")
    try:
        return urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=timeout)
    except urllib.error.HTTPError as error:
        if error.code in (403, 429):
            raise Problem("GitHub is busy. Try again in a few minutes.") from error
        raise Problem(f"GitHub answered with an error ({error.code}).") from error
    except OSError as error:
        raise Problem("Can't reach GitHub. Are you connected to the internet?") from error


def get_downloads():
    with open_url(RELEASES) as answer:
        try:
            return read_releases(json.load(answer))
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise Problem("GitHub's answer made no sense.") from error


def fetch(download, path, progress=lambda done, total: None):
    """Downloads a file and checks it is complete and unchanged."""
    part = path.with_name(path.name + ".part")
    check, done = hashlib.sha256(), 0
    try:
        with open_url(download.url) as answer, open(part, "wb") as file:
            total = download.size or int(answer.headers.get("Content-Length") or 0)
            while block := answer.read(1 << 18):
                file.write(block)
                check.update(block)
                done += len(block)
                progress(done, total)
        if download.size and done != download.size or download.sha256 and check.hexdigest() != download.sha256:
            raise Problem("The download was damaged on the way. Please try again.")
        os.replace(part, path)
    except OSError as error:
        raise Problem(f"The download stopped: {error}") from error
    finally:
        part.unlink(missing_ok=True)


# --- Installing ---

def install(download, folder=APP_FOLDER, progress=lambda done, total: None, desktop=True, register=True):
    if not download.sha256:
        raise Problem("This download can't be checked, so it wasn't installed.")
    new, old = folder.with_name(folder.name + ".new"), folder.with_name(folder.name + ".old")
    package = folder.with_name(folder.name + ".zip")
    try:
        folder.parent.mkdir(parents=True, exist_ok=True)
        for leftover in (new, old):
            shutil.rmtree(leftover, ignore_errors=True)
        fetch(download, package, progress)
        progress(0, 0)
        with zipfile.ZipFile(package) as files:
            files.extractall(new)
        if not (new / "Chess.exe").is_file():
            raise Problem("That download isn't the Chess app.")
        (new / "version.txt").write_text(download.version, encoding="utf-8")
        if getattr(sys, "frozen", False):
            shutil.copy2(sys.executable, new / UNINSTALLER)
        if folder.exists():
            try:
                os.replace(folder, old)
            except OSError as error:
                raise Problem("Chess is open. Close it, then try again.") from error
        os.replace(new, folder)
    except (OSError, zipfile.BadZipFile) as error:
        raise Problem(f"Couldn't install: {error}") from error
    finally:
        package.unlink(missing_ok=True)
        shutil.rmtree(new, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)
    if register:
        make_shortcuts(folder / "Chess.exe", desktop)
        list_in_windows(folder, download.version)


def installed_version(folder=APP_FOLDER):
    try:
        return (folder / "version.txt").read_text(encoding="utf-8").strip() if (folder / "Chess.exe").is_file() else None
    except OSError:
        return None


def _powershell(script, **values):
    """Runs a script. Values arrive as environment variables, so odd characters in paths are safe."""
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                   env=os.environ | values, creationflags=NO_WINDOW, check=False, timeout=60)


def make_shortcuts(target, desktop=True):
    places = "'Programs', 'Desktop'" if desktop else "'Programs'"
    _powershell(f"""
        $shell = New-Object -ComObject WScript.Shell
        foreach ($place in {places}) {{
            $link = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath($place)) 'Chess.lnk'))
            $link.TargetPath = $env:CHESS_TARGET
            $link.WorkingDirectory = Split-Path $env:CHESS_TARGET
            $link.Save()
        }}""", CHESS_TARGET=str(target))


def list_in_windows(folder, version):
    """Adds Chess to Windows' "Installed apps", where it can be uninstalled."""
    import winreg
    uninstaller = folder / UNINSTALLER
    if not uninstaller.exists():
        return
    size = sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
        for name, value in {
            "DisplayName": "Chess", "DisplayVersion": version, "Publisher": REPO.split("/")[0],
            "DisplayIcon": str(folder / "Chess.exe"), "InstallLocation": str(folder),
            "UninstallString": f'"{uninstaller}" --uninstall',
        }.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, size // 1024)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)


def uninstall(folder=APP_FOLDER):
    """Removes the app. Saved games and settings are in another folder, and stay."""
    import winreg
    program = folder / "Chess.exe"
    if program.exists():
        try:
            program.unlink()  # fails while the game is open, before anything else is touched
        except OSError as error:
            raise Problem("Chess is open. Close it, then try again.") from error
    _powershell("""
        $shell = New-Object -ComObject WScript.Shell
        foreach ($place in 'Programs', 'Desktop') {
            $path = Join-Path ([Environment]::GetFolderPath($place)) 'Chess.lnk'
            if ((Test-Path -LiteralPath $path) -and $shell.CreateShortcut($path).TargetPath -eq $env:CHESS_TARGET) {
                Remove-Item -LiteralPath $path
            }
        }""", CHESS_TARGET=str(program))
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except OSError:
        pass
    shutil.rmtree(folder, ignore_errors=True)
    if folder.exists():  # this very program is inside it: finish once it has closed
        subprocess.Popen(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "Wait-Process -Id $env:CHESS_ID -ErrorAction SilentlyContinue; Start-Sleep 2; "
             "Remove-Item -LiteralPath $env:CHESS_FOLDER -Recurse -Force"],
            env=os.environ | {"CHESS_ID": str(os.getpid()), "CHESS_FOLDER": str(folder)},
            cwd=folder.parent, creationflags=NO_WINDOW)


def downloads_folder():
    """Windows' Downloads folder, wherever the user keeps it."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            value, _ = winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")
            folder = Path(os.path.expandvars(value))
            if folder.is_dir():
                return folder
    except OSError:
        pass
    return Path.home()


def free_name(path):
    number, first = 2, path
    while path.exists():
        path, number = first.with_stem(f"{first.stem} ({number})"), number + 1
    return path


# --- The window ---

def size_text(size):
    return f"{size / 1_000_000:.0f} MB" if size >= 1_000_000 else f"{max(1, size // 1000)} KB" if size else ""


BACK, PANEL, TEXT, MUTED, LINE, GREEN, RED = "#e9ebee", "#ffffff", "#1c1e21", "#5f6368", "#bec2c8", "#2e6f40", "#b42828"


class Window:
    def __init__(self):
        import tkinter as tk
        from tkinter import ttk
        self.tk = tk
        self.root = root = tk.Tk()
        root.title("Chess Installer")
        root.configure(bg=BACK)
        scale = root.winfo_fpixels("1i") / 96
        root.geometry(f"{int(680 * scale)}x{int(600 * scale)}")
        root.minsize(int(560 * scale), int(400 * scale))
        icon = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "chess.ico"
        if icon.exists():
            root.iconbitmap(str(icon))
        self.events = queue.Queue()  # things for the window to do, from background threads
        self.busy = False
        self.buttons = []

        self.label("Chess", 22, bold=True).pack(pady=(18, 0))
        self.subtitle = self.label("Looking for downloads...", 10, MUTED)
        self.subtitle.pack(pady=(0, 10))

        bottom = tk.Frame(root, bg=BACK)
        bottom.pack(side="bottom", fill="x", padx=20, pady=14)
        self.desktop = tk.BooleanVar(value=True)
        tk.Checkbutton(bottom, text="Put a shortcut on the desktop", variable=self.desktop, bg=BACK, fg=TEXT,
                       activebackground=BACK, font=("Segoe UI", 10)).pack(anchor="w")
        self.bar = ttk.Progressbar(bottom, maximum=1000)
        self.bar.pack(fill="x", pady=(6, 4))
        line = tk.Frame(bottom, bg=BACK)
        line.pack(fill="x")
        self.status = self.label("", 10, parent=line, anchor="w", justify="left", wraplength=int(430 * scale))
        self.status.pack(side="left", fill="x", expand=True)
        self.after_button = self.button(line, "", None)

        middle = tk.Frame(root, bg=BACK)
        middle.pack(fill="both", expand=True, padx=(20, 8))
        canvas = tk.Canvas(middle, bg=BACK, highlightthickness=0)
        scrollbar = ttk.Scrollbar(middle, command=canvas.yview)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        self.list = tk.Frame(canvas, bg=BACK)
        inside = canvas.create_window(0, 0, window=self.list, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(inside, width=e.width - 8))
        self.list.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        root.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(-e.delta // 120, "units")
                      if self.list.winfo_height() > canvas.winfo_height() else None)

        root.protocol("WM_DELETE_WINDOW", self.close)
        self.run(get_downloads, self.show)
        self.tick()

    def label(self, text, size, color=TEXT, bold=False, parent=None, **options):
        return self.tk.Label(parent or self.root, text=text, bg=options.pop("bg", BACK), fg=color,
                             font=("Segoe UI", size, "bold" if bold else "normal"), **options)

    def button(self, parent, text, action, strong=False):
        return self.tk.Button(parent, text=text, command=action, width=12, relief="flat", cursor="hand2",
                              font=("Segoe UI", 10, "bold" if strong else "normal"),
                              bg=GREEN if strong else "#dfe3e8", fg="white" if strong else TEXT,
                              disabledforeground="#9aa0a6", pady=5)

    # Slow work happens in a thread; its result comes back through self.events.
    def run(self, work, then):
        def job():
            try:
                result = work()
                self.events.put(lambda: then(result))
            except Problem as problem:
                message = str(problem)
                self.events.put(lambda: self.finish(message, RED))
            except Exception as error:  # never leave the window waiting forever
                message = f"Something went wrong: {error}"
                self.events.put(lambda: self.finish(message, RED))
        self.set_busy(True)
        threading.Thread(target=job, daemon=True).start()

    def tick(self):
        while not self.events.empty():
            self.events.get()()
        self.root.after(50, self.tick)

    def set_busy(self, busy):
        self.busy = busy
        for button in self.buttons:
            button.configure(state="disabled" if busy else "normal")
        if busy:
            self.after_button.pack_forget()

    def finish(self, message, color=TEXT, label=None, action=None):
        self.set_busy(False)
        self.bar.configure(mode="determinate", value=0)
        self.status.configure(text=message, fg=color)
        if not self.buttons:  # the list never arrived
            self.subtitle.configure(text="")
            label, action = "Try again", self.reload
        if label:
            self.after_button.configure(text=label, command=action)
            self.after_button.pack(side="right")

    def reload(self):
        self.status.configure(text="")
        self.subtitle.configure(text="Looking for downloads...")
        self.run(get_downloads, self.show)

    def progress(self, done, total):
        def show():
            if total:
                self.bar.configure(value=1000 * done / total)
                self.status.configure(text=f"Downloading... {size_text(done)} of {size_text(total)}", fg=TEXT)
            else:
                self.status.configure(text="Installing..." if not done else f"Downloading... {size_text(done)}", fg=TEXT)
        if self.events.qsize() < 20 or done == total:
            self.events.put(show)

    def show(self, downloads):
        self.downloads = downloads
        for child in self.list.winfo_children():
            child.destroy()
        self.buttons = []
        self.set_busy(False)
        if not downloads:
            self.finish("There is nothing to download yet.", MUTED)
            return
        have = installed_version()
        self.subtitle.configure(text=f"Version {have} is installed on this computer." if have
                                else "Choose what to download.")
        newest = downloads[0].version
        shown = None
        for download in downloads:
            if download.version != shown:
                shown = download.version
                self.label(f"Version {shown}" + (" (newest)" if shown == newest else ""), 11, MUTED, True,
                           self.list).pack(anchor="w", pady=(10, 4))
            self.row(download, have, download.version == newest)
        if have:
            button = self.button(self.list, "Uninstall", self.uninstall)
            button.pack(anchor="w", pady=12)
            self.buttons.append(button)

    def row(self, download, have, newest):
        box = self.tk.Frame(self.list, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        box.pack(fill="x", pady=3)
        if download.installs:
            label = "Install" if not have else "Reinstall" if have == download.version else "Update" if newest else "Install"
        else:
            label = "Download"
        button = self.button(box, label, lambda: self.start(download), strong=download.installs and newest)
        button.pack(side="right", padx=12, pady=10)
        self.buttons.append(button)
        words = self.tk.Frame(box, bg=PANEL)
        words.pack(side="left", padx=12, pady=8)
        self.label(download.name, 11, bold=True, parent=words, bg=PANEL).pack(anchor="w")
        about = download.about + (f"  {size_text(download.size)}" if download.size else "")
        self.label(about, 9, MUTED, parent=words, bg=PANEL).pack(anchor="w")

    def start(self, download):
        if self.busy:
            return
        self.status.configure(text="Starting...", fg=TEXT)
        if download.installs:
            desktop = self.desktop.get()
            self.run(lambda: install(download, progress=self.progress, desktop=desktop), self.installed)
        else:
            path = free_name(downloads_folder() / download.file)
            self.run(lambda: fetch(download, path, self.progress), lambda _: self.downloaded(path))

    def installed(self, _):
        self.show(self.downloads)
        self.finish("Chess is installed. It's in your Start menu.", GREEN, "Play",
                    lambda: subprocess.Popen([str(APP_FOLDER / "Chess.exe")], cwd=APP_FOLDER))

    def downloaded(self, path):
        self.finish(f"Saved {path.name} to {path.parent.name}.", GREEN, "Show it",
                    lambda: subprocess.Popen(f'explorer /select,"{path}"'))

    def uninstall(self):
        if not self.busy and ask_to_uninstall(self.root):
            self.run(uninstall, lambda _: (self.show(self.downloads), self.finish("Chess was removed.", GREEN)))

    def close(self):
        from tkinter import messagebox
        if not self.busy or messagebox.askyesno("Chess Installer", "It isn't finished yet. Close anyway?"):
            self.root.destroy()


def ask_to_uninstall(parent=None):
    from tkinter import messagebox
    return messagebox.askyesno("Chess", "Remove Chess from this computer?\n\nYour saved games and settings are kept.",
                               parent=parent)


def main():
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp text on high-resolution screens
    except (AttributeError, OSError):
        pass
    if "--uninstall" in sys.argv:
        import tkinter
        from tkinter import messagebox
        tkinter.Tk().withdraw()
        if ask_to_uninstall():
            try:
                uninstall()
                messagebox.showinfo("Chess", "Chess was removed.")
            except Problem as problem:
                messagebox.showerror("Chess", str(problem))
        return
    Window().root.mainloop()


if __name__ == "__main__":
    main()
