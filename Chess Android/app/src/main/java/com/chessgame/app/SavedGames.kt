package com.chessgame.app

import com.chessgame.app.game.Session
import com.chessgame.app.rules.GameLine
import com.chessgame.app.rules.Position
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Saves every game played or imported, each in its own PGN file, which other chess programs can open. */

private fun now(pattern: String) = SimpleDateFormat(pattern, Locale.US).format(Date())

fun pgnText(
    line: GameLine, sans: List<String>, white: String, black: String, event: String, date: String,
    result: String = "*", ending: String = "",
): String {
    val start = line.start
    val headers = linkedMapOf(
        "Event" to event.ifEmpty { "?" }, "Site" to "?", "Date" to date.ifEmpty { "????.??.??" }, "Round" to "?",
        "White" to white, "Black" to black, "Result" to result, "PlyCount" to "${sans.size}",
    )
    if (ending.isNotEmpty()) headers["Termination"] = ending
    if (start.chess960) headers["Variant"] = "Chess960"
    if (start.chess960 || start.fen != Position.START_FEN) {
        headers["SetUp"] = "1"
        headers["FEN"] = start.fen
    }
    val text = StringBuilder()
    for ((name, value) in headers) {
        val quoted = value.replace("\n", " ").replace("\\", "\\\\").replace("\"", "\\\"")
        text.append("[$name \"$quoted\"]\n")
    }
    text.append('\n')
    val shift = if (start.whiteToMove) 0 else 1
    var width = 0
    val words = sans.flatMapIndexed { index, san ->
        val slot = index + shift
        val number = start.fullMoves + slot / 2
        if (slot % 2 == 0) listOf("$number.", san) else if (index == 0) listOf("$number...", san) else listOf(san)
    } + result
    for (word in words) { // PGN lines are at most 80 letters long
        if (width > 0) {
            val fits = width + 1 + word.length <= 79
            text.append(if (fits) ' ' else '\n')
            width = if (fits) width + 1 else 0
        }
        text.append(word)
        width += word.length
    }
    return text.append('\n').toString()
}

class SavedGame(val file: File, val title: String, val summary: String)

class SavedGames(private val folder: File) {
    /** Every saved game, newest first (the file names start with the date and time). */
    fun files(): List<File> =
        folder.listFiles { file -> file.name.endsWith(".pgn") }.orEmpty().sortedByDescending { it.name }

    fun describe(file: File): SavedGame {
        val headers = try {
            file.inputStream().use { input -> readHeaders(readText(input)) }
        } catch (_: IOException) {
            emptyMap()
        } catch (_: ImportProblem) {
            emptyMap()
        }
        if (headers.isEmpty()) return SavedGame(file, file.nameWithoutExtension, "This file can't be read.")
        val moves = ((headers["PlyCount"]?.toIntOrNull() ?: 0) + 1) / 2
        val parts = listOf(
            ENDINGS[headers["Result"]] ?: "Not finished", if (moves == 0) "" else "$moves move${if (moves == 1) "" else "s"}",
            headers["Event"].orEmpty().trim('?'), "saved ${file.name.take(16).replace('.', ':')}",
        )
        return SavedGame(
            file, "${headers["White"] ?: "White"} vs ${headers["Black"] ?: "Black"}",
            parts.filter { it.isNotEmpty() }.joinToString(", "),
        )
    }

    /** The game, ready to review. Throws ImportProblem if the file is damaged. */
    fun open(file: File): ImportedGame = try {
        readGames(file.inputStream().use(::readText))[0]
    } catch (_: IOException) {
        throw ImportProblem("That game can't be opened.")
    }

    fun delete(file: File) = file.delete()

    /** Saves an imported game, unless the same one was imported before. */
    fun addImport(game: ImportedGame) {
        val result = ENDINGS.entries.first { it.value == game.ending }.key
        val sans = game.line.moves.mapIndexed { i, move -> game.line.positions[i].san(move) }
        val text = pgnText(game.line, sans, game.white, game.black, game.event, game.date, result)
        val hash = MessageDigest.getInstance("SHA-256").digest(text.toByteArray())
        val mark = "[" + hash.take(4).joinToString("") { "%02x".format(it) } + "].pgn"
        if (files().none { it.name.endsWith(mark) }) write(newFile(game.white, game.black, " $mark"), text)
    }

    fun newFile(white: String, black: String, ending: String = ".pgn"): File {
        val names = "$white vs $black".filter { it.isLetterOrDigit() || it in " -_()" }.trim()
        val start = "${now("yyyy-MM-dd HH.mm.ss")} $names"
        var file = File(folder, start + ending)
        var number = 2
        while (file.exists()) file = File(folder, "$start ${number++}$ending")
        return file
    }

    fun existing(name: String): File? = files().firstOrNull { it.name == name }

    /** Replaces the file in one step, so a crash can't leave half a game. */
    fun write(file: File, text: String) {
        folder.mkdirs()
        val unfinished = File(folder, "unfinished.part")
        unfinished.writeText(text)
        if (!unfinished.renameTo(file)) {
            // Windows (where the tests run) won't rename onto an existing file.
            if (!(file.delete() && unfinished.renameTo(file))) throw IOException("can't write ${file.name}")
        }
    }
}

/** Keeps the file of the game on screen up to date. Call update() often. */
class Recorder(
    private val saved: SavedGames,
    private val event: String,
    private val original: ImportedGame? = null,  // an imported or saved game that needs no second copy
    file: File? = null,                          // the file to carry on with, after Android closed the app
) {
    var file = file
        private set
    var problem: String? = null                  // shown to the user
        private set
    private val date = now("yyyy.MM.dd")
    private var gameNumber = 1
    private var seen: List<Any?>? = null

    fun update(session: Session) {
        val state = listOf(session.gameNumber, session.line, session.result, session.error)
        if (state == seen) return
        seen = state
        val line = session.line
        if (session.gameNumber != gameNumber) { // a new game was started on the same screen
            gameNumber = session.gameNumber
            file = null
        }
        if (line.moves.isEmpty()) return
        if (file == null && original != null && line.moves == original.line.moves && line.start.fen == original.line.start.fen) return
        val white = session.player(true).name
        val black = session.player(false).name
        val over = session.result
        val result = if (over == null) "*" else when (over.whiteWon) { true -> "1-0"; false -> "0-1"; null -> "1/2-1/2" }
        try {
            val target = file ?: saved.newFile(white, black).also { file = it }
            saved.write(target, pgnText(line, session.sans, white, black, event, date, result, over?.reason ?: session.error.orEmpty()))
            problem = null
        } catch (_: IOException) {
            problem = "This game can't be saved. Is the phone's storage full?"
        }
    }
}
