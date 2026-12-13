package com.chessgame.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.chessgame.app.engine.Analysis
import com.chessgame.app.engine.Label
import com.chessgame.app.engine.OpponentEngine
import com.chessgame.app.engine.Reviewer
import com.chessgame.app.engine.TOP_MOVES
import com.chessgame.app.engine.classify
import com.chessgame.app.game.HumanPlayer
import com.chessgame.app.game.Session
import com.chessgame.app.game.StockfishPlayer
import com.chessgame.app.rules.GameLine
import com.chessgame.app.rules.Move
import com.chessgame.app.rules.Piece
import com.chessgame.app.rules.Position
import com.chessgame.app.rules.sideName

/** Everything the game screen shows. A new one is made whenever something changes. */
data class GameView(
    val names: String,
    val status: String,
    val statusIsProblem: Boolean,
    val note: String?,               // looking back, draw offers, hint trouble
    val position: Position,
    val lastMove: Move?,
    val canMove: Boolean,
    val viewing: Boolean,
    val ply: Int,                    // moves played in the position on screen
    val sans: List<String>,
    val firstNumber: Int,
    val blackStarted: Boolean,
    val flipped: Boolean,
    val hints: List<Move>,
    val badge: Pair<Int, Label>?,    // square and review label
    val evaluation: Analysis?,
    val evaluationText: String?,     // null when the bar is off
    val active: Boolean,
    val canUndo: Boolean,
    val canHint: Boolean,
    val drawOfferLabel: String?,     // null when there is nobody to offer a draw to
    val canOfferDraw: Boolean,
    val askBeforeLeaving: Boolean,
    val remote: Boolean,
    val teaching: TeachingView?,
)

data class TeachingView(
    val labels: Map<Int, Label>,     // move index -> label
    val verdict: String?,
    val verdictLabel: Label?,
    val topMoves: List<Pair<String, String>>,  // move and score
    val topMovesNote: String?,       // shown instead of the list
    val whiteIsHuman: Boolean,
    val blackIsHuman: Boolean,
    val arrows: Int,                 // how many best moves are drawn: 3, 1 or 0
    val setup: Position?,            // the position being set up
    val setupProblem: String?,
)

/** The Stockfish copies a game uses, started only when needed. */
class Engines(private val path: String, private val settings: Settings) {
    private var opponent: OpponentEngine? = null
    private var reviewer: Reviewer? = null

    fun stockfishPlayer(): StockfishPlayer {
        val engine = opponent ?: OpponentEngine(
            path, settings.levelInfo, settings.thinkTime, settings.threads, settings.hashMb,
        ).also { opponent = it }
        return StockfishPlayer(settings.levelInfo, engine)
    }

    fun reviewer(topMoves: Int, claimedDraws: Boolean = true) =
        reviewer ?: Reviewer(path, REVIEW_TIME, minOf(2, settings.threads), topMoves, claimedDraws).also { reviewer = it }

    fun close() {
        opponent?.close()
        reviewer?.close()
    }

    private companion object {
        const val REVIEW_TIME = 600
    }
}

