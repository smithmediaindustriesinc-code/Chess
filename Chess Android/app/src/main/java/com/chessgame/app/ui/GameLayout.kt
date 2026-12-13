package com.chessgame.app.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.keepScreenOn
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.min
import androidx.compose.ui.unit.sp
import com.chessgame.app.GameController
import com.chessgame.app.GameView
import com.chessgame.app.TeachingView
import com.chessgame.app.engine.Label
import com.chessgame.app.rules.Kind
import com.chessgame.app.rules.Piece
import com.chessgame.app.rules.Position
import com.chessgame.app.rules.sideName

private data class Question(val title: String, val yes: String, val action: () -> Unit)

/** The screen during a game. Upright: the board with everything below it. Sideways: side by side. */
@Composable
fun GameLayout(game: GameController, dark: Boolean, switchTheme: () -> Unit, leave: () -> Unit) {
    val view = game.view
    var question by remember { mutableStateOf<Question?>(null) }
    var drawing by rememberSaveable { mutableStateOf(false) }
    val askToLeave = {
        if (view.askBeforeLeaving) question = Question("Leave this game?", "Leave", leave) else leave()
    }
    val setup = view.teaching?.setup
    BackHandler { if (setup != null) game.cancelSetup() else askToLeave() }

    BoxWithConstraints(if (view.remote) Modifier.fillMaxSize().keepScreenOn() else Modifier.fillMaxSize()) {
        val sideways = maxWidth > maxHeight
        // Upright on a short or square screen, leave room under the board for the buttons.
        val boardSize = if (sideways) min(maxHeight - 16.dp, maxWidth * 0.6f) else min(maxWidth, maxHeight * 0.62f)
        if (setup != null) SetupLayout(game, view.teaching, setup, view.flipped, dark, sideways, boardSize)
        else {
            val mode = if (drawing) BoardMode.Draw
            else BoardMode.Play(view.canMove, view.viewing, game::move, game::returnToGame)
            val buttons = buttons(game, view, dark, drawing, { drawing = !drawing }, switchTheme, askToLeave) {
                question = Question("Resign this game?", "Resign", game::resign)
            }
            Arranged(sideways, boardSize, top = { Header(view) }, board = {
                Board(view.position, mode, Modifier.size(boardSize), view.flipped, dark, view.lastMove, view.hints, view.badge)
            }) {
                MoveStrip(view, game::lookAt)
                StepButtons(game, view)
                view.note?.let { Text(it, color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Bold, fontSize = 14.sp) }
                view.teaching?.let { Review(it) }
                ButtonGrid(buttons)
                view.teaching?.let { Totals(it.labels, view.blackStarted) }
            }
        }
    }
    question?.let { asked ->
        AlertDialog(
            onDismissRequest = { question = null },
            title = { Text(asked.title) },
            confirmButton = { TextButton({ question = null; asked.action() }) { Text(asked.yes) } },
            dismissButton = { TextButton({ question = null }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun Arranged(
    sideways: Boolean, boardSize: Dp, top: @Composable () -> Unit, board: @Composable () -> Unit, panel: @Composable () -> Unit,
) {
    val spaced = Arrangement.spacedBy(8.dp)
    if (sideways) Row(Modifier.fillMaxSize().padding(8.dp), Arrangement.spacedBy(12.dp)) {
        Box(Modifier.width(boardSize).fillMaxHeight(), Alignment.Center) { board() }
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), spaced) { top(); panel() }
    } else Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.widthIn(max = 700.dp).padding(horizontal = 12.dp, vertical = 8.dp)) { top() }
        board()
        Column(
            Modifier.widthIn(max = 700.dp).weight(1f).verticalScroll(rememberScrollState())
                .padding(horizontal = 12.dp, vertical = 8.dp), spaced,
        ) { panel() }
    }
}

@Composable
private fun Header(view: GameView) {
    Column(Modifier.fillMaxWidth(), Arrangement.spacedBy(3.dp)) {
        Text(view.names, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(
            view.status, fontSize = 19.sp, fontWeight = FontWeight.Bold,
            color = if (view.statusIsProblem) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onBackground,
        )
        view.evaluationText?.let { text ->
            val best = view.evaluation?.lines?.firstOrNull()
            Row(Modifier.fillMaxWidth().height(14.dp).border(1.dp, MaterialTheme.colorScheme.onSurfaceVariant)) {
                val parts = if (best == null) listOf(1 to MaterialTheme.colorScheme.outline)
                else listOf(best.wins to Color.White, best.draws to Color(0xFFA0A3A8), best.losses to Color(0xFF141414))
                for ((share, color) in parts)
                    if (share > 0) Box(Modifier.weight(share.toFloat()).fillMaxHeight().background(color))
            }
            Text(text, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
        }
    }
}

/** The moves so far, in one line that slides sideways. Tapping one shows that position. */
@Composable
private fun MoveStrip(view: GameView, lookAt: (Int) -> Unit) {
    val list = rememberLazyListState()
    LaunchedEffect(view.ply, view.sans.size) { if (view.ply > 0) list.animateScrollToItem(maxOf(0, view.ply - 3)) }
    Box(
        Modifier.fillMaxWidth().height(44.dp).clip(RoundedCornerShape(8.dp)).background(MaterialTheme.colorScheme.surface)
            .border(1.dp, MaterialTheme.colorScheme.outline, RoundedCornerShape(8.dp)),
        Alignment.CenterStart,
    ) {
        if (view.sans.isEmpty()) Text(
            "No moves yet", Modifier.padding(start = 12.dp), MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 15.sp,
        )
        LazyRow(Modifier.fillMaxSize().testTag("moves"), list, verticalAlignment = Alignment.CenterVertically) {
            items(view.sans.size) { index ->
                val slot = index + if (view.blackStarted) 1 else 0
                val shown = index == view.ply - 1
                Row(
                    Modifier.fillMaxHeight().clickable { lookAt(index + 1) }.padding(horizontal = 5.dp),
                    Arrangement.spacedBy(4.dp), Alignment.CenterVertically,
                ) {
                    if (slot % 2 == 0 || index == 0) Text(
                        "${view.firstNumber + slot / 2}${if (slot % 2 == 0) "." else "..."}",
                        color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 15.sp,
                    )
                    view.teaching?.labels?.get(index)?.let { Badge(it) }
                    Text(
                        view.sans[index], fontSize = 16.sp, fontWeight = if (shown) FontWeight.Bold else FontWeight.Normal,
                        color = if (shown) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface,
                    )
                }
            }
        }
    }
}

/** Steps through the moves without undoing them, like the arrow keys in the Chess App. */
@Composable
private fun StepButtons(game: GameController, view: GameView) {
    val total = view.sans.size
    Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp)) {
        @Composable
        fun step(symbol: String, meaning: String, enabled: Boolean, action: () -> Unit) =
            ChessButton(symbol, action, Modifier.weight(1f).semantics { contentDescription = meaning }, enabled)
        step("|<", "First position", view.ply > 0) { game.lookAt(0) }
        step("<", "Back one move", view.ply > 0) { game.step(-1) }
        step(">", "Forward one move", view.ply < total) { game.step(1) }
        step(">|", "Latest position", view.ply < total) { game.returnToGame() }
    }
}

private class GridButton(val label: String, val enabled: Boolean = true, val strong: Boolean = false, val action: () -> Unit)

private fun buttons(
    game: GameController, view: GameView, dark: Boolean, drawing: Boolean, switchDrawing: () -> Unit,
    switchTheme: () -> Unit, leave: () -> Unit, resign: () -> Unit,
): List<GridButton> = buildList {
    val teaching = view.teaching
    if (teaching != null) {
        fun who(human: Boolean) = if (human) "You" else "Stockfish"
        add(GridButton("White: ${who(teaching.whiteIsHuman)}") { game.switchSide(true) })
        add(GridButton("Black: ${who(teaching.blackIsHuman)}") { game.switchSide(false) })
        add(GridButton("Set up board", action = game::startSetup))
        add(GridButton("Start position", action = game::startPosition))
        add(GridButton(if (teaching.arrows == 0) "Best arrows: off" else "Best arrows: ${teaching.arrows}", action = game::switchArrows))
    } else if (view.remote) {
        add(GridButton(view.drawOfferLabel.orEmpty(), view.canOfferDraw, view.drawOfferLabel == "Accept draw", game::offerDraw))
    } else add(GridButton("Hint", view.canHint, action = game::hint))
    if (!view.remote) add(GridButton("Undo", view.canUndo, action = game::undo))
    add(GridButton("Flip board", action = game::flip))
    add(GridButton(if (drawing) "Drawing: on" else "Draw", strong = drawing, action = switchDrawing))
    if (teaching == null) add(GridButton("Resign", view.active, action = resign))
    add(GridButton(if (dark) "Light mode" else "Dark mode", action = switchTheme))
    add(GridButton("Menu", action = leave))
}

@Composable
private fun ButtonGrid(buttons: List<GridButton>, columns: Int = 3) {
    for (row in buttons.chunked(columns)) Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp)) {
        for (button in row) ChessButton(button.label, button.action, Modifier.weight(1f), button.enabled, button.strong)
        repeat(columns - row.size) { Spacer(Modifier.weight(1f)) }
    }
}

