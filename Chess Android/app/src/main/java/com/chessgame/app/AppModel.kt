package com.chessgame.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.chessgame.app.game.HumanPlayer
import com.chessgame.app.game.Player
import com.chessgame.app.game.RemotePlayer
import com.chessgame.app.game.Session
import com.chessgame.app.lan.Finder
import com.chessgame.app.lan.FoundGame
import com.chessgame.app.lan.GAME_PORT
import com.chessgame.app.lan.Host
import com.chessgame.app.lan.Joiner
import com.chessgame.app.lan.Match
import com.chessgame.app.lan.SEARCH_PORT
import com.chessgame.app.lan.localAddresses
import com.chessgame.app.rules.GameLine
import com.chessgame.app.rules.Move
import com.chessgame.app.rules.Position
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.io.IOException

sealed interface Screen {
    /** Call often while the screen is showing. Returns a match once two players have met. */
    fun update(): Match? = null
    fun close() {}
}

object MenuScreen : Screen

class GameScreen(val controller: GameController) : Screen {
    override fun update(): Match? {
        controller.update()
        return null
    }

    override fun close() = controller.close()
}

class HostScreen(private val host: Host) : Screen {
    val addresses = localAddresses().take(3)
    var error by mutableStateOf<String?>(null)
        private set

    override fun update(): Match? {
        error = host.error
        return host.takeMatch()
    }

    override fun close() = host.close()
}

class ImportScreen(private val begin: (ImportedGame) -> Unit) : Screen {
    var games by mutableStateOf(emptyList<ImportedGame>())  // to pick from, when the text holds more than one
        private set
    var error by mutableStateOf<String?>(null)
        private set

    fun load(text: String) {
        games = emptyList()
        error = null
        try {
            val found = readGames(text)
            if (found.size == 1) begin(found[0]) else games = found
        } catch (problem: ImportProblem) {
            error = problem.message
        }
    }

    fun pick(game: ImportedGame) = begin(game)

    fun fail(message: String) {
        error = message
    }
}

class SavedScreen(private val saved: SavedGames?, private val begin: (ImportedGame) -> Unit) : Screen {
    var files by mutableStateOf(saved?.files().orEmpty())
        private set
    var error by mutableStateOf<String?>(null)
        private set

    fun describe(file: File) = saved?.describe(file) ?: SavedGame(file, file.name, "")

    fun open(file: File) {
        try {
            saved?.open(file)?.let(begin)
        } catch (problem: ImportProblem) {
            error = problem.message
        }
    }

    fun delete(file: File) {
        error = if (saved?.delete(file) == true) null else "That game can't be deleted."
        files = saved?.files().orEmpty()
    }
}

class JoinScreen(private val name: String, private val gamePort: Int, searchPort: Int) : Screen {
    private val finder = Finder(searchPort)
    private var joiner: Joiner? = null
    val games = mutableStateListOf<FoundGame>()
    var message by mutableStateOf<String?>(null)
        private set
    var connecting by mutableStateOf(false)
        private set

    fun join(address: String, port: Int = gamePort) {
        if (address.isBlank() || connecting) return
        joiner?.close()
        joiner = Joiner(name, address.trim(), port)
        connecting = true
        message = "Connecting to ${address.trim()}..."
    }

    override fun update(): Match? {
        val found = finder.games().take(5)
        if (found != games.toList()) {
            games.clear()
            games.addAll(found)
        }
        joiner?.error?.let {
            message = it
            connecting = false
            joiner = null
        }
        return joiner?.takeMatch()
    }

    override fun close() {
        finder.close()
        joiner?.close()
    }
}

