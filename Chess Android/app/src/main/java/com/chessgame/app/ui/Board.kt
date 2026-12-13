package com.chessgame.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.imageResource
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import com.chessgame.app.R
import com.chessgame.app.engine.Label
import com.chessgame.app.rules.Kind
import com.chessgame.app.rules.Move
import com.chessgame.app.rules.Piece
import com.chessgame.app.rules.Position
import com.chessgame.app.rules.fileOf
import com.chessgame.app.rules.isKnightMove
import com.chessgame.app.rules.rankOf
import com.chessgame.app.rules.sideName
import com.chessgame.app.rules.square
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.sin

private const val BORDER = 5f / 447f  // width of the black frame inside chess_board.png

private val LAST_MOVE = Color(246, 214, 74, 120)
private val SELECTED = Color(98, 160, 70, 150)
private val CHECK = Color(220, 50, 50, 150)
private val TARGET = Color(60, 120, 40, 150)
private val HINTS = listOf(Color(40, 110, 200, 210), Color(40, 110, 200, 130), Color(40, 110, 200, 80))
private val MARKED = Color(235, 70, 60, 170)
private val ARROW = Color(255, 160, 0, 200)
private val BOARD_DIM = Color(190, 192, 198)  // multiplied into the board in dark mode

private val PIECE_PICTURES = mapOf(
    'P' to R.drawable.white_pawn, 'N' to R.drawable.white_knight, 'B' to R.drawable.white_bishop,
    'R' to R.drawable.white_rook, 'Q' to R.drawable.white_queen, 'K' to R.drawable.white_king,
    'p' to R.drawable.black_pawn, 'n' to R.drawable.black_knight, 'b' to R.drawable.black_bishop,
    'r' to R.drawable.black_rook, 'q' to R.drawable.black_queen, 'k' to R.drawable.black_king,
)

@Composable
fun pieceImage(piece: Piece) = ImageBitmap.imageResource(PIECE_PICTURES.getValue(piece.symbol))

/** What a touch on the board does. */
sealed interface BoardMode {
    class Play(val canMove: Boolean, val viewing: Boolean, val move: (Move) -> Unit, val returnToGame: () -> Unit) : BoardMode

    /** Dragging draws an arrow and tapping turns a square red, like right-clicking in the Chess App. */
    data object Draw : BoardMode

    class Setup(val tap: (Int) -> Unit, val drag: (from: Int, to: Int?) -> Unit) : BoardMode
}

/** Half-made moves and drawn marks. Forgotten when the position changes. */
private class Touches {
    var selected by mutableStateOf<Int?>(null)
    var dragFrom by mutableStateOf<Int?>(null)
    var dragAt by mutableStateOf(Offset.Zero)
    var promoting by mutableStateOf(emptyList<Move>())
    var arrows by mutableStateOf(emptyList<Pair<Int, Int>>())
    var marked by mutableStateOf(emptySet<Int>())
}

private class Geometry(val size: Float, val flipped: Boolean) {
    val inset = size * BORDER
    val cell = (size - 2 * inset) / 8

    fun topLeft(square: Int): Offset {
        val column = if (flipped) 7 - fileOf(square) else fileOf(square)
        val row = if (flipped) rankOf(square) else 7 - rankOf(square)
        return Offset(inset + column * cell, inset + row * cell)
    }

    fun center(square: Int) = topLeft(square) + Offset(cell / 2, cell / 2)

    fun squareAt(at: Offset): Int? {
        val column = floor((at.x - inset) / cell).toInt()
        val row = floor((at.y - inset) / cell).toInt()
        if (column !in 0..7 || row !in 0..7) return null
        return if (flipped) square(7 - column, row) else square(column, 7 - row)
    }
}

