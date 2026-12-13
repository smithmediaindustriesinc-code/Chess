package com.chessgame.app.ui

import android.content.ClipboardManager
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.chessgame.app.HostScreen
import com.chessgame.app.ImportProblem
import com.chessgame.app.ImportScreen
import com.chessgame.app.JoinScreen
import com.chessgame.app.MAX_NAME
import com.chessgame.app.Opponent
import com.chessgame.app.SavedGame
import com.chessgame.app.SavedScreen
import com.chessgame.app.Settings
import com.chessgame.app.readText
import com.chessgame.app.engine.Level
import com.chessgame.app.rules.Piece
import com.chessgame.app.rules.Kind
import java.io.IOException

@Composable
private fun Page(content: @Composable ColumnScope.() -> Unit) {
    Box(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), Alignment.TopCenter) {
        Column(
            Modifier.widthIn(max = 560.dp).fillMaxWidth().padding(16.dp), Arrangement.spacedBy(10.dp),
            Alignment.CenterHorizontally, content,
        )
    }
}

@Composable
private fun Muted(text: String) = Text(
    text, Modifier.fillMaxWidth(), MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 14.sp, textAlign = TextAlign.Center,
)

/** One setting: its name, and the current choice, which opens a list when tapped. */
@Composable
private fun <T> Choice(label: String, chosen: T, choices: List<T>, show: (T) -> String, choose: (T) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        Row(
            Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).background(MaterialTheme.colorScheme.surface)
                .border(1.dp, MaterialTheme.colorScheme.outline, RoundedCornerShape(8.dp))
                .clickable { if (choices.size == 2) choose(choices.first { it != chosen }) else open = true }
                .height(50.dp).padding(horizontal = 14.dp),
            Arrangement.SpaceBetween, Alignment.CenterVertically,
        ) {
            Text(label, fontSize = 16.sp)
            Text(show(chosen), fontSize = 16.sp, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary)
        }
        Box(Modifier.align(Alignment.BottomEnd)) {
            DropdownMenu(open, { open = false }) {
                for (choice in choices) DropdownMenuItem(
                    { Text(show(choice), fontWeight = if (choice == chosen) FontWeight.Bold else FontWeight.Normal) },
                    { open = false; choose(choice) },
                )
            }
        }
    }
}

@Composable
private fun OnOff(label: String, on: Boolean, change: (Boolean) -> Unit) =
    Choice(label, on, listOf(false, true), { if (it) "On" else "Off" }, change)

private fun seconds(milliseconds: Int) = when (milliseconds) {
    1000 -> "1 second"
    else -> "${if (milliseconds % 1000 == 0) "${milliseconds / 1000}" else "${milliseconds / 1000.0}"} seconds"
}

private fun note(settings: Settings): String = when (settings.opponent) {
    Opponent.TEACHING -> "Set up any position, hand either side to Stockfish, and see every move reviewed."
    Opponent.SAME_PHONE -> "Two people take turns on this phone."
    Opponent.HOST -> "Someone on your Wi-Fi joins you, from a phone or the PC app. Hints and evaluation are off."
    Opponent.JOIN -> "The host picks the colors. Hints and evaluation are off."
    Opponent.STOCKFISH -> settings.levelInfo.let { level ->
        when {
            level.randomChance > 0 ->
                "Stockfish's weakest setting, with ${Math.round(level.randomChance * 100)}% random moves."
            level.elo != null -> "Aims for an Elo rating of about ${level.elo}."
            else -> "Stockfish at full strength."
        }
    }
}

