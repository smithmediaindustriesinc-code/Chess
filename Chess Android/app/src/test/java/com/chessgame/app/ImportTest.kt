package com.chessgame.app

import com.chessgame.app.engine.Label
import com.chessgame.app.rules.Move
import com.chessgame.app.rules.Position
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

const val SAMPLE_PGN = """[Event "Club night"]
[Site "?"]
[Date "2024.05.01"]
[White "Ann"]
[Black "Bob"]
[Result "1-0"]

1. e4 {best [%clk 0:01] (by) test} e5 2. Bc4 (2. Nf3 Nc6 (2... d6)) 2... Nc6 3. Qh5 $1 Nf6?? ; oh no
4. Qxf7# 1-0"""

/** Importing games and reviewing them. */
class ImportTest {
    private val app = AppModel(STOCKFISH)

    @After
    fun closeEverything() = app.showMenu()

    private fun problem(text: String): String = try {
        readGames(text)
        throw AssertionError("accepted: ${text.take(60)}")
    } catch (problem: ImportProblem) {
        problem.message!!
    }

    @Test
    fun readsEveryMoveTextPythonChessWrites() {
        var count = 0
        for (line in javaClass.getResource("/rules.txt")!!.readText().lines()) {
            val facts = if (line.startsWith("game|")) line.drop(5) else if (line.startsWith("move|")) line.drop(5).substringAfter("|") else continue
            val (fen, chess960, _, moves) = facts.split("|")
            val position = Position.fromFen(fen, chess960 == "1")
            for (move in moves.split(" ").filter { it.isNotEmpty() }) {
                val uci = move.substringBefore("=")
                val castling = findMove(position, move.substringAfter("="))
                assertEquals("$fen ${move.substringAfter("=")}", position.legalMoves.first { it.uci == uci }, castling)
                count++
            }
        }
        assertTrue("$count", count > 100_000)
    }

    @Test
    fun readsCommentsVariationsAndHeaders() {
        val game = readGames(SAMPLE_PGN).single()
        assertEquals("Ann vs Bob", game.title)
        assertEquals("White won, 4 moves, Club night, 2024.05.01", game.summary)
        assertTrue(game.line.position.isCheckmate)
        val two = readGames((SAMPLE_PGN + "\n\n" + SAMPLE_PGN.replace("Ann", "Cat")).replace("\n", "\r\n"))
        assertEquals(listOf("Ann", "Cat"), two.map { it.white })
        assertEquals("Cat", readGames(two[1].text).single().white)
        val bare = readGames("1.d4 d5 2.c4 dxc4 3.e2e4 1/2-1/2 1. e4").let { it }
        assertEquals(listOf(5, 1), bare.map { it.line.moves.size })
        assertEquals("Draw, 3 moves", bare[0].summary)
        val start = Position.chess960Start(0)
        assertTrue(readGames("[Variant \"Chess960\"]\n[FEN \"${start.fen}\"]\n\n1. e4 e5").single().line.start.chess960)
        assertEquals("Zoë", readGames(readText(SAMPLE_PGN.replace("Ann", "Zoë").byteInputStream(Charsets.ISO_8859_1))).single().white)
    }

    @Test
    fun badTextIsExplained() {
        assertTrue(problem(" \n").contains("nothing"))
        assertTrue(problem("hello there, https://example.com").contains("No chess game"))
        assertEquals("A move could not be read: \"Qh8\" (move 2).", problem("1. e4 e5 2. Qh8"))
        assertTrue(problem("[Variant \"Atomic\"]\n\n1. e4").contains("normal chess"))
        for (junk in listOf("\u0000\u0001", "[".repeat(5000), "(".repeat(5000), "{", "1. e4 ".repeat(3000), "[FEN \"x\"]\n\n1. e4"))
            problem(junk)
        assertTrue(runCatching { readText("x".repeat(5_000_001).byteInputStream()) }.exceptionOrNull() is ImportProblem)
    }

    private fun import(text: String): GameController {
        app.startImport()
        (app.screen as ImportScreen).load(text)
        return (app.screen as GameScreen).controller
    }

    private fun waitUntil(what: String, game: GameController, condition: (GameView) -> Boolean) =
        waitFor(what, 40) { game.update(); condition(game.view) }

    @Test
    fun importedGamesAreReviewed() {
        val game = import(SAMPLE_PGN)
        assertEquals(0, game.view.ply)
        assertEquals("Imported: Ann (White) vs Bob (Black)", game.view.names)
        assertTrue(game.view.note!!, game.view.note!!.startsWith("Reviewed 0 of 7"))
        waitUntil("labels", game) { it.teaching!!.labels.size == 7 }
        assertEquals(Label.BLUNDER, game.view.teaching!!.labels[5])
        game.lookAt(6)
        assertNull(game.view.note)
        val later = AppModel(STOCKFISH)
        later.restoreGame(app.saveGame()!!)
        assertEquals(game.view.names, (later.screen as GameScreen).controller.view.names)
        later.showMenu()
        game.startPosition()
        assertFalse(game.view.names.startsWith("Imported"))
    }

    @Test
    fun resignedGamesCanBePlayedOn() {
        val game = import("1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 0-1")
        assertEquals("Black won", game.view.status)
        game.returnToGame()
        game.move(Move.parse("h5f7"))
        assertEquals("White wins by checkmate", game.view.status)
    }

    @Test
    fun movesAfterAnUnclaimedRepetitionAreReviewed() {
        val game = import("1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6 4. Ng1 Ng8 5. e4 e5")
        waitUntil("labels", game) { it.teaching!!.labels.size == 10 }
    }

    @Test
    fun problemsStayOnTheImportScreen() {
        app.startImport()
        val screen = app.screen as ImportScreen
        screen.load("nonsense")
        assertEquals("No chess game was found in that text.", screen.error)
        assertSame(screen, app.screen)
    }
}