@Composable
private fun Review(teaching: TeachingView) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    teaching.verdict?.let {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            teaching.verdictLabel?.let { label -> Badge(label) }
            Text(it, fontSize = 15.sp, fontWeight = FontWeight.Bold)
        }
    }
    Column(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).background(MaterialTheme.colorScheme.surface)
            .border(1.dp, MaterialTheme.colorScheme.outline, RoundedCornerShape(8.dp)).padding(horizontal = 10.dp, vertical = 6.dp),
    ) {
        Text("Stockfish's top moves", fontSize = 13.sp, color = muted, fontWeight = FontWeight.Bold)
        teaching.topMovesNote?.let { Text(it, fontSize = 15.sp, color = muted) }
        val half = (teaching.topMoves.size + 1) / 2
        Row(horizontalArrangement = Arrangement.spacedBy(20.dp)) {
            for (start in listOf(0, half)) Column(Modifier.weight(1f)) {
                for (i in start until minOf(start + half, teaching.topMoves.size)) Row {
                    Text("${i + 1}.", Modifier.width(26.dp), muted, fontSize = 14.sp)
                    Text(teaching.topMoves[i].first, Modifier.weight(1f), fontSize = 14.sp,
                        fontWeight = if (i == 0) FontWeight.Bold else FontWeight.Normal)
                    Text(teaching.topMoves[i].second, color = muted, fontSize = 14.sp)
                }
            }
        }
    }
}

