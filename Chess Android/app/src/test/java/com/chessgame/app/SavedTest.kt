package com.chessgame.app

import com.chessgame.app.rules.Move
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import kotlin.io.path.createTempDirectory

/** Every game played or imported is saved. */
class SavedTest {
    private val folder = createTempDirectory().toFile()
    private val saved = SavedGames(folder)
    private val app = AppModel(STOCKFISH, saved = saved)
    private val game get() = (app.screen as GameScreen).controller

    @After
    fun closeEverything() {
        app.showMenu()
        folder.deleteRecursively()
    }

    private fun texts() = saved.files().map { it.readText() }
    private fun moves(text: String) = text.substringAfter("\n\n").trim()
    private fun play(vararg moves: String) = moves.forEach { game.move(Move.parse(it)) }
    private fun start(opponent: Opponent, chess960: Boolean = false) {
        app.change(Settings(opponent = opponent, chess960 = chess960))
        app.startGame()
    }

    @Test
    fun playedGamesAreSavedAfterEveryMove() {
        start(Opponent.SAME_PHONE)
        assertEquals(0, saved.files().size)
        play("e2e4")
        assertEquals("1. e4 *", moves(texts().single()))
        play("e7e5")
        game.resign()
        app.showMenu()
        assertEquals("1. e4 e5 0-1", moves(texts().single()))
        assertEquals("Player 1 vs Player 2", saved.describe(saved.files()[0]).title)
        assertTrue(saved.describe(saved.files()[0]).summary.startsWith("Black won, 1 move, Two players here, saved 20"))
    }

    @Test
    fun teachingSavesEachGameSeparately() {
        start(Opponent.TEACHING)
        game.switchSide(false)
        play("e2e4")
        game.startPosition()
        play("d2d4")
        assertEquals(listOf("1. d4 *", "1. e4 *"), texts().map(::moves).sorted())
    }

    @Test
    fun longChess960GamesOpenAgain() {
        start(Opponent.SAME_PHONE, chess960 = true)
        while (game.view.active && game.view.sans.size < 120) play(game.view.position.legalMoves.random().uci)
        val again = saved.open(saved.files().single())
        assertEquals(game.view.position.fen, again.line.position.fen)
        assertTrue(texts().single().lines().all { it.length < 80 })
    }

    @Test
    fun importsAreSavedOnceAndPlayingOnMakesANewGame() {
        repeat(2) {
            app.startImport()
            (app.screen as ImportScreen).load("1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 0-1")
        }
        assertEquals(1, saved.files().size)
        game.returnToGame()
        play("h5f7")
        assertEquals(2, saved.files().size)
        assertEquals(1, texts().count { "Qxf7#" in it })
    }

    @Test
    fun aGameAndroidClosedCarriesOnInTheSameFile() {
        start(Opponent.SAME_PHONE)
        play("e2e4")
        val state = app.saveGame()!!
        val later = AppModel(STOCKFISH, saved = saved)
        later.restoreGame(state)
        (later.screen as GameScreen).controller.move(Move.parse("e7e5"))
        assertEquals("1. e4 e5 *", moves(texts().single()))
        later.showMenu()
    }

    @Test
    fun damagedFilesAreExplained() {
        File(folder, "2020-01-01 broken.pgn").writeBytes(byteArrayOf(-1, 0))
        app.showSaved()
        val screen = app.screen as SavedScreen
        assertEquals("This file can't be read.", screen.describe(screen.files[0]).summary)
        screen.open(screen.files[0])
        assertTrue(screen.error != null)
        screen.delete(screen.files[0])
        assertEquals(0, screen.files.size)
    }
}