/** Runs one game and works out what the screen shows. Call update() many times a second. */
class GameController(
    val session: Session,
    private val engines: Engines,
    private val showEval: Boolean,
    private val teaching: Boolean = false,
    private val imported: ImportedGame? = null,
    val recorder: Recorder? = null,
) {
    private val localWhite = session.player(true).isHuman
    private val remote = listOf(true, false).map(session::player).firstOrNull { it.isRemote }
    private var flipped = !localWhite && session.player(false).isHuman
    private var lookingAt: Int? = if (imported == null) null else 0      // moves played in an earlier position on screen, or null for now
    private var hintWanted = false
    private var arrows = 3
    private var setup: Position? = null
    private var seen = session.line
    private var lines = everyLine()         // the game after 0, 1, 2... moves
    private var reviewer: Reviewer? = null
    private val labels = HashMap<Pair<String, Move>, Label?>()
    private var topMovesFor: Analysis? = null
    private var topMoves = emptyList<Pair<String, String>>()

    private val shownPly get() = lookingAt ?: session.line.moves.size
    private val shown get() = lines[shownPly]

    /** Still the imported game, rather than something played or set up after it. */
    private val showsImported get() = imported != null && seen.moves == imported.line.moves && seen.start.fen == imported.line.start.fen

    private fun everyLine() = (0..session.line.moves.size).map(session.line::upTo)

    /** The imported game's own text, while it is still what is on the board. */
    val importedText get() = imported?.text?.takeIf { showsImported }

    var view by mutableStateOf(start())
        private set

    private fun start(): GameView {
        wantReviews()
        return build()
    }

    fun update() {
        if (setup == null) session.update()
        recorder?.update(session)
        if (session.line !== seen) lineChanged()
        refresh()
    }

    private fun refresh() {
        val next = build()
        if (next != view) view = next
    }

    private fun lineChanged() {
        val old = seen
        seen = session.line
        lines = everyLine()
        val ply = lookingAt
        // Keep looking at the same earlier position, unless it was undone or replaced.
        if (ply != null && (seen.start !== old.start || ply >= seen.moves.size ||
                seen.moves.take(ply) != old.moves.take(ply))
        ) lookingAt = null
        if (lookingAt == null) hintWanted = false
        wantReviews()
    }

    private fun act(action: () -> Unit) {
        action()
        update()
    }

    // --- Buttons and the board ---

    fun move(move: Move) = act { if (lookingAt == null && setup == null) session.humanMove(move) }
    fun undo() = act { if (teaching && session.undoCount() == 0) session.takeBack(1) else session.undo() }
    fun resign() = act { session.resign() }
    fun offerDraw() = act { session.offerOrAcceptDraw(localWhite) }
    fun flip() = act { flipped = !flipped }
    fun hint() = act { hintWanted = true; wantReviews() }

    /** Shows the position after `ply` moves, without undoing anything. The latest returns to the game. */
    fun lookAt(ply: Int) = act {
        val total = session.line.moves.size
        lookingAt = ply.coerceIn(0, total).takeIf { it < total }
        hintWanted = false
        wantReviews()
    }

    fun step(by: Int) = lookAt(shownPly + by)
    fun returnToGame() = lookAt(session.line.moves.size)

    // --- Teaching ---

    fun switchSide(white: Boolean) = act {
        val next = if (session.player(white).isHuman) engines.stockfishPlayer() else HumanPlayer()
        session.setPlayer(white, next)
    }

    fun switchArrows() = act { arrows = when (arrows) { 3 -> 1; 1 -> 0; else -> 3 } }

    fun startPosition() = act {
        if (setup != null) setup = Position.START else restart(Position.START)
    }

    private fun restart(position: Position) {
        lookingAt = null
        session.restart(position)
    }

    fun startSetup() = act {
        session.pause() // Stockfish waits while you set up
        setup = Position(List(64) { shown.position[it] }, shown.position.whiteToMove)
    }

    fun cancelSetup() = act {
        setup = null
        session.resume()
    }

    fun finishSetup() = act {
        val position = setup
        if (position != null && position.problem() == null) {
            setup = null
            restart(position.asNewGame())
        }
    }

    fun clearSetup() = act { setup = setup?.let { Position.EMPTY.withTurn(it.whiteToMove) } }
    fun switchSetupTurn() = act { setup = setup?.let { it.withTurn(!it.whiteToMove) } }
    fun place(square: Int, piece: Piece?) = act { setup = setup?.with(square, piece) }

    /** Moves a piece while setting up; `to` null takes it off the board. */
    fun moveSetupPiece(from: Int, to: Int?) = act {
        val position = setup ?: return@act
        val piece = position[from] ?: return@act
        val lifted = position.with(from, null)
        setup = if (to == null) lifted else lifted.with(to, piece)
    }

    // --- Review ---

    private fun wantReviews() {
        if (!teaching && !showEval && !hintWanted) return
        val ply = shownPly
        // The position on screen and the move that led to it, then onwards, then backwards.
        val wanted = if (!teaching) listOf(shown)
        else listOf(shown, lines[maxOf(0, ply - 1)]) + lines.drop(ply) + lines.take(ply).reversed()
        val reviewer = reviewer
            ?: engines.reviewer(if (teaching) TOP_MOVES else 3, claimedDraws = imported == null).also { reviewer = it }
        reviewer.want(wanted)
    }

    /** The label of move number `ply` (from 0), once the positions around it are analysed. */
    private fun label(ply: Int): Label? {
        val line = session.line
        val key = line.positions[ply].fen to line.moves[ply]
        if (key in labels) return labels[key]
        val before = reviewer?.get(lines[ply]) ?: return null
        val after = reviewer?.get(lines[ply + 1]) ?: return null
        return classify(lines[ply + 1], before, after).also { labels[key] = it }
    }

    // --- What the screen shows ---

    private fun build(): GameView {
        val line = session.line
        val shown = shown
        val ply = shownPly
        val viewing = lookingAt != null
        val analysis = reviewer?.get(shown)
        val ready = analysis?.takeIf { !it.finished }
        val lastMove = shown.moves.lastOrNull()
        val teachingView = if (teaching) teachingView(shown, analysis) else null
        val hintCount = if (teaching) arrows else if (hintWanted) 3 else 0
        val mine = session.hasOfferedDraw(localWhite)
        val theirs = session.hasOfferedDraw(!localWhite)
        return GameView(
            names = (if (showsImported) "Imported: " else "") + "${session.player(true).name} (White) vs ${session.player(false).name} (Black)",
            status = status(),
            statusIsProblem = session.error != null,
            note = if (showsImported) importedNote(teachingView) else note(mine, theirs),
            position = shown.position,
            lastMove = lastMove,
            canMove = session.waitingForHuman && !viewing && setup == null,
            viewing = viewing,
            ply = ply,
            sans = session.sans,
            firstNumber = line.start.fullMoves,
            blackStarted = !line.start.whiteToMove,
            flipped = flipped,
            hints = ready?.lines.orEmpty().take(hintCount).map { it.move },
            badge = teachingView?.labels?.get(ply - 1)?.let { label -> lastMove?.let { landing(shown, it) to label } },
            evaluation = ready,
            evaluationText = if (teaching || showEval) evaluationText(analysis) else null,
            active = session.active,
            canUndo = session.undoCount() > 0 || teaching && session.sans.isNotEmpty(),
            canHint = remote == null && session.waitingForHuman && !viewing && reviewer?.error == null,
            drawOfferLabel = if (remote == null) null else if (theirs) "Accept draw" else "Offer draw",
            canOfferDraw = session.active && (theirs || !mine),
            askBeforeLeaving = session.active && (session.sans.isNotEmpty() || remote != null),
            remote = remote != null,
            teaching = teachingView,
        )
    }

    /** Where the moved piece is now: in Chess960 a castling king doesn't land on the square it moved to. */
    private fun landing(line: GameLine, move: Move): Int {
        val before = line.positions[line.positions.size - 2]
        return if (before.castlingRook(move) == null) move.to
        else line.position.king(before.whiteToMove) ?: move.to
    }

    private fun status(): String {
        session.error?.let { return it }
        session.result?.let { (whiteWon, reason) ->
            return if (whiteWon == null) "Draw by $reason" else "${sideName(whiteWon)} wins by $reason"
        }
        if (showsImported) imported?.ending?.let { return it } // e.g. by resignation, which the board doesn't show
        if (!session.current.isHuman) return session.current.waitingText
        return sideName(session.position.whiteToMove) + " to move" + if (session.position.isCheck) " (check)" else ""
    }

    private fun importedNote(teaching: TeachingView?): String? {
        val total = session.sans.size
        val done = teaching?.labels?.size ?: 0
        return listOfNotNull(
            if (done < total && reviewer?.error == null) "Reviewed $done of $total moves..." else null,
            if (lookingAt == 0) "Press > or tap a move to step through the game." else null,
        ).joinToString("\n").ifEmpty { null }
    }

    private fun note(mine: Boolean, theirs: Boolean): String? {
        val notes = ArrayList<String>()
        lookingAt?.let {
            notes += "Looking back at ${if (it == 0) "the start" else moveName(it - 1)}. Tap the board to return."
        }
        if (remote != null && session.active) {
            if (theirs) notes += "${remote.name} offers a draw. Making a move declines it."
            else if (mine) notes += "You offered a draw."
        }
        recorder?.problem?.let { notes += it }
        if (!teaching) reviewer?.error?.let { notes += "Hints stopped: $it" }
        return notes.joinToString("\n").ifEmpty { null }
    }

    /** e.g. "12. Nf3" or "12... Nc6" for the move with this index. */
    private fun moveName(index: Int): String {
        val start = session.line.start
        val slot = index + if (start.whiteToMove) 0 else 1
        return "${start.fullMoves + slot / 2}${if (slot % 2 == 0) "." else "..."} ${session.sans[index]}"
    }

    private fun evaluationText(analysis: Analysis?): String {
        if (analysis == null) return reviewer?.error?.let { "Evaluation stopped: $it" } ?: "Evaluating..."
        if (analysis.finished) return "Game over"
        val best = analysis.lines[0]
        val (white, draw, black) = listOf(best.wins, best.draws, best.losses).map { Math.round(it / 10.0) }
        return "${best.score.long}   White $white%  Draw $draw%  Black $black%"
    }

    private fun teachingView(shown: GameLine, analysis: Analysis?): TeachingView {
        val labels = LinkedHashMap<Int, Label>()
        for (ply in session.sans.indices) label(ply)?.let { labels[ply] = it }
        if (analysis !== topMovesFor) {
            topMovesFor = analysis
            topMoves = analysis?.lines.orEmpty().map { shown.position.san(it.move) to it.score.short }
        }
        val index = shown.moves.size - 1
        val label = labels[index]
        return TeachingView(
            labels = labels,
            verdict = if (index < 0) null else verdict(index, label),
            verdictLabel = label,
            topMoves = topMoves,
            topMovesNote = when {
                topMoves.isNotEmpty() -> null
                analysis != null -> "Game over"
                else -> reviewer?.error?.let { "Review stopped: $it" } ?: "Thinking..."
            },
            whiteIsHuman = session.player(true).isHuman,
            blackIsHuman = session.player(false).isHuman,
            arrows = arrows,
            setup = setup,
            setupProblem = setup?.problem(),
        )
    }

    private fun verdict(index: Int, label: Label?): String {
        val name = moveName(index)
        if (label == null) return "$name: reviewing..."
        val text = "$name is ${label.phrase}."
        if (label in listOf(Label.BRILLIANT, Label.GREAT, Label.BEST)) return text
        val before = lines[index]
        val best = reviewer?.get(before)?.lines?.firstOrNull()?.move ?: return text
        return if (best == session.line.moves[index]) text else "$text Best was ${before.position.san(best)}."
    }

    fun close() {
        recorder?.update(session)
        session.close()
        engines.close()
    }
}
