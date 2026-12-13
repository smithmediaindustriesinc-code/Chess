package com.chessgame.app

import android.content.ClipData
import android.content.ClipboardManager
import android.graphics.Bitmap
import androidx.activity.ComponentActivity
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTouchInput
import com.chessgame.app.engine.Label
import com.chessgame.app.rules.Position
import com.chessgame.app.rules.fileOf
import com.chessgame.app.rules.parseSquare
import com.chessgame.app.rules.rankOf
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import kotlin.io.path.createTempDirectory

/** Touches the real screens on a pretend phone. Pictures of them are saved in app/build/screens. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w393dp-h851dp-420dpi")
class ScreenTest {
    @get:Rule
    val screen = createAndroidComposeRule<ComponentActivity>()
    private val folder = createTempDirectory().toFile()
    private val app = AppModel(STOCKFISH, saved = SavedGames(folder))
    private val game get() = (app.screen as GameScreen).controller

    @After
    fun closeEverything() {
        app.showMenu()
        folder.deleteRecursively()
    }

    private fun open(settings: Settings, start: Boolean = true) {
        app.change(settings)
        if (start) app.startGame()
        screen.setContent { ChessApp(app) }
    }

    private fun picture(name: String) {
        screen.waitForIdle()
        val file = File("build/screens/$name.png").apply { parentFile!!.mkdirs() }
        file.outputStream().use {
            screen.onRoot().captureToImage().asAndroidBitmap().compress(Bitmap.CompressFormat.PNG, 100, it)
        }
    }

    private fun at(square: String, width: Int): Offset {
        val inset = width * 5f / 447f
        val cell = (width - 2 * inset) / 8
        val number = parseSquare(square)
        return Offset(inset + (fileOf(number) + 0.5f) * cell, inset + (7.5f - rankOf(number)) * cell)
    }

    private fun tap(square: String) {
        screen.onNodeWithTag("board").performTouchInput { down(at(square, width)); up() }
        screen.waitForIdle()
    }

    private fun drag(from: String, to: String, pictureWhileHeld: String? = null) {
        screen.onNodeWithTag("board").performTouchInput {
            val (a, b) = at(from, width) to at(to, width)
            down(a)
            for (step in 1..8) moveTo(a + (b - a) * (step / 8f))
        }
        pictureWhileHeld?.let(::picture)
        screen.onNodeWithTag("board").performTouchInput { up() }
        screen.waitForIdle()
    }

    private fun press(label: String) {
        val button = screen.onNodeWithText(label)
        try {
            button.performScrollTo()
        } catch (_: AssertionError) { // not inside anything that scrolls
        }
        button.performClick()
        screen.waitForIdle()
    }

    private fun waitUntil(what: String, condition: (GameView) -> Boolean) {
        waitFor(what) { game.update(); condition(game.view) }
        screen.waitForIdle()
    }

    @Test
    fun movingByTappingAndDragging() {
        open(Settings(opponent = Opponent.SAME_PHONE))
        tap("e2")
        picture("game_selected")
        tap("e4")
        assertEquals(listOf("e4"), game.view.sans)
        drag("g8", "f6", "game_dragging")
        assertEquals(listOf("e4", "Nf6"), game.view.sans)
        drag("e4", "e7") // not allowed
        tap("a1"); tap("a5")
        assertEquals(2, game.view.sans.size)
        screen.onNodeWithContentDescription("Back one move").performScrollTo().performClick()
        assertEquals(1, game.view.ply)
        picture("game_looking_back")
        tap("h3")
        assertEquals(2, game.view.ply)
    }

    @Test
    fun drawingArrowsAndRedSquares() {
        open(Settings(opponent = Opponent.SAME_PHONE))
        press("Draw")
        drag("g1", "f3", "draw_held") // nothing should show yet
        drag("d1", "h5")
        tap("e4")
        picture("draw")
        assertEquals(0, game.view.sans.size)
        press("Drawing: on")
        tap("e2")
        picture("draw_cleared")
    }

    @Test
    fun promoting() {
        open(Settings(opponent = Opponent.SAME_PHONE))
        val line = line(start = Position.fromFen("8/4P3/8/8/8/2k5/8/4K3 w - - 0 1"))
        app.restoreGame(
            """{"opponent":"SAME_PHONE","white":true,"black":true,"fen":"${line.start.fen}","chess960":false,"moves":[]}""",
        )
        screen.waitForIdle()
        tap("e7"); tap("e8")
        picture("promotion")
        screen.onNodeWithContentDescription("White knight").performClick()
        assertEquals(listOf("e8=N"), game.view.sans)
    }

    @Test
    fun hintAndEvaluationInDarkMode() {
        open(Settings(level = "Maximum", thinkTime = 100, showEval = true, dark = true))
        press("Hint")
        waitUntil("hints") { it.hints.size == 3 }
        picture("game_dark_hint")
        press("Menu") // nothing played yet, so no question
        assertSame(MenuScreen, app.screen)
    }

    @Test
    fun teachingScreen() {
        open(Settings(opponent = Opponent.TEACHING, level = "Maximum", thinkTime = 100))
        press("Black: Stockfish")
        for (move in "e2e4 e7e5 f1c4 b8c6 d1h5 g8f6".split(" ")) drag(move.take(2), move.drop(2))
        waitUntil("every label") { it.teaching!!.labels.size == 6 && it.hints.size == 3 }
        assertEquals(Label.BLUNDER, game.view.teaching!!.labels[5])
        picture("teaching")
        screen.onNodeWithText("Dark mode").performScrollTo().performClick()
        picture("teaching_scrolled")
    }

    @Test
    fun settingUp() {
        open(Settings(opponent = Opponent.TEACHING, level = "Maximum", thinkTime = 100))
        press("Set up board")
        picture("setup_start")
        press("Clear board")
        screen.onNodeWithText("Play from here").performScrollTo().assertIsNotEnabled()
        screen.onNodeWithContentDescription("White king").performScrollTo().performClick()
        tap("e1")
        screen.onNodeWithContentDescription("Black king").performScrollTo().performClick()
        tap("e8")
        screen.onNodeWithContentDescription("White queen").performScrollTo().performClick()
        tap("a4"); tap("b4"); tap("b4")
        drag("a4", "d4")
        press("Eraser")
        picture("setup")
        press("White to move")
        press("Play from here")
        assertNull(game.view.teaching!!.setup)
        assertEquals("4k3/8/8/8/3Q4/8/8/4K3 b - - 0 1", game.view.position.fen.let { if (game.view.sans.isEmpty()) it else game.session.line.start.fen })
    }

    @Test
    fun leavingAndResigningAsk() {
        open(Settings(opponent = Opponent.SAME_PHONE))
        drag("e2", "e4")
        press("Resign")
        picture("question")
        screen.onNodeWithText("Cancel").performClick()
        assertTrue(game.view.active)
        screen.runOnUiThread { screen.activity.onBackPressedDispatcher.onBackPressed() }
        screen.onNodeWithText("Leave this game?").assertIsDisplayed()
        screen.onNodeWithText("Leave").performClick()
        screen.waitForIdle()
        assertSame(MenuScreen, app.screen)
    }

    @Test
    fun importingAGame() {
        open(Settings(), start = false)
        press("Import a game")
        val clipboard = screen.activity.getSystemService(ClipboardManager::class.java)
        clipboard.setPrimaryClip(ClipData.newPlainText("", "nonsense"))
        press("Paste")
        picture("import_error")
        clipboard.setPrimaryClip(ClipData.newPlainText("", SAMPLE_PGN + "\n\n" + SAMPLE_PGN.replace("Ann", "Cat")))
        press("Paste")
        picture("import_list")
        press("Cat vs Bob")
        picture("import_reviewing")
        assertEquals(0, game.view.ply)
        waitUntil("every label") { it.teaching!!.labels.size == 7 }
        game.lookAt(6)
        picture("import_reviewed")
        assertEquals("Imported: Cat (White) vs Bob (Black)", game.view.names)
        game.returnToGame()
        press("Menu")
        press("Saved games")
        picture("saved")
        press("Delete")
        picture("saved_delete")
        press("Cancel")
        press("Cat vs Bob")
        assertTrue(app.screen is GameScreen)
        app.showMenu()
        app.showSaved()
        screen.waitForIdle()
        press("Delete")
        press("Delete it")
        assertEquals(0, (app.screen as SavedScreen).files.size)
    }

    @Test
    fun menuAndLanScreens() {
        open(Settings(), start = false)
        picture("menu")
        press("Play against")
        screen.onNodeWithText("LAN: join a game").performClick()
        screen.waitForIdle()
        assertEquals(Opponent.JOIN, app.settings.opponent)
        press("Appearance")
        picture("menu_lan_dark")
        press("Find games")
        picture("join")
        assertTrue(app.screen is JoinScreen)
        press("Cancel")
        assertSame(MenuScreen, app.screen)
    }

    @Test
    @Config(qualifiers = "w851dp-h393dp-land-420dpi")
    fun sideways() {
        open(Settings(opponent = Opponent.TEACHING, level = "Maximum", thinkTime = 100))
        drag("e2", "e4")
        waitUntil("the reply's label") { it.teaching!!.labels.size == 2 && it.hints.isNotEmpty() }
        picture("sideways")
        assertNotNull(game.view.badge)
    }

    @Test
    @Config(qualifiers = "w320dp-h568dp-320dpi")
    fun smallPhone() {
        open(Settings(opponent = Opponent.TEACHING, level = "Maximum", thinkTime = 100))
        waitUntil("top moves") { it.teaching!!.topMoves.size == 10 }
        picture("small")
    }

    @Test
    @Config(qualifiers = "w800dp-h1280dp-240dpi")
    fun tablet() {
        open(Settings(opponent = Opponent.SAME_PHONE))
        picture("tablet")
    }
}
