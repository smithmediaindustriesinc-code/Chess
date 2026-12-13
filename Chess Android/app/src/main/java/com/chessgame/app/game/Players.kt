package com.chessgame.app.game

import com.chessgame.app.engine.Level
import com.chessgame.app.engine.OpponentEngine
import com.chessgame.app.lan.Connection
import com.chessgame.app.rules.GameLine
import com.chessgame.app.rules.Move

/** The player can't go on. The text is shown to the user. */
class PlayerLeft(message: String) : Exception(message)

enum class PlayerEvent { RESIGN, DRAW_OFFER, DRAW_ACCEPT }

/** Everyone who can play. A Session only uses these methods, and none of them may block. */
abstract class Player(val name: String) {
    open val isHuman = false          // moves by touching this phone
    open val isRemote = false         // a person on another device
    open val allowsUndo = true
    open val waitingText get() = "$name is thinking..."

    open fun gameStarted(line: GameLine) {}
    open fun startTurn(line: GameLine) {}
    open fun cancelTurn() {}

    /** The chosen move, or null if still deciding. */
    open fun poll(): Move? = null
    open fun positionChanged(line: GameLine) {}
    open fun events(): List<PlayerEvent> = emptyList()
    open fun opponentResigned() {}
    open fun opponentOfferedDraw() {}
    open fun opponentAcceptedDraw() {}
    open fun close() {}
}

class HumanPlayer(name: String = "You") : Player(name) {
    override val isHuman = true
}

/** Both sides can share one engine, because only one of them thinks at a time. */
class StockfishPlayer(private val level: Level, private val engine: OpponentEngine) :
    Player("Stockfish (${level.name})") {
    override val waitingText get() = "Stockfish is thinking..."
    private var randomMove: Pair<Long, Move>? = null  // when to play it, and the move

    override fun startTurn(line: GameLine) {
        if (Math.random() < level.randomChance)
            randomMove = System.nanoTime() + RANDOM_MOVE_DELAY to line.position.legalMoves.random()
        else engine.request(line)
    }

    override fun cancelTurn() {
        randomMove = null
        engine.cancel()
    }

    override fun poll(): Move? {
        val (readyAt, move) = randomMove ?: return engine.poll()
        if (System.nanoTime() < readyAt) return null
        randomMove = null
        return move
    }

    private companion object {
        const val RANDOM_MOVE_DELAY = 600_000_000L
    }
}

/** A person on another phone or computer, reached through a Connection. */
class RemotePlayer(private val connection: Connection, name: String, private val isWhite: Boolean) : Player(name) {
    override val isRemote = true
    override val allowsUndo = false
    private lateinit var line: GameLine
    private var lastSent = 0  // move count after our latest move

    override fun gameStarted(line: GameLine) {
        this.line = line
    }

    override fun positionChanged(line: GameLine) {
        this.line = line
        if (line.position.whiteToMove == isWhite) { // the person on this phone just moved
            lastSent = line.moves.size
            connection.send("move", "uci" to line.moves.last().uci, "ply" to lastSent)
        }
    }

    override fun events(): List<PlayerEvent> {
        val found = ArrayList<PlayerEvent>()
        val lost = connection.lost // read first: messages may still be waiting
        while (true) {
            val message = connection.peek()
            if (message == null) {
                if (lost && found.isEmpty()) throw PlayerLeft("Lost the connection to $name.")
                return found
            }
            when (message.optString("type")) {
                "move" -> {
                    if (line.position.whiteToMove != isWhite) throw PlayerLeft("$name moved out of turn.")
                    return found
                }
                "leave" -> {
                    if (found.isNotEmpty()) return found // resigned, then left: the resignation counts
                    throw PlayerLeft("$name left the game.")
                }
                "resign" -> found += PlayerEvent.RESIGN
                "draw_accept" -> found += PlayerEvent.DRAW_ACCEPT
                // An offer sent before our latest move arrived was declined by that move.
                "draw_offer" -> {
                    val ply = message.opt("ply") as? Int
                    if (ply != null && ply >= lastSent) found += PlayerEvent.DRAW_OFFER
                }
            }
            connection.pop()
        }
    }

    override fun poll(): Move? {
        val message = connection.peek() ?: return null
        if (message.optString("type") != "move") return null
        connection.pop()
        try {
            require(message.opt("ply") == line.moves.size + 1)
            return Move.parse(message.opt("uci") as String)
        } catch (_: RuntimeException) {
            throw PlayerLeft("$name sent a move that made no sense.")
        }
    }

    override fun opponentResigned() = connection.send("resign")
    override fun opponentOfferedDraw() = connection.send("draw_offer", "ply" to line.moves.size)
    override fun opponentAcceptedDraw() = connection.send("draw_accept")

    override fun close() {
        connection.send("leave")
        connection.close()
    }
}
