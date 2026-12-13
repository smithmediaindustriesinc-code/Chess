package com.chessgame.app.engine

import com.chessgame.app.rules.GameLine
import com.chessgame.app.rules.Kind
import com.chessgame.app.rules.Move
import com.chessgame.app.rules.Position
import java.io.IOException
import kotlin.concurrent.thread
import kotlin.math.max

const val TOP_MOVES = 10

/** Labels work like chess.com's: how much of its winning chances a move threw away. Best first. */
enum class Label(val symbol: String, val color: Long, val phrase: String) {
    BRILLIANT("!!", 0xFF1BACA6, "a brilliant move"),
    GREAT("!", 0xFF5C8BB0, "a great move"),
    BEST("star", 0xFF81B64C, "the best move"),
    EXCELLENT("check", 0xFF81B64C, "an excellent move"),
    GOOD("check", 0xFF95AF8A, "a good move"),
    INACCURACY("?!", 0xFFF0C242, "an inaccuracy"),
    MISTAKE("?", 0xFFE58F2A, "a mistake"),
    BLUNDER("??", 0xFFCA3431, "a blunder"),
}

// Largest loss of expected points (a win is 1, a draw is half) for each label.
private const val EXCELLENT_LOSS = 0.02
private const val GOOD_LOSS = 0.05
private const val INACCURACY_LOSS = 0.10
private const val MISTAKE_LOSS = 0.20

private const val SAME_AS_BEST = 10      // hundredths of a pawn: this close to the top move also counts as best
private const val EXCELLENT_PAWNS = 100  // losing more than this is at most "good", even when won anyway
private const val ONLY_MOVE_GAP = 0.15   // "great": every other move is at least this much worse
private const val SACRIFICE = 2          // "brilliant": gives up at least this much material (pawn = 1)
private const val ALREADY_WINNING = 0.97 // no "brilliant" when the game was already won
private const val STILL_OK = 0.45        // ...or when the sacrifice leaves you worse off

/** Stockfish's view of one position. Finished games have no lines. */
class Analysis(val lines: List<Line>, private val whitePoints: Double, val score: Score) {
    constructor(lines: List<Line>) : this(lines, lines[0].points(true), lines[0].score)

    val finished get() = lines.isEmpty()
    fun points(white: Boolean) = if (white) whitePoints else 1 - whitePoints

    companion object {
        /**
         * Positions where the game is over need no engine. Real games can go on after a repetition or
         * fifty quiet moves, because a player has to claim those draws: pass claimedDraws = false for them.
         */
        fun ofFinished(line: GameLine, claimedDraws: Boolean): Analysis? {
            val result = line.result ?: return null
            if (!claimedDraws && result.canPlayOn) return null
            return when (result.whiteWon) {
                true -> Analysis(emptyList(), 1.0, Score(Score.MATE))
                false -> Analysis(emptyList(), 0.0, Score(-Score.MATE))
                null -> Analysis(emptyList(), 0.5, Score(0))
            }
        }
    }
}

/**
 * Analyses positions in the background and remembers every result. Call want() with the positions
 * you care about, most important first, so the one on screen is ready soonest.
 */