/** The whole app apart from drawing: the settings, and switching between screens. */
class AppModel(
    private val enginePath: String,
    read: (String) -> String? = { null },
    private val write: (String, String) -> Unit = { _, _ -> },
    private val gamePort: Int = GAME_PORT,
    private val searchPort: Int = SEARCH_PORT,
    private val saved: SavedGames? = null,
) {
    var settings by mutableStateOf(Settings.load(read))
        private set
    var screen by mutableStateOf<Screen>(MenuScreen)
        private set

    fun change(settings: Settings) {
        this.settings = settings
        settings.save(write)
    }

    fun startGame() {
        change(settings.copy(playerName = cleanName(settings.playerName)))
        val chosen = settings
        val white = when (chosen.color) {
            "White" -> true
            "Black" -> false
            else -> Math.random() < 0.5
        }
        val start = if (chosen.chess960) Position.chess960Start((0 until 960).random()) else Position.START
        show(
            when (chosen.opponent) {
                Opponent.HOST -> HostScreen(Host(chosen.playerName, white, start, gamePort, searchPort))
                Opponent.JOIN -> JoinScreen(chosen.playerName, gamePort, searchPort)
                Opponent.SAME_PHONE -> localGame(chosen, true, true, GameLine(start))
                Opponent.TEACHING -> localGame(chosen, white, !white, GameLine(Position.START))
                Opponent.STOCKFISH -> localGame(chosen, white, !white, GameLine(start))
            }
        )
    }

    private fun localGame(chosen: Settings, whiteHuman: Boolean, blackHuman: Boolean, line: GameLine, file: File? = null): GameScreen {
        val engines = Engines(enginePath, chosen)
        val together = chosen.opponent == Opponent.SAME_PHONE
        fun player(human: Boolean, number: Int): Player =
            if (!human) engines.stockfishPlayer() else if (together) HumanPlayer("Player $number") else HumanPlayer()
        val session = Session(player(whiteHuman, 1), player(blackHuman, 2), line)
        val event = when (chosen.opponent) {
            Opponent.TEACHING -> "Teaching"
            Opponent.SAME_PHONE -> "Two players here"
            else -> "Game against Stockfish"
        }
        return GameScreen(
            GameController(session, engines, chosen.showEval, chosen.opponent == Opponent.TEACHING, recorder = recorder(event, file = file))
        )
    }

    private fun recorder(event: String, original: ImportedGame? = null, file: File? = null) =
        saved?.let { Recorder(it, event, original, file) }

    fun startImport() = show(ImportScreen { game ->
        try {
            saved?.addImport(game)
            show(importedGame(game))
        } catch (_: IOException) {
            (screen as? ImportScreen)?.fail("This game can't be saved. Is the phone's storage full?")
        }
    })

    fun showSaved() = show(SavedScreen(saved) { show(importedGame(it)) })

    /** Opens an imported game in Teaching mode, where Stockfish reviews every move. */
    private fun importedGame(game: ImportedGame): GameScreen {
        val engines = Engines(enginePath, settings)
        val session = Session(HumanPlayer(game.white), HumanPlayer(game.black), game.line)
        return GameScreen(GameController(session, engines, showEval = false, teaching = true, imported = game, recorder("Teaching", game)))
    }

    private fun lanGame(match: Match): GameScreen {
        val you = HumanPlayer()
        val them = RemotePlayer(match.connection, match.opponent, !match.localWhite)
        val line = GameLine(match.start)
        val session = if (match.localWhite) Session(you, them, line) else Session(them, you, line)
        // No engine help against a person elsewhere.
        return GameScreen(GameController(session, Engines(enginePath, settings), showEval = false, recorder = recorder("LAN game")))
    }

    fun update() {
        screen.update()?.let { show(lanGame(it)) }
    }

    fun showMenu() = show(MenuScreen)

    private fun show(next: Screen) {
        screen.close()
        screen = next
    }

    // --- Android may close the app while it is in the background; local games survive that ---

    fun saveGame(): String? {
        val game = (screen as? GameScreen)?.controller ?: return null
        val session = game.session
        game.importedText?.takeIf { it.length < 100_000 }?.let { return JSONObject().put("imported", it).toString() }
        if (game.view.remote || !session.active) return null
        val line = session.line
        return JSONObject().put("opponent", settings.opponent.name)
            .put("white", session.player(true).isHuman).put("black", session.player(false).isHuman)
            .put("fen", line.start.fen).put("chess960", line.start.chess960)
            .put("file", game.recorder?.file?.name.orEmpty())
            .put("moves", JSONArray(line.moves.map { it.uci })).toString()
    }

    fun restoreGame(text: String) {
        try {
            val game = JSONObject(text)
            if (game.has("imported")) {
                show(importedGame(readGames(game.getString("imported")).single()))
                return
            }
            val chosen = settings.copy(opponent = Opponent.valueOf(game.getString("opponent")))
            var line = GameLine(Position.fromFen(game.getString("fen"), game.getBoolean("chess960")))
            val moves = game.getJSONArray("moves")
            for (i in 0 until moves.length()) {
                val move = Move.parse(moves.getString(i))
                require(move in line.position.legalMoves)
                line = line.play(move)
            }
            show(localGame(chosen, game.getBoolean("white"), game.getBoolean("black"), line, saved?.existing(game.optString("file"))))
        } catch (_: JSONException) { // not a saved game: stay on the menu
        } catch (_: ImportProblem) {
        } catch (_: IllegalArgumentException) {
        }
    }
}
