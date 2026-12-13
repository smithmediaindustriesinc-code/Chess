package com.chessgame.app.engine

import com.chessgame.app.rules.GameLine
import com.chessgame.app.rules.Move
import java.io.IOException
import kotlin.concurrent.thread
import kotlin.math.abs

private const val MIN_ELO = 1320
private const val MAX_ELO = 3190

/** `elo` null means full strength. `randomChance` is how often it plays a random move instead. */
data class Level(val name: String, val elo: Int?, val randomChance: Double = 0.0) {
    companion object {
        val ALL = listOf(
            Level("Beginner", MIN_ELO, 0.45), Level("Novice", MIN_ELO, 0.25), Level("Casual", MIN_ELO, 0.10),
        ) + listOf(MIN_ELO, 1500, 1700, 1900, 2100, 2300, 2500, 2700, 2900, MAX_ELO).map { Level("Elo $it", it) } +
            Level("Maximum", null)
    }
}

/** A score from White's side: hundredths of a pawn, or moves until mate (negative if Black mates). */
data class Score(val centipawns: Int, val mateIn: Int? = null) {
    fun forSide(white: Boolean) = if (white) centipawns else -centipawns

    val long get() = if (mateIn == null) short else "${if (mateIn > 0) "White" else "Black"} mates in ${abs(mateIn)}"

    val short: String
        get() {
            if (mateIn != null) return "${if (mateIn > 0) "" else "-"}M${abs(mateIn)}"
            val tenths = Math.round(centipawns / 10.0)
            val sign = if (tenths > 0) "+" else if (tenths < 0) "-" else ""
            return "$sign${abs(tenths) / 10}.${abs(tenths) % 10}"
        }

    companion object {
        const val MATE = 100_000
        fun mate(moves: Int) = Score(if (moves > 0) MATE - moves else -MATE - moves, moves)
    }
}

/** One of Stockfish's lines. Chances are out of 1000, from White's side. */
data class Line(val move: Move, val score: Score, val wins: Int, val draws: Int, val losses: Int) {
    fun points(white: Boolean): Double {
        val whitePoints = (wins + draws / 2.0) / (wins + draws + losses)
        return if (white) whitePoints else 1 - whitePoints
    }
}

/** The running Stockfish program. Only one thread may read from it. */
class StockfishProcess(path: String) {
    private val process = ProcessBuilder(path).redirectErrorStream(true).start()
    private val output = process.inputStream.bufferedReader()
    private val input = process.outputStream.bufferedWriter()

    @Synchronized
    fun send(command: String) {
        input.write(command + "\n")
        input.flush()
    }

    fun setUp(options: Map<String, Any>) {
        send("uci")
        readUntil("uciok")
        options.forEach { (name, value) -> send("setoption name $name value $value") }
        send("isready")
        readUntil("readyok")
    }

    private fun readUntil(word: String) {
        while (readLine().trim() != word) { /* skip */ }
    }

    private fun readLine() = output.readLine() ?: throw IOException("Stockfish closed unexpectedly")

    fun startSearch(line: GameLine, milliseconds: Int) {
        send("setoption name UCI_Chess960 value ${line.start.chess960}")
        val moves = if (line.moves.isEmpty()) "" else line.moves.joinToString(" ", " moves ") { it.uci }
        send("position fen ${line.start.fen}$moves")
        send("go movetime $milliseconds")
    }

    /** Waits for the search to end. Returns its best move and its lines, best first. */
    fun finishSearch(line: GameLine): Pair<Move?, List<Line>> {
        val lines = sortedMapOf<Int, Line>()
        while (true) {
            val words = readLine().trim().split(" ")
            if (words[0] == "bestmove") {
                val move = words.getOrNull(1)?.takeIf { it != "(none)" }?.let(Move::parse)
                return move to lines.values.toList()
            }
            if (words[0] == "info") readInfo(words, line.position.whiteToMove)?.let { lines[it.first] = it.second }
        }
    }

    private fun readInfo(words: List<String>, white: Boolean): Pair<Int, Line>? {
        // Provisional scores ("lowerbound") are kept: skipping them would mix old lines with new ones.
        fun after(word: String, skip: Int = 1) =
            words.indexOf(word).takeIf { it >= 0 }?.let { words.getOrNull(it + skip) }
        val move = after("pv") ?: return null
        val amount = after("score", 2)?.toIntOrNull() ?: return null
        val side = if (white) 1 else -1
        val score = if (after("score") == "mate") Score.mate(amount * side) else Score(amount * side)
        val chances = (1..3).mapNotNull { after("wdl", it)?.toIntOrNull() }
        if (chances.size != 3) return null
        val (wins, draws, losses) = if (white) chances else chances.reversed()
        return (after("multipv")?.toIntOrNull() ?: 1) to Line(Move.parse(move), score, wins, draws, losses)
    }

    fun close() {
        try {
            send("quit")
        } catch (_: IOException) {
        }
        process.destroy()
    }
}

/** Chooses moves in the background. Only the newest request matters; older ones are dropped. */
class OpponentEngine(path: String, level: Level, private val thinkTime: Int, threads: Int, hashMb: Int) {
    @Suppress("PLATFORM_CLASS_MAPPED_TO_KOTLIN")
    private val lock = Object()
    private var requestId = 0
    private var pending: GameLine? = null
    private var searching = false
    private var move: Move? = null
    private var error: String? = null
    private var closed = false
    private var stockfish: StockfishProcess? = null
    private val options = buildMap<String, Any> {
        put("Threads", threads)
        put("Hash", hashMb)
        if (level.elo != null) {
            put("UCI_LimitStrength", true)
            put("UCI_Elo", level.elo)
        }
    }

    init {
        thread(isDaemon = true, name = "opponent") { run(path) }
    }

    fun request(line: GameLine) = replace(line)
    fun cancel() = replace(null)

    private fun replace(line: GameLine?) {
        synchronized(lock) {
            requestId++
            pending = line
            move = null
            if (searching) try {
                stockfish?.send("stop")
            } catch (_: IOException) {
            }
            lock.notifyAll()
        }
    }

    /** The chosen move, once, or null. Throws if Stockfish failed. */
    fun poll(): Move? = synchronized(lock) {
        error?.let { throw IllegalStateException(it) }
        move.also { move = null }
    }

    fun close() {
        synchronized(lock) {
            closed = true
            replace(null)
        }
    }

    private fun run(path: String) {
        try {
            val engine = StockfishProcess(path)
            try {
                engine.setUp(options)
                synchronized(lock) { stockfish = engine }
                while (true) {
                    val (line, id) = synchronized(lock) {
                        while (pending == null && !closed) lock.wait()
                        if (closed) return
                        val next = pending!!
                        pending = null
                        searching = true
                        engine.startSearch(next, thinkTime)
                        next to requestId
                    }
                    val (best, _) = engine.finishSearch(line)
                    synchronized(lock) {
                        searching = false
                        if (id == requestId) move = best
                    }
                }
            } finally {
                engine.close()
            }
        } catch (problem: Exception) {
            synchronized(lock) { if (!closed) error = problem.message ?: "unknown error" }
        }
    }
}