@Composable
fun MenuLayout(settings: Settings, change: (Settings) -> Unit, start: () -> Unit, import: () -> Unit, saved: () -> Unit) = Page {
    val opponent = settings.opponent
    val engine = opponent == Opponent.STOCKFISH || opponent == Opponent.TEACHING
    val lan = opponent == Opponent.HOST || opponent == Opponent.JOIN
    Row(verticalAlignment = Alignment.CenterVertically) {
        PiecePicture(Piece(Kind.KNIGHT, true), Modifier.size(52.dp))
        Text("Chess", fontSize = 38.sp, fontWeight = FontWeight.Bold)
    }
    Choice("Play against", opponent, Opponent.entries, { it.label }) { change(settings.copy(opponent = it)) }
    if (lan) OutlinedTextField(
        settings.playerName, { change(settings.copy(playerName = it.filter { c -> !c.isISOControl() }.take(MAX_NAME))) },
        Modifier.fillMaxWidth(), label = { Text("Your name") }, singleLine = true,
        keyboardOptions = KeyboardOptions(KeyboardCapitalization.Words, imeAction = ImeAction.Done),
    )
    if (engine || opponent == Opponent.HOST)
        Choice("Your color", settings.color, Settings.COLORS, { it }) { change(settings.copy(color = it)) }
    if (engine) {
        Choice("Difficulty", settings.level, Level.ALL.map { it.name }, { it }) { change(settings.copy(level = it)) }
        Choice("Thinking time", settings.thinkTime, Settings.THINK_TIMES, ::seconds) { change(settings.copy(thinkTime = it)) }
        Choice("CPU threads", settings.threads, Settings.THREADS, { "$it" }) { change(settings.copy(threads = it)) }
        Choice("Engine memory", settings.hashMb, Settings.HASHES, { "$it MB" }) { change(settings.copy(hashMb = it)) }
    }
    if (opponent == Opponent.STOCKFISH || opponent == Opponent.SAME_PHONE)
        OnOff("Evaluation bar", settings.showEval) { change(settings.copy(showEval = it)) }
    if (opponent != Opponent.TEACHING && opponent != Opponent.JOIN)
        OnOff("Chess960", settings.chess960) { change(settings.copy(chess960 = it)) }
    Choice("Appearance", settings.dark, listOf(false, true), { if (it) "Dark" else "Light" }) { change(settings.copy(dark = it)) }
    Muted(note(settings))
    val label = when (opponent) {
        Opponent.HOST -> "Host game"
        Opponent.JOIN -> "Find games"
        else -> "Start game"
    }
    ChessButton(label, start, Modifier.fillMaxWidth(), strong = true)
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        ChessButton("Import a game", import, Modifier.weight(1f))
        ChessButton("Saved games", saved, Modifier.weight(1f))
    }
}

/** One game in a list: who played, and a line about it. */
@Composable
private fun GameRow(title: String, summary: String, open: () -> Unit, delete: (() -> Unit)? = null) {
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).background(MaterialTheme.colorScheme.surface)
            .border(1.dp, MaterialTheme.colorScheme.outline, RoundedCornerShape(8.dp))
            .clickable(onClick = open).padding(start = 14.dp, top = 8.dp, bottom = 8.dp, end = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(title, fontSize = 16.sp, fontWeight = FontWeight.Bold)
            Text(summary, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        if (delete != null) TextButton(delete) { Text("Delete") }
    }
}