@Composable
fun Board(
    position: Position,
    mode: BoardMode,
    modifier: Modifier = Modifier,
    flipped: Boolean = false,
    dark: Boolean = false,
    lastMove: Move? = null,
    hints: List<Move> = emptyList(),
    badge: Pair<Int, Label>? = null,
) {
    // In setup the pieces change under the finger, so marks and drags are kept apart from them.
    val touches = remember(if (mode is BoardMode.Setup) "setup" else position) { Touches() }
    val currentMode by rememberUpdatedState(mode)
    val boardImage = ImageBitmap.imageResource(R.drawable.chess_board)
    val images = PIECE_PICTURES.mapValues { ImageBitmap.imageResource(it.value) }
    val measurer = rememberTextMeasurer()

    fun targets(from: Int?): Map<Int, List<Move>> {
        val play = currentMode as? BoardMode.Play
        if (from == null || play?.canMove != true) return emptyMap()
        return position.legalMoves.filter { it.from == from }.groupBy { it.to }
    }

    fun tryMove(to: Int): Boolean {
        val moves = targets(touches.selected)[to] ?: return false
        if (moves.size > 1) touches.promoting = moves
        else (currentMode as? BoardMode.Play)?.move?.invoke(moves[0])
        touches.selected = null
        return true
    }

    BoxWithConstraints(modifier.aspectRatio(1f)) {
        val geometry = Geometry(constraints.maxWidth.toFloat(), flipped)
        Canvas(
            Modifier.fillMaxSize().testTag("board").pointerInput(touches, geometry.size, flipped) {
                awaitEachGesture {
                    val down = awaitFirstDown()
                    down.consume()
                    val start = geometry.squareAt(down.position)
                    val modeNow = currentMode
                    val piece = start?.let { if (modeNow is BoardMode.Setup) null else position[it] }
                    var wasSelected = false
                    var isTarget = false
                    if (modeNow is BoardMode.Play) {
                        touches.arrows = emptyList()
                        touches.marked = emptySet()
                        isTarget = start != null && start in targets(touches.selected)
                        if (!isTarget) {
                            wasSelected = start != null && start == touches.selected
                            touches.selected = start?.takeIf { modeNow.canMove && piece?.white == position.whiteToMove }
                        }
                    }
                    // Follow the finger until it is lifted; null means the gesture was taken away.
                    var at = down.position
                    var dragged = false
                    var finished = false
                    try {
                        while (true) {
                            val change = awaitPointerEvent().changes.firstOrNull { it.id == down.id } ?: break
                            at = change.position
                            if (!dragged && (at - down.position).getDistance() > viewConfiguration.touchSlop) {
                                dragged = true
                                // Picks up a rook the king could castle onto, rather than castling.
                                if (modeNow is BoardMode.Play && isTarget && piece?.white == position.whiteToMove)
                                    touches.selected = start
                                val lifts = modeNow is BoardMode.Setup || start != null && touches.selected == start
                                if (lifts) touches.dragFrom = start
                            }
                            touches.dragAt = at
                            change.consume()
                            if (!change.pressed) {
                                finished = true
                                break
                            }
                        }
                    } finally {
                        touches.dragFrom = null
                    }
                    if (!finished || start == null) return@awaitEachGesture
                    val end = geometry.squareAt(at)
                    when (modeNow) {
                        is BoardMode.Play -> when {
                            modeNow.viewing -> if (!dragged) modeNow.returnToGame()
                            dragged -> if (touches.selected == start && end != null && end != start) tryMove(end)
                            isTarget -> tryMove(start)
                            wasSelected -> touches.selected = null
                        }
                        is BoardMode.Draw -> when {
                            end == null -> {}
                            end != start -> { // the arrow appears only now; drawing it again removes it
                                val arrow = start to end
                                touches.arrows = if (arrow in touches.arrows) touches.arrows - arrow else touches.arrows + arrow
                            }
                            !dragged -> touches.marked =
                                if (start in touches.marked) touches.marked - start else touches.marked + start
                        }
                        is BoardMode.Setup -> if (!dragged) modeNow.tap(start) else if (end != start) modeNow.drag(start, end)
                    }
                }
            }
        ) {
            val tint = if (dark) ColorFilter.tint(BOARD_DIM, BlendMode.Modulate) else null
            drawImage(boardImage, dstSize = IntSize(size.width.toInt(), size.height.toInt()), colorFilter = tint)
            fun fill(square: Int, color: Color) =
                drawRect(color, geometry.topLeft(square), Size(geometry.cell, geometry.cell))
            lastMove?.let { fill(it.from, LAST_MOVE); fill(it.to, LAST_MOVE) }
            if (mode !is BoardMode.Setup && position.isCheck) position.king(position.whiteToMove)?.let { fill(it, CHECK) }
            touches.selected?.let { fill(it, SELECTED) }
            touches.marked.forEach { fill(it, MARKED) }
            drawCoordinates(geometry, measurer)
            for ((square, piece) in position.pieces)
                if (square != touches.dragFrom) drawPiece(images.getValue(piece.symbol), geometry.center(square), geometry.cell)
            for (square in targets(touches.selected).keys) {
                val center = geometry.center(square)
                if (position[square] == null) drawCircle(TARGET, geometry.cell * 0.15f, center)
                else drawCircle(TARGET, geometry.cell * 0.43f, center, style = Stroke(geometry.cell * 0.07f))
            }
            hints.zip(HINTS).reversed().forEach { (move, color) -> drawArrow(geometry, move.from, move.to, color) }
            touches.arrows.forEach { (from, to) -> drawArrow(geometry, from, to, ARROW) }
            badge?.let { (square, label) ->
                val radius = geometry.cell * 0.19f
                val corner = geometry.topLeft(square) + Offset(geometry.cell - radius * 0.6f, radius * 0.6f)
                // Kept inside the board, so the edge doesn't cut it off.
                val edge = size.width - radius
                drawBadge(label, Offset(corner.x.coerceIn(radius, edge), corner.y.coerceIn(radius, edge)), radius, measurer)
            }
            touches.dragFrom?.let { from ->
                // Bigger and above the finger, so it can be seen.
                val piece = position[from] ?: return@let
                geometry.squareAt(touches.dragAt)?.let { fill(it, SELECTED) }
                drawPiece(images.getValue(piece.symbol), touches.dragAt - Offset(0f, geometry.cell * 0.6f), geometry.cell * 1.5f)
            }
        }
        if (touches.promoting.isNotEmpty()) Promotion(position, touches.promoting) { chosen ->
            touches.promoting = emptyList()
            chosen?.let { (currentMode as? BoardMode.Play)?.move?.invoke(it) }
        }
    }
}