class Reviewer(
    path: String, private val thinkTime: Int, threads: Int, topMoves: Int, private val claimedDraws: Boolean = true,
) {
    @Suppress("PLATFORM_CLASS_MAPPED_TO_KOTLIN")
    private val lock = Object()
    private var wanted = emptyList<GameLine>()
    private val results = HashMap<String, Analysis>()
    private var closed = false
    private var stockfish: StockfishProcess? = null
    private val options = mapOf("Threads" to threads, "Hash" to 32, "UCI_ShowWDL" to true, "MultiPV" to topMoves)

    @Volatile
    var error: String? = null
        private set

    init {
        thread(isDaemon = true, name = "reviewer") { run(path) }
    }

    fun want(lines: List<GameLine>) {
        synchronized(lock) {
            wanted = lines
            lock.notifyAll()
        }
    }

    fun get(line: GameLine): Analysis? =
        Analysis.ofFinished(line, claimedDraws) ?: synchronized(lock) { results[line.position.fen] }

    fun close() {
        synchronized(lock) {
            closed = true
            try {
                stockfish?.send("stop")
            } catch (_: IOException) {
            }
            lock.notifyAll()
        }
    }

    private fun run(path: String) {
        try {
            val engine = StockfishProcess(path)
            try {
                engine.setUp(options)
                synchronized(lock) { stockfish = engine }
                while (true) {
                    val line = synchronized(lock) {
                        var next = nextWanted()
                        while (next == null && !closed) {
                            lock.wait()
                            next = nextWanted()
                        }
                        if (closed) return
                        engine.startSearch(next!!, thinkTime)
                        next
                    }
                    val (_, lines) = engine.finishSearch(line)
                    if (lines.isEmpty()) throw IOException("Stockfish gave no moves")
                    synchronized(lock) { results[line.position.fen] = Analysis(lines) }
                }
            } finally {
                engine.close()
            }
        } catch (problem: Exception) {
            synchronized(lock) { if (!closed) error = problem.message ?: "unknown error" }
        }
    }

    private fun nextWanted() =
        wanted.firstOrNull { it.position.fen !in results && Analysis.ofFinished(it, claimedDraws) == null }
}

/** The label for the last move of `line`, given analyses of the positions before and after it. */
fun classify(line: GameLine, before: Analysis, after: Analysis): Label? {
    val best = before.lines.firstOrNull() ?: return null
    val move = line.moves.last()
    val board = line.positions[line.positions.size - 2]
    val white = board.whiteToMove
    // The same search judged both moves, so compare inside it when the move is in the list.
    val played = before.lines.firstOrNull { it.move == move }
    val points = played?.points(white) ?: after.points(white)
    val loss = max(0.0, best.points(white) - points)
    // Once a game is clearly won or lost the chances stop moving, so pawns break the tie.
    val pawnsLost = best.score.forSide(white) - (played?.score ?: after.score).forSide(white)

    val isBest = move == best.move || loss <= 0.001 && pawnsLost <= SAME_AS_BEST
    if ((isBest || loss <= EXCELLENT_LOSS) && best.points(white) < ALREADY_WINNING && points >= STILL_OK &&
        isSacrifice(board, move)
    ) return Label.BRILLIANT
    return when {
        isBest -> if (move == best.move && isOnlyMove(line, before, white)) Label.GREAT else Label.BEST
        loss <= EXCELLENT_LOSS -> if (pawnsLost <= EXCELLENT_PAWNS) Label.EXCELLENT else Label.GOOD
        loss <= GOOD_LOSS -> Label.GOOD
        loss <= INACCURACY_LOSS -> Label.INACCURACY
        loss <= MISTAKE_LOSS -> Label.MISTAKE
        else -> Label.BLUNDER
    }
}

/** Every other move is clearly worse. Taking back a piece just taken doesn't count. */
private fun isOnlyMove(line: GameLine, before: Analysis, white: Boolean): Boolean {
    if (before.lines.size < 2) return false
    val move = line.moves.last()
    val previous = line.moves.getOrNull(line.moves.size - 2)
    if (previous?.to == move.to && line.positions[line.positions.size - 2].isCapture(move)) return false
    return before.lines[0].points(white) - before.lines[1].points(white) >= ONLY_MOVE_GAP
}

/** After the move, can the opponent win at least SACRIFICE points of material? */
fun isSacrifice(board: Position, move: Move): Boolean {
    val white = board.whiteToMove
    val taken = when {
        board.isEnPassant(move) -> 1
        board.isCapture(move) -> board[move.to]!!.kind.value
        else -> 0
    }
    val after = board.play(move)
    return after.pieces.any { (square, piece) ->
        if (piece.white != white || piece.kind == Kind.PAWN || piece.kind == Kind.KING) return@any false
        val captures = after.legalMoves.filter { it.to == square && after.isCapture(it) }
        if (captures.isEmpty()) return@any false
        val cheapest = captures.minOf { after[it.from]!!.kind.value }
        val defended = after.attackers(square, white).isNotEmpty()
        piece.kind.value - (if (defended) cheapest else 0) - taken >= SACRIFICE
    }
}