@Composable
fun SavedLayout(screen: SavedScreen, leave: () -> Unit) {
    BackHandler(onBack = leave)
    var deleting by remember { mutableStateOf<SavedGame?>(null) }
    Box(Modifier.fillMaxSize(), Alignment.TopCenter) {
        LazyColumn(Modifier.widthIn(max = 560.dp), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            item {
                Text("Saved games", Modifier.fillMaxWidth(), fontSize = 24.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
            }
            item {
                Muted(if (screen.files.isEmpty()) "Every game you play or import is saved here." else "Tap a game to review it.")
                screen.error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            }
            items(screen.files, { it.name }) { file ->
                val game = remember(file) { screen.describe(file) }
                GameRow(game.title, game.summary, { screen.open(file) }) { deleting = game }
            }
            item { ChessButton("Back", leave, Modifier.fillMaxWidth()) }
        }
    }
    deleting?.let { game ->
        AlertDialog(
            onDismissRequest = { deleting = null },
            title = { Text("Delete this game?") },
            text = { Text("${game.title}\n${game.summary}") },
            confirmButton = { TextButton({ deleting = null; screen.delete(game.file) }) { Text("Delete it") } },
            dismissButton = { TextButton({ deleting = null }) { Text("Cancel") } },
        )
    }
}

@Composable
fun ImportLayout(screen: ImportScreen, leave: () -> Unit) = Page {
    BackHandler(onBack = leave)
    val context = LocalContext.current
    val openFile = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { file ->
        if (file != null) try {
            screen.load(context.contentResolver.openInputStream(file)?.use(::readText).orEmpty())
        } catch (problem: ImportProblem) {
            screen.fail(problem.message.orEmpty())
        } catch (_: IOException) {
            screen.fail("That file can't be opened.")
        } catch (_: SecurityException) {
            screen.fail("That file can't be opened.")
        }
    }
    Text("Import a game", Modifier.padding(top = 24.dp), fontSize = 24.sp, fontWeight = FontWeight.Bold)
    Muted("Copy a game's PGN (in most chess apps: Share, then Copy PGN) and press Paste, or open a .pgn file. " +
        "Stockfish then reviews every move of both players.")
    ChessButton("Paste", {
        val clip = context.getSystemService(ClipboardManager::class.java)?.primaryClip
        screen.load(if (clip == null || clip.itemCount == 0) "" else clip.getItemAt(0).coerceToText(context).toString())
    }, Modifier.fillMaxWidth(), strong = true)
    ChessButton("Open a file", { openFile.launch(arrayOf("*/*")) }, Modifier.fillMaxWidth())
    screen.error?.let { Text(it, color = MaterialTheme.colorScheme.error, textAlign = TextAlign.Center) }
    if (screen.games.isNotEmpty()) Muted("Pick a game.")
    for (game in screen.games) GameRow(game.title, game.summary, { screen.pick(game) })
    ChessButton("Cancel", leave, Modifier.fillMaxWidth())
}

@Composable
fun HostLayout(screen: HostScreen, leave: () -> Unit) = Page {
    BackHandler(onBack = leave)
    val error = screen.error
    Text(
        error ?: "Waiting for someone to join...", Modifier.padding(top = 80.dp), fontSize = 24.sp,
        fontWeight = FontWeight.Bold, textAlign = TextAlign.Center,
        color = if (error == null) MaterialTheme.colorScheme.onBackground else MaterialTheme.colorScheme.error,
    )
    if (error == null) {
        Muted("On the other phone or computer, choose \"LAN: join a game\". Both must be on the same Wi-Fi.")
        Text("Your address: ${screen.addresses.joinToString(" or ").ifEmpty { "unknown (is Wi-Fi on?)" }}",
            fontSize = 17.sp, textAlign = TextAlign.Center)
        Muted("Keep this screen open while you wait.")
    }
    ChessButton("Cancel", leave, Modifier.fillMaxWidth())
}

@Composable
fun JoinLayout(screen: JoinScreen, leave: () -> Unit) = Page {
    BackHandler(onBack = leave)
    var address by rememberSaveable { mutableStateOf("") }
    Text("Games on your network", Modifier.padding(top = 24.dp), fontSize = 24.sp, fontWeight = FontWeight.Bold)
    if (screen.games.isEmpty()) Muted("Searching... Both devices must be on the same Wi-Fi.")
    for (game in screen.games) ChessButton(
        "${game.name} (${game.address})", { screen.join(game.address, game.port) }, Modifier.fillMaxWidth(),
        !screen.connecting, strong = true,
    )
    Muted("Not listed? Type the address shown on the host's screen.")
    OutlinedTextField(
        address, { address = it.take(60) }, Modifier.fillMaxWidth(), label = { Text("Address, e.g. 192.168.1.20") },
        singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go),
        keyboardActions = KeyboardActions(onGo = { screen.join(address) }),
    )
    ChessButton("Connect", { screen.join(address) }, Modifier.fillMaxWidth(), address.isNotBlank() && !screen.connecting)
    screen.message?.let {
        Text(it, textAlign = TextAlign.Center,
            color = if (screen.connecting) MaterialTheme.colorScheme.onBackground else MaterialTheme.colorScheme.error)
    }
    ChessButton("Cancel", leave, Modifier.fillMaxWidth())
}