@Composable
private fun Promotion(position: Position, moves: List<Move>, choose: (Move?) -> Unit) {
    Box(
        Modifier.fillMaxSize().background(Color(0x78000000)).clickable { choose(null) },
        contentAlignment = Alignment.Center,
    ) {
        Row(
            Modifier.background(Color(0xFFEBEBEB), RoundedCornerShape(10.dp)).padding(6.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            for (kind in listOf(Kind.QUEEN, Kind.ROOK, Kind.BISHOP, Kind.KNIGHT)) {
                val move = moves.first { it.promotion == kind }
                PiecePicture(Piece(kind, position.whiteToMove), Modifier.size(64.dp).clickable { choose(move) })
            }
        }
    }
}

@Composable
fun PiecePicture(piece: Piece, modifier: Modifier = Modifier) {
    Image(
        pieceImage(piece), "${sideName(piece.white)} ${piece.kind.name.lowercase()}", modifier,
        filterQuality = FilterQuality.Medium,
    )
}

private fun DrawScope.drawPiece(image: ImageBitmap, center: Offset, size: Float) {
    val corner = center - Offset(size / 2, size / 2)
    drawImage(
        image, dstOffset = IntOffset(corner.x.toInt(), corner.y.toInt()), dstSize = IntSize(size.toInt(), size.toInt()),
        filterQuality = FilterQuality.Medium,
    )
}

private fun DrawScope.drawCoordinates(geometry: Geometry, measurer: TextMeasurer) {
    val style = TextStyle(Color(0xFF4A4D52), (geometry.cell * 0.2f).toSp(), FontWeight.Bold)
    val gap = geometry.cell * 0.05f
    for (i in 0..7) {
        val rank = measurer.measure("${i + 1}", style)
        drawText(rank, topLeft = geometry.topLeft(square(if (geometry.flipped) 7 else 0, i)) + Offset(gap, 0f))
        val file = measurer.measure("${'a' + i}", style)
        val corner = geometry.topLeft(square(i, if (geometry.flipped) 7 else 0))
        drawText(file, topLeft = corner +
            Offset(geometry.cell - file.size.width - gap, geometry.cell - file.size.height))
    }
}

/** A straight arrow, or an L for a knight's move (the long leg first). */
private fun DrawScope.drawArrow(geometry: Geometry, from: Int, to: Int, color: Color) {
    val start = geometry.center(from)
    val end = geometry.center(to)
    val shaft = geometry.cell * 0.09f
    val head = geometry.cell * 0.22f
    val path = mutableListOf(start, end)
    if (isKnightMove(from, to)) {
        val way = end - start
        path.add(1, if (abs(way.x) > abs(way.y)) Offset(end.x, start.y) else Offset(start.x, end.y))
    }
    fun unit(a: Offset, b: Offset) = (b - a) / (b - a).getDistance()
    fun side(way: Offset) = Offset(-way.y, way.x)
    val legs = path.zipWithNext(::unit)
    val along = legs.last()
    val neck = end - along * (geometry.cell * 0.36f)
    // One side of the outline; the other is its mirror image around the path.
    val outline = mutableListOf(start to side(legs.first()) * shaft)
    if (legs.size == 2) outline += path[1] to (side(legs[0]) + side(legs[1])) * shaft
    outline += neck to side(along) * shaft
    outline += neck to side(along) * head
    val points = outline.map { it.first + it.second } + end + outline.reversed().map { it.first - it.second }
    drawPath(Path().apply {
        moveTo(points[0].x, points[0].y)
        points.drop(1).forEach { lineTo(it.x, it.y) }
        close()
    }, color)
}

/** A review label's round badge, e.g. "??" for a blunder or a star for the best move. */
fun DrawScope.drawBadge(label: Label, center: Offset, radius: Float, measurer: TextMeasurer) {
    drawCircle(Color(label.color), radius, center)
    drawCircle(Color.White, radius * 0.94f, center, style = Stroke(radius * 0.12f))
    fun at(x: Double, y: Double) = center + Offset((x * radius).toFloat(), (y * radius).toFloat())
    when (label.symbol) {
        "star" -> drawPath(Path().apply {
            for (i in 0..9) {
                val reach = if (i % 2 == 0) 0.62 else 0.26
                val angle = PI * (i * 36 - 90) / 180
                val point = at(reach * cos(angle), reach * sin(angle))
                if (i == 0) moveTo(point.x, point.y) else lineTo(point.x, point.y)
            }
            close()
        }, Color.White)
        "check" -> drawPath(Path().apply {
            listOf(at(-0.45, 0.02), at(-0.12, 0.35), at(0.48, -0.35)).forEachIndexed { i, point ->
                if (i == 0) moveTo(point.x, point.y) else lineTo(point.x, point.y)
            }
        }, Color.White, style = Stroke(radius * 0.25f, cap = StrokeCap.Round, join = StrokeJoin.Round))
        else -> {
            val text = measurer.measure(label.symbol, TextStyle(Color.White, (radius * 1.1f).toSp(), FontWeight.Bold))
            drawText(text, topLeft = center - Offset(text.size.width / 2f, text.size.height / 2f))
        }
    }
}

@Composable
fun Badge(label: Label, modifier: Modifier = Modifier) {
    val measurer = rememberTextMeasurer()
    Canvas(modifier.size(18.dp)) { drawBadge(label, center, size.minDimension / 2, measurer) }
}
