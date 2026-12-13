package com.chessgame.app

import com.chessgame.app.rules.GameLine
import com.chessgame.app.rules.Kind
import com.chessgame.app.rules.Move
import com.chessgame.app.rules.Position
import com.chessgame.app.rules.fileOf
import com.chessgame.app.rules.parseSquare
import com.chessgame.app.rules.rankOf
import java.io.InputStream

/** Reads finished games from text in PGN, the format chess sites and programs use to share games. */

private const val MAX_FILE = 5_000_000   // bytes
private const val MAX_GAMES = 100
private const val MAX_IMPORT_NAME = 24
internal val ENDINGS = mapOf("1-0" to "White won", "0-1" to "Black won", "1/2-1/2" to "Draw", "*" to null)

/** The text can't be used. The message is shown to the user. */
class ImportProblem(message: String) : Exception(message)

class ImportedGame(
    val line: GameLine,
    val white: String,
    val black: String,
    val ending: String?,   // e.g. "White won", or null if the text doesn't say
    val event: String,     // e.g. "Club final", or "" if unknown
    val date: String,      // e.g. "2024.05.01", or ""
    val text: String,      // this game alone, to read it again later
) {
    val title = "$white vs $black"
    val summary = ((line.moves.size + 1) / 2).let { moves ->
        listOf(ending.orEmpty(), "$moves move${if (moves == 1) "" else "s"}", event, date)
            .filter { it.isNotEmpty() }.joinToString(", ")
    }
}

fun readText(input: InputStream): String {
    val data = input.readBytesUpTo(MAX_FILE + 1)
    if (data.size > MAX_FILE) throw ImportProblem("That file is too big (more than 5 MB).")
    val text = String(data, Charsets.UTF_8)
    return (if ('�' in text) String(data, Charsets.ISO_8859_1) else text).removePrefix("﻿")
}

private fun InputStream.readBytesUpTo(limit: Int): ByteArray {
    val found = java.io.ByteArrayOutputStream()
    val part = ByteArray(65536)
    while (found.size() < limit) {
        val count = read(part, 0, minOf(part.size, limit - found.size()))
        if (count < 0) break
        found.write(part, 0, count)
    }
    return found.toByteArray()
}

/** Every game in the text that has moves. Throws ImportProblem if there are none. */
fun readGames(text: String): List<ImportedGame> {
    if (text.isBlank()) throw ImportProblem("There is nothing to import.")
    val games = ArrayList<ImportedGame>()
    var problem: ImportProblem? = null
    val reader = Reader(text)
    while (games.size < MAX_GAMES) {
        val game = reader.next() ?: break
        try {
            game.convert()?.let(games::add)
        } catch (found: ImportProblem) {
            problem = problem ?: found
        }
    }
    if (games.isEmpty()) throw problem ?: ImportProblem("No chess game was found in that text.")
    return games
}

/** Only the headers of the first game, which is quicker than reading its moves. */
fun readHeaders(text: String): Map<String, String> = Reader(text).next()?.headers.orEmpty()

/** One game's headers and the words of its main line, before they are checked. */
private class RawGame(val headers: Map<String, String>, val words: List<String>, val ending: String?, val text: String) {
    fun convert(): ImportedGame? {
        if (words.isEmpty()) return null
        val variant = headers["Variant"].orEmpty().lowercase().filter { it.isLetterOrDigit() }
        val chess960 = variant in listOf("chess960", "960", "fischerandom", "fischerrandom", "freestyle")
        if (!chess960 && variant !in listOf("", "standard", "chess", "normal", "fromposition"))
            throw ImportProblem("Only normal chess and Chess960 games can be imported.")
        val start = try {
            headers["FEN"]?.let { Position.fromFen(it, chess960) } ?: Position.START
        } catch (_: RuntimeException) {
            throw ImportProblem("That game's starting position can't be read.")
        }
        if (start.problem() != null) throw ImportProblem("That game starts from a position that can't be played.")
        var line = GameLine(start)
        for ((index, word) in words.withIndex()) {
            val move = findMove(line.position, word)
            if (move == null) {
                // Text that isn't a game at all, rather than a game with a mistake in it.
                if (index == 0 && headers.isEmpty()) return null
                throw ImportProblem("A move could not be read: \"${word.take(12)}\" (move ${index / 2 + 1}).")
            }
            line = line.play(move)
        }
        fun header(name: String, length: Int): String {
            val shown = headers[name].orEmpty().take(200).filter { !it.isISOControl() }.trim()
            return if (shown.all { it in "?.- " }) "" else shown.take(length).trim()
        }
        return ImportedGame(
            line, header("White", MAX_IMPORT_NAME).ifEmpty { "White" }, header("Black", MAX_IMPORT_NAME).ifEmpty { "Black" },
            ENDINGS[headers["Result"] ?: ending], header("Event", 40), header("Date", 40), text,
        )
    }
}

