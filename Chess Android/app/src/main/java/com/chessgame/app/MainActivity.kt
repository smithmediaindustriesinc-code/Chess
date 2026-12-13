package com.chessgame.app

import android.app.Application
import android.content.Context
import android.graphics.Color
import android.net.wifi.WifiManager
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.core.content.edit
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import com.chessgame.app.ui.ChessTheme
import com.chessgame.app.ui.GameLayout
import com.chessgame.app.ui.HostLayout
import com.chessgame.app.ui.ImportLayout
import com.chessgame.app.ui.JoinLayout
import com.chessgame.app.ui.MenuLayout
import com.chessgame.app.ui.SavedLayout
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.io.File

/** Keeps the app's state while the phone is turned sideways. */
class AppHolder(application: Application) : AndroidViewModel(application) {
    private val stored = application.getSharedPreferences("settings", Context.MODE_PRIVATE)
    val app = AppModel(
        enginePath = File(application.applicationInfo.nativeLibraryDir, "libstockfish.so").path,
        read = { stored.getString(it, null) },
        write = { name, value -> stored.edit { putString(name, value) } },
        saved = SavedGames(File(application.filesDir, "saved games")),
    )

    // Phones ignore network-wide messages, like searches for games, unless an app holds this lock.
    private val searchLock = application.getSystemService(WifiManager::class.java)
        ?.createMulticastLock("chess")?.apply { setReferenceCounted(false) }

    fun listenForSearches(on: Boolean) {
        if (on) searchLock?.acquire() else searchLock?.release()
    }

    override fun onCleared() {
        app.showMenu() // closes the game and Stockfish
        listenForSearches(false)
    }
}

class MainActivity : ComponentActivity() {
    private val holder by viewModels<AppHolder>()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val app = holder.app
        if (app.screen === MenuScreen) savedInstanceState?.getString(SAVED_GAME)?.let(app::restoreGame)
        setContent {
            val dark = app.settings.dark
            LaunchedEffect(dark) {
                val bars = if (dark) SystemBarStyle.dark(Color.TRANSPARENT)
                else SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT)
                enableEdgeToEdge(bars, bars)
            }
            val meeting = app.screen is HostScreen || app.screen is JoinScreen
            LaunchedEffect(meeting) { holder.listenForSearches(meeting) }
            ChessApp(app)
        }
        // Nothing needs updating while the app can't be seen.
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                while (true) {
                    app.update()
                    delay(40)
                }
            }
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        holder.app.saveGame()?.let { outState.putString(SAVED_GAME, it) }
    }

    private companion object {
        const val SAVED_GAME = "game"
    }
}

@Composable
fun ChessApp(app: AppModel) {
    val dark = app.settings.dark
    ChessTheme(dark) {
        when (val screen = app.screen) {
            MenuScreen -> MenuLayout(app.settings, app::change, app::startGame, app::startImport, app::showSaved)
            is SavedScreen -> SavedLayout(screen, app::showMenu)
            is ImportScreen -> ImportLayout(screen, app::showMenu)
            is GameScreen -> GameLayout(
                screen.controller, dark, { app.change(app.settings.copy(dark = !app.settings.dark)) }, app::showMenu,
            )
            is HostScreen -> HostLayout(screen, app::showMenu)
            is JoinScreen -> JoinLayout(screen, app::showMenu)
        }
    }
}
