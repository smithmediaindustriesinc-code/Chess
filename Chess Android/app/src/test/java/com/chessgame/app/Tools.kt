package com.chessgame.app

import com.chessgame.app.game.Player
import com.chessgame.app.game.PlayerEvent
import com.chessgame.app.rules.*
import java.io.File

/** The computer's own Stockfish, from the Chess App next door. */
val STOCKFISH: String = generateSequence(File("").absoluteFile) { it.parentFile }
    .map { File(it, "Chess App/stockfish/stockfish-windows-x86-64-universal.exe") }.first { it.exists() }.path

fun waitFor(what: String, seconds: Int = 20, condition: () -> Boolean) {
    val end = System.nanoTime() + seconds * 1_000_000_000L
    while (System.nanoTime() < end) {
        if (condition()) return
        Thread.sleep(10)
    }
    throw AssertionError("timed out waiting for: $what")
}

fun line(moves: String = "", start: Position = Position.START): GameLine =
    moves.split(" ").filter { it.isNotEmpty() }.fold(GameLine(start)) { line, uci ->
        require(Move.parse(uci) in line.position.legalMoves) { uci }
        line.play(Move.parse(uci))
    }

/** Stands in for an opponent elsewhere. */
class FakeRemote : Player("Remote") {
    override val allowsUndo = false
    val incoming = ArrayDeque<String>()
    val events = ArrayDeque<PlayerEvent>()
    override fun poll() = incoming.removeFirstOrNull()?.let(Move::parse)
    override fun events() = events.toList().also { events.clear() }
}