/** How many of each label each side has. */
@Composable
private fun Totals(labels: Map<Int, Label>, blackStarted: Boolean) {
    if (labels.isEmpty()) return
    for (white in listOf(true, false)) {
        val own = labels.filterKeys { (it % 2 == 0) == (white != blackStarted) }.values
        Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(5.dp), Alignment.CenterVertically) {
            Text(sideName(white), Modifier.width(46.dp), MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 14.sp)
            for (label in Label.entries) {
                val count = own.count { it == label }
                if (count == 0) continue
                Badge(label)
                Text("$count", fontSize = 14.sp)
            }
        }
    }
}

// --- Setting up a position ---

@Composable
private fun SetupLayout(
    game: GameController, teaching: TeachingView, setup: Position, flipped: Boolean, dark: Boolean, sideways: Boolean, boardSize: Dp,
) {
    // Which piece a tap places. Null with `erasing` off means taps do nothing and pieces are only dragged.
    var held by remember { mutableStateOf<Piece?>(null) }
    var erasing by remember { mutableStateOf(false) }
    val mode = BoardMode.Setup(
        tap = { square ->
            if (erasing) game.place(square, null)
            else held?.let { game.place(square, if (setup[square] == it) null else it) }
        },
        drag = game::moveSetupPiece,
    )
    Arranged(sideways, boardSize, top = {
        Column(Modifier.fillMaxWidth()) {
            Text("Set up the position", fontSize = 19.sp, fontWeight = FontWeight.Bold)
            Text(
                teaching.setupProblem ?: "Ready to play.", fontSize = 14.sp,
                color = if (teaching.setupProblem == null) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.error,
            )
        }
    }, board = { Board(setup, mode, Modifier.size(boardSize), flipped, dark) }) {
        Text(
            "Drag pieces anywhere, or off the board to remove them. Pick a piece below, then tap squares to place it.",
            fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        for (white in listOf(true, false)) Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(6.dp)) {
            for (kind in Kind.entries.reversed()) {
                val piece = Piece(kind, white)
                val chosen = held == piece
                Box(
                    Modifier.weight(1f).height(48.dp).clip(RoundedCornerShape(8.dp))
                        .background(if (chosen) MaterialTheme.colorScheme.primary else Color(0xFFD5D8DC))
                        .clickable { held = if (chosen) null else piece; erasing = false },
                    Alignment.Center,
                ) { PiecePicture(piece, Modifier.size(40.dp)) }
            }
        }
        ButtonGrid(listOf(
            GridButton("Eraser", strong = erasing) { erasing = !erasing; held = null },
            GridButton("${sideName(setup.whiteToMove)} to move", action = game::switchSetupTurn),
            GridButton("Flip board", action = game::flip),
            GridButton("Clear board", action = game::clearSetup),
            GridButton("Start position", action = game::startPosition),
            GridButton("Cancel", action = game::cancelSetup),
        ))
        ChessButton("Play from here", game::finishSetup, Modifier.fillMaxWidth(), teaching.setupProblem == null, strong = true)
    }
}
