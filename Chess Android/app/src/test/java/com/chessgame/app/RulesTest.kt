package com.chessgame.app

import com.chessgame.app.rules.*
import org.junit.Assert.*
import org.junit.Test

/** Compares the Kotlin rules with python-chess (see "test tools/make_rules_data.py"). */
class RulesTest {
    private val data = javaClass.getResource("/rules.txt")!!.readText().trim().lines().map { it.split("|") }

    private fun check(position: Position, facts: List<String>) {
        val (fen, chess960, flags, moves) = facts
        assertEquals(fen, position.fen)
        val mine = position.legalMoves.map { "${it.uci}=${position.san(it)}" }.sorted().joinToString(" ")
        assertEquals(fen, moves, mine)
        val myFlags = buildString {
            if (position.isCheck) append('c')
            if (position.isCheckmate) append('m')
            if (position.isStalemate) append('s')
            if (position.isInsufficientMaterial) append('i')
        }
        assertEquals(fen, flags, myFlags)
        assertEquals(fen, Position.fromFen(fen, chess960 == "1").fen)
    }

    @Test fun everyPositionInRandomGamesMatches() {
        var position = Position.START
        var count = 0
        for (line in data) when (line[0]) {
            "game" -> { position = Position.fromFen(line[1], line[2] == "1"); check(position, line.drop(1)) }
            "move" -> { position = position.play(Move.parse(line[1])); check(position, line.drop(2)); count++ }
        }
        assertTrue("$count moves", count > 5000)
    }

    @Test fun all960StartsMatch() {
        val starts = data.filter { it[0] == "start960" }
        assertEquals(960, starts.size)
        for (line in starts) assertEquals(line[2], Position.chess960Start(line[1].toInt()).fen)
    }

    @Test fun setUpPositionsAreJudgedTheSame() {
        for (line in data.filter { it[0] == "setup" }) {
            val position = Position.fromFen(line[1])
            assertEquals("${line[1]}: ${position.problem()}", line[2] == "1", position.problem() == null)
            assertEquals(line[1], line[3] == "1", position.isInsufficientMaterial)
        }
    }

    private fun count(position: Position, depth: Int): Long =
        if (depth == 1) position.legalMoves.size.toLong()
        else position.legalMoves.sumOf { count(position.play(it), depth - 1) }

    @Test fun moveCountsMatchTheKnownTotals() {
        assertEquals(197281, count(Position.START, 4))
        val tricky = Position.fromFen("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1")
        assertEquals(97862, count(tricky, 3))
    }

    @Test fun nonsenseIsRefused() {
        for (text in listOf("", "x", "8/8 w - - 0 1", Position.START_FEN.replace("KQkq", "Z9"),
            Position.START_FEN.replace("0 1", "a b"), Position.START_FEN.replace("pppppppp", "ppppppppp")))
            assertThrows(text, IllegalArgumentException::class.java) { Position.fromFen(text) }
        for (text in listOf("", "e2", "e2e9", "e7e8z", "e2e4e5"))
            assertThrows(text, IllegalArgumentException::class.java) { Move.parse(text) }
    }
}
