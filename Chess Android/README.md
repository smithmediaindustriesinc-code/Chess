# Chess for Android

The phone version of the Chess App next door. It plays Stockfish, Teaching mode, two people on one
phone, and people on the same Wi-Fi, who can use this app or the PC app. It can also import games for Stockfish to review, and saves every game you play or import.

## Put it on your phone

Needs Android 10 or newer.

1. Get `Chess-Android.apk` from the repo's [Releases](https://github.com/smithmediaindustriesinc-code/Chess/releases)
   page, on the phone itself or through the Chess installer on a PC.
2. Tap it on the phone. Android asks you to allow installing apps from there: allow it, then install.

A newer one installs over the old one and keeps your settings, as long as it was built on this computer.

## Differences from the PC app

| PC | Phone |
| --- | --- |
| Arrow keys look back and forward | The `<` and `>` buttons, or tap a move |
| Right-drag draws an arrow, right-click turns a square red | Press **Draw**, then drag or tap. Press it again to go back to moving |
| Right-click removes a piece while setting up | **Eraser**, or drag the piece off the board |

A Wi-Fi game ends if you leave the app for more than a few seconds. Other games wait for you.

## Build it again

Run these in this folder. The first makes `app\build\outputs\apk\release\app-release.apk`, and the second runs the tests.

    .\gradlew assembleRelease
    .\gradlew testDebugUnitTest

Java 17 must be the one in `JAVA_HOME`. Put the Android tools' folder in `local.properties`
(`sdk.dir=...`). The tests use Stockfish and Python from the `Chess App` folder.

## Files

| File | What it is |
| --- | --- |
| `README.md` | This file |
| `Stockfish license.txt` | Stockfish's license (GPL) |

**The app**, in `app/src/main/java/com/chessgame/app/`

| File | What it does |
| --- | --- |
| `MainActivity.kt` | Where Android starts the app |
| `AppModel.kt` | Switches between screens, and starts, saves and restores games |
| `GameController.kt` | Runs one game and decides what the screen shows |
| `ImportGame.kt` | Reads games from PGN text |
| `SavedGames.kt` | Saves every game, and lists them |
| `Settings.kt` | The menu choices, remembered between runs |
| `rules/Position.kt` | The rules of chess, including Chess960 |
| `rules/GameLine.kt` | A game's positions and moves, and how it ended |
| `game/Session.kt` | One game between two players |
| `game/Players.kt` | The kinds of player: you, Stockfish, someone on the network |
| `engine/Engine.kt` | Talks to Stockfish, and the difficulty levels |
| `engine/Review.kt` | Hints, top moves and the labels from brilliant to blunder |
| `lan/Lan.kt` | Wi-Fi games |
| `ui/Theme.kt` | Light and dark colors, and the buttons |
| `ui/Board.kt` | The board, touch, arrows and badges |
| `ui/GameLayout.kt` | The game, Teaching and set-up screens |
| `ui/Menus.kt` | The menu, import, saved games, host and join screens |

**Other app files**, in `app/src/main/`

| File | What it is |
| --- | --- |
| `AndroidManifest.xml` | The app's name and permissions (network and Wi-Fi only) |
| `jniLibs/arm64-v8a/libstockfish.so` | Stockfish 19 for phones. It is a program; Android requires this kind of name |
| `res/drawable-nodpi/` | The board and piece pictures |
| `res/mipmap-anydpi/icon.xml` | The app icon |
| `res/values/style.xml` | The plain window the app draws in |

**Tests**, in `app/src/test/`

| File | What it checks |
| --- | --- |
| `java/com/chessgame/app/RulesTest.kt` | The rules, against facts from python-chess |
| `java/com/chessgame/app/GameTest.kt` | Games, Stockfish, review labels and settings |
| `java/com/chessgame/app/ImportTest.kt` | Importing and reviewing games |
| `java/com/chessgame/app/SavedTest.kt` | Saving every game |
| `java/com/chessgame/app/LanTest.kt` | Wi-Fi games, including against the real PC app |
| `java/com/chessgame/app/ScreenTest.kt` | Touch and layout. Saves pictures in `app/build/screens` |
| `java/com/chessgame/app/StartTest.kt` | Starting, turning the phone, and being closed by Android |
| `java/com/chessgame/app/Tools.kt` | Helpers for the tests |
| `resources/rules.txt` | The python-chess facts |
| `../../test tools/make_rules_data.py` | Makes `rules.txt` |
| `../../test tools/pc_player.py` | The PC side of `LanTest.kt` |

**Build files** (Android's own names): `gradlew`, `gradlew.bat`, `gradle/`, `settings.gradle.kts`, `build.gradle.kts`,
`app/build.gradle.kts`, `gradle.properties`, `local.properties` (where the Android tools are), `.gitignore`.
The `build` and `.gradle` folders are made by building and can be deleted.
