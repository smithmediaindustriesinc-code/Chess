package com.chessgame.app.rules

/** Who won (null for a draw) and why. */
data class Result(val whiteWon: Boolean?, val reason: String) {
    /** In a game elsewhere, the players may not have noticed or claimed this draw. */
    val canPlayOn get() = reason == "threefold repetition" || reason == "fifty-move rule"
}

/** A game so far: every position from the start, and the moves between them. */
class GameLine private constructor(val positions: List<Position>, val moves: List<Move>) {
    constructor(start: Position) : this(listOf(start), emptyList())

    val start get() = positions.first()
    val position get() = positions.last()

    fun play(move: Move) = GameLine(positions + position.play(move), moves + move)

    fun upTo(ply: Int) = if (ply == moves.size) this else GameLine(positions.take(ply + 1), moves.take(ply))

    val result: Result? by lazy {
        val now = position
        when {
            now.isCheckmate -> Result(!now.whiteToMove, "checkmate")
            now.isInsufficientMaterial -> Result(null, "insufficient material")
            now.isStalemate -> Result(null, "stalemate")
            positions.count { it.repetitionKey == now.repetitionKey } >= 3 -> Result(null, "threefold repetition")
            now.halfMoves >= 100 -> Result(null, "fifty-move rule")
            else -> null
        }
    }
}
