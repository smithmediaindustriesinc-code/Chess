# Chess

Chess with Stockfish 19, for Windows and Android.

## Download

**Windows:** get `Chess-Installer.exe` from the [newest release](https://github.com/smithmediaindustriesinc-code/Chess/releases/latest)
and open it. It lists every download in this repo and installs the PC app. Windows may say it doesn't recognize the
program, because it isn't signed: choose **More info**, then **Run anyway**.

**Android 10 or newer:** get `Chess-Android.apk` from the same page on your phone and tap it.

## What it does

- Play Stockfish at 14 strengths, or someone on the same computer or phone
- Play over your local network. A phone and a PC can play each other
- **Import a game** by pasting its PGN or opening a file. Stockfish labels every move, from brilliant to blunder, and
  shows the moves it would have played
- **Saved games:** every game you play or import is saved as you go, and can be opened for review
- Teaching mode: set up any position, hand either side to Stockfish, and see each move reviewed live
- Chess960, hints, an evaluation bar, arrows, and light and dark mode

Saved games are ordinary `.pgn` files. On Windows they are in `%APPDATA%\Chess\saved games`, or in
`Chess App\saved games` when you run the game from `main.py`. Uninstalling keeps them.

## Run it from the code

The PC app needs Python 3.11 or newer. The first run sets up what it needs.

    python "Chess App\main.py"

Its tests, from the `Chess App` folder:

    .venv\Scripts\python.exe -m unittest

For the phone app, see [its own README](Chess%20Android/README.md).

## Make a new release

1. Change the number in `VERSION`, and `versionCode` and `versionName` in `Chess Android/app/build.gradle.kts`.
2. Build the phone app: `.\gradlew assembleRelease` in `Chess Android`.
3. Build the rest, in `Installer`:

       python -m venv .venv
       .venv\Scripts\python.exe -m pip install -r requirements.txt
       .venv\Scripts\python.exe build.py

4. Make a GitHub release tagged `v` and the number, with the three files from `Downloads`. The installer shows it
   straight away; it doesn't need to be downloaded again.

## Files

| File | What it is |
| --- | --- |
| `README.md` | This file |
| `LICENSE` | The license, GPL 3 |
| `VERSION` | The version number |
| `.vscode/` | Lets VS Code's Run button start the game |
| `Chess Android/` | The phone app, with [its own list of files](Chess%20Android/README.md) |

**`Chess App/`**

| File | What it does |
| --- | --- |
| `main.py` | Starts the game |
| `requirements.txt` | The Python libraries it needs |
| `ASSETS/` | Board and piece pictures |
| `stockfish/` | Stockfish 19 for Windows, with its source code |
| `chessgame/app.py` | The window, and switching between screens |
| `chessgame/menu.py` | The start screen |
| `chessgame/game_screen.py` | The screen during a game |
| `chessgame/teaching_screen.py` | Teaching mode, and reviewing imported games |
| `chessgame/import_screen.py` | Importing a game, and the list of saved games |
| `chessgame/import_game.py` | Reads games from PGN text |
| `chessgame/saved_games.py` | Saves every game |
| `chessgame/lan_screens.py` | Hosting and joining network games |
| `chessgame/board_view.py` | The board, pieces and arrows |
| `chessgame/widgets.py` | Buttons, text and badges |
| `chessgame/theme.py` | Light and dark colors |
| `chessgame/session.py` | One game between two players |
| `chessgame/players.py` | The kinds of player: you, Stockfish, someone on the network |
| `chessgame/engine.py` | Talks to Stockfish, and the difficulty levels |
| `chessgame/review.py` | Top moves, and the labels from brilliant to blunder |
| `chessgame/lan.py` | The network connection |
| `chessgame/settings.py` | The menu choices, remembered between runs |
| `tests/` | `test_game.py`, `test_import.py`, `test_lan.py`, `test_screens.py`, `test_teaching.py` |

**`Installer/`**

| File | What it does |
| --- | --- |
| `installer.py` | The installer |
| `build.py` | Makes the files people download |
| `requirements.txt` | What building needs |
| `test_installer.py` | Tests the installer |

## License

Chess uses [Stockfish](https://stockfishchess.org) and [python-chess](https://github.com/niklasf/python-chess), which are
shared under the GNU General Public License 3. A program that includes them has to be shared the same way, so this
whole project is: see `LICENSE`.