private class Reader(private val text: String) {
    private var at = 0

    /** The next game, or null at the end of the text. */
    fun next(): RawGame? {
        val headers = HashMap<String, String>()
        val words = ArrayList<String>()
        var depth = 0  // inside this many "(variations)"
        while (at < text.length && (text[at].isWhitespace() || text[at] == '﻿' || text[at] == '\u0000')) at++
        if (at >= text.length) return null
        val start = at
        fun done(ending: String?) = RawGame(headers, words, ending, text.substring(start, at))
        while (at < text.length) {
            val c = text[at]
            when {
                c == '{' -> at = after('}')
                c == ';' || c == '%' && (at == 0 || text[at - 1] == '\n') -> at = after('\n')
                c == '(' -> { depth++; at++ }
                c == ')' -> { depth = maxOf(0, depth - 1); at++ }
                c == '[' -> {
                    val header = HEADER.matchAt(text, at)
                    if (header != null && words.isNotEmpty()) return done(null)  // the next game begins
                    if (header != null) {
                        headers[header.groupValues[1]] = header.groupValues[2].replace("\\\"", "\"").replace("\\\\", "\\")
                        at = header.range.last + 1
                    } else at++
                }
                c.isWhitespace() || c == ']' || c == '}' -> at++
                else -> {
                    val from = at
                    while (at < text.length && !text[at].isWhitespace() && text[at] !in "{}()[];") at++
                    val word = text.substring(from, at)
                    if (depth > 0) continue
                    if (word in ENDINGS) return done(word)
                    val move = word.replace(MOVE_NUMBER, "").trimEnd('!', '?')
                    if (move.isNotEmpty() && move[0] != '$' && move !in IGNORED) words += move
                }
            }
        }
        return done(null)
    }

    private fun after(end: Char) = text.indexOf(end, at + 1).let { if (it < 0) text.length else it + 1 }

    private companion object {
        val HEADER = Regex("""\[\s*(\w{1,40})\s+"((?:[^"\\\n]|\\.){0,500})"\s*]""")
        val MOVE_NUMBER = Regex("""^\d+\.*|^\.+""")
        val IGNORED = setOf("e.p.", "ep", "+", "++", "#", "=", "+-", "-+", "N")
    }
}

private val MOVE = Regex("""([KQRBN])?([a-h])?([1-8])?[x:-]?([a-h][1-8])(?:=?([QRBNqrbn]))?""")
private val CASTLE = Regex("""[O0o]-[O0o](-[O0o])?""")

/** The legal move written as `word`, e.g. "Nf3", "exd5", "e8=Q" or "O-O", or null if there isn't exactly one. */
internal fun findMove(position: Position, word: String): Move? {
    val plain = word.trimEnd('+', '#', '!', '?')
    CASTLE.matchEntire(plain)?.let { match ->
        val long = match.groupValues[1].isNotEmpty()
        return position.legalMoves.singleOrNull { move ->
            position.castlingRook(move)?.let { rook -> (fileOf(rook) < fileOf(move.from)) == long } == true
        }
    }
    val (piece, file, rank, to, promotion) = (MOVE.matchEntire(plain) ?: return null).destructured
    val kind = if (piece.isEmpty()) Kind.PAWN else kindOf(piece)
    val target = parseSquare(to)
    fun search(kinds: Set<Kind>) = position.legalMoves.filter { move ->
        move.to == target && position[move.from]!!.kind in kinds && position.castlingRook(move) == null &&
            (file.isEmpty() || fileOf(move.from) == file[0] - 'a') && (rank.isEmpty() || rankOf(move.from) == rank[0] - '1') &&
            move.promotion == if (promotion.isEmpty()) null else kindOf(promotion.uppercase())
    }.singleOrNull()
    search(setOf(kind))?.let { return it }
    // Some programs write only the two squares, e.g. "g1f3".
    return if (piece.isEmpty() && file.isNotEmpty() && rank.isNotEmpty()) search(Kind.entries.toSet()) else null
}

private fun kindOf(letter: String) = when (letter) {
    "K" -> Kind.KING
    "Q" -> Kind.QUEEN
    "R" -> Kind.ROOK
    "B" -> Kind.BISHOP
    "N" -> Kind.KNIGHT
    else -> Kind.PAWN
}
