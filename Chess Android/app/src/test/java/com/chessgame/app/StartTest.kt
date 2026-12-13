package com.chessgame.app

import android.os.Bundle
import androidx.activity.viewModels
import com.chessgame.app.rules.Move
import org.junit.Assert.assertEquals
import org.junit.Assert.assertSame
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** The real app starting, being turned sideways, and being closed by Android. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class StartTest {
    private val MainActivity.app get() = viewModels<AppHolder>().value.app
    private val MainActivity.sans get() = (app.screen as GameScreen).controller.view.sans

    @Test
    fun gamesSurviveTurningAndClosing() {
        val first = Robolectric.buildActivity(MainActivity::class.java).setup()
        val app = first.get().app
        assertSame(MenuScreen, app.screen)
        app.change(app.settings.copy(opponent = Opponent.SAME_PHONE, dark = true))
        app.startGame()
        (app.screen as GameScreen).controller.move(Move.parse("e2e4"))
        first.recreate()
        assertEquals(listOf("e4"), first.get().sans)

        val saved = Bundle()
        first.pause().stop().saveInstanceState(saved).destroy()
        val later = Robolectric.buildActivity(MainActivity::class.java).setup(saved)
        assertEquals(listOf("e4"), later.get().sans)
        assertEquals(true, later.get().app.settings.dark)
        later.get().app.change(later.get().app.settings.copy(opponent = Opponent.HOST))
        later.get().app.startGame() // takes the Wi-Fi lock
        later.pause().stop().destroy()
    }
}
