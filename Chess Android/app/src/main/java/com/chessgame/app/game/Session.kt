package com.chessgame.app.game

import com.chessgame.app.rules.GameLine
import com.chessgame.app.rules.Move
import com.chessgame.app.rules.Position
import com.chessgame.app.rules.Result

/** One game of chess between two players. Knows nothing about screens or Stockfish. */
class Session(white: Player, black: Player, start: GameLine) {
    var line = start
        private set
    var sans = start.moves.mapIndexed { i, move -> start.positions[i].san(move) } // e.g. ["e4", "e5", "Nf3"]
        private set
    var result: Result? = start.result
        private set
    var error: String? = null    // message if a player failed, e.g. the engine stopped
        private set
    var gameNumber = 1           // goes up when another game is started with restart()
        private set
    private val players = mutableMapOf(true to white, false to black)
    private val drawOffers = mutableMapOf(true to false, false to false)

    val position get() = line.position
    val current get() = player(position.whiteToMove)
    val active get() = result == null && error == null
    val waitingForHuman get() = active && current.isHuman

    init {
        players.values.forEach { it.gameStarted(line) }
        beginTurn()
    }

    fun player(white: Boolean) = players.getValue(white)
    fun hasOfferedDraw(white: Boolean) = drawOffers.getValue(white)

    /** Call often: plays the current player's move when it is ready. */
    fun update() {
        for ((white, player) in players) {
            if (!active) return
            val events = try {
                player.events()
            } catch (left: PlayerLeft) {
                error = left.message
                return
            }
            for (event in events) handle(white, event)
        }
        if (!active) return
        val move = try {
            current.poll()
        } catch (left: PlayerLeft) {
            error = left.message
            return
        } catch (problem: Exception) {
            error = "${current.name} stopped working: ${problem.message}"
            return
        }
        if (move != null && !play(move)) error = "${current.name} sent an illegal move: ${move.uci}"
    }

    private fun handle(white: Boolean, event: PlayerEvent) {
        if (!active) return
        when (event) {
            PlayerEvent.RESIGN -> result = Result(!white, "resignation")
            PlayerEvent.DRAW_OFFER -> drawOffers[white] = true
            PlayerEvent.DRAW_ACCEPT -> if (hasOfferedDraw(!white)) result = Result(null, "agreement")
        }
    }

    /** Plays a move made on this phone's board. Returns whether it was allowed. */
    fun humanMove(move: Move) = waitingForHuman && play(move)

    private fun play(move: Move): Boolean {
        if (move !in position.legalMoves) return false
        sans = sans + position.san(move)
        drawOffers[!position.whiteToMove] = false // moving declines the opponent's offer
        line = line.play(move)
        result = line.result
        players.values.forEach { it.positionChanged(line) }
        beginTurn()
        return true
    }

    private fun beginTurn() {
        if (active) current.startTurn(line)
    }

    /** How many moves Undo would take back (0 if it isn't possible). */
    fun undoCount(): Int {
        if (error != null || players.values.any { !it.allowsUndo }) return 0
        var turn = position.whiteToMove
        for (count in 1..minOf(2, sans.size)) {
            turn = !turn
            if (player(turn).isHuman) return count
        }
        return 0
    }

    /** Goes back to the latest earlier position where a human is to move. */
    fun undo() = takeBack(undoCount())

    fun takeBack(count: Int) {
        if (count == 0 || count > sans.size) return
        current.cancelTurn()
        line = line.upTo(sans.size - count)
        sans = sans.dropLast(count)
        result = null
        error = null
        players.values.forEach { it.positionChanged(line) }
        beginTurn()
    }

    /** The human gives up (whoever is to move, if both are human). */
    fun resign() {
        if (!active) return
        val loser = if (current.isHuman) position.whiteToMove else !position.whiteToMove
        current.cancelTurn()
        result = Result(!loser, "resignation")
        player(!loser).opponentResigned()
    }

    /** The human playing this color wants a draw. */
    fun offerOrAcceptDraw(white: Boolean) {
        if (!active) return
        if (hasOfferedDraw(!white)) {
            result = Result(null, "agreement")
            player(!white).opponentAcceptedDraw()
        } else if (!hasOfferedDraw(white)) {
            drawOffers[white] = true
            player(!white).opponentOfferedDraw()
        }
    }

    /** Hands one side to someone else mid-game (Teaching mode). */
    fun setPlayer(white: Boolean, player: Player) {
        if (position.whiteToMove == white) player(white).cancelTurn()
        player(white).close()
        players[white] = player
        error = null
        player.gameStarted(line)
        if (position.whiteToMove == white) beginTurn()
    }

    /** Starts again from another position with the same players (Teaching mode). */
    fun restart(start: Position) {
        current.cancelTurn()
        gameNumber++
        line = GameLine(start)
        sans = emptyList()
        result = line.result
        error = null
        players.values.forEach { it.gameStarted(line) }
        beginTurn()
    }

    /** Stops the player to move from thinking until resume() (while a position is set up). */
    fun pause() = current.cancelTurn()
    fun resume() = beginTurn()

    fun close() = players.values.forEach { it.close() }
}
