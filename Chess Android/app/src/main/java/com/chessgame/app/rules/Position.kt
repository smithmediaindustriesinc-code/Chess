package com.chessgame.app.rules

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

enum class Kind(val letter: Char, val value: Int) {
    PAWN('p', 1), KNIGHT('n', 3), BISHOP('b', 3), ROOK('r', 5), QUEEN('q', 9), KING('k', 0);

    companion object {
        fun of(letter: Char) = entries.firstOrNull { it.letter == letter.lowercaseChar() }
    }
}

data class Piece(val kind: Kind, val white: Boolean) {
    val symbol get() = if (white) kind.letter.uppercaseChar() else kind.letter
}

/** Squares are numbered 0 (a1) to 63 (h8). */
fun square(file: Int, rank: Int) = rank * 8 + file
fun fileOf(square: Int) = square and 7
fun rankOf(square: Int) = square shr 3
fun squareName(square: Int) = "${'a' + fileOf(square)}${rankOf(square) + 1}"
fun parseSquare(name: String): Int {
    require(name.length == 2 && name[0] in 'a'..'h' && name[1] in '1'..'8') { "bad square" }
    return square(name[0] - 'a', name[1] - '1')
}

fun sideName(white: Boolean) = if (white) "White" else "Black"

/** In Chess960, castling is written as the king moving onto its own rook. */
data class Move(val from: Int, val to: Int, val promotion: Kind? = null) {
    val uci get() = squareName(from) + squareName(to) + (promotion?.letter ?: "")

    companion object {
        fun parse(uci: String): Move {
            require(uci.length in 4..5) { "bad move" }
            val promotion = uci.getOrNull(4)?.let { requireNotNull(Kind.of(it)) }
            return Move(parseSquare(uci.substring(0, 2)), parseSquare(uci.substring(2, 4)), promotion)
        }
    }
}

private val KNIGHT_STEPS = listOf(1 to 2, 2 to 1, 2 to -1, 1 to -2, -1 to -2, -2 to -1, -2 to 1, -1 to 2)
private val ROOK_STEPS = listOf(1 to 0, -1 to 0, 0 to 1, 0 to -1)
private val BISHOP_STEPS = listOf(1 to 1, 1 to -1, -1 to 1, -1 to -1)
private val ALL_STEPS = ROOK_STEPS + BISHOP_STEPS
private val PROMOTIONS = listOf(Kind.QUEEN, Kind.ROOK, Kind.BISHOP, Kind.KNIGHT)

fun isKnightMove(from: Int, to: Int): Boolean {
    val across = abs(fileOf(from) - fileOf(to))
    val up = abs(rankOf(from) - rankOf(to))
    return across * up == 2
}

/** One position. It never changes: playing a move gives a new Position. */
class Position(
    private val board: List<Piece?>,
    val whiteToMove: Boolean = true,
    /** Squares of the rooks that may still castle. */
    val castling: Set<Int> = emptySet(),
    /** The square behind a pawn that just moved two, only if it can really be taken. */
    val enPassant: Int? = null,
    val halfMoves: Int = 0,
    val fullMoves: Int = 1,
    val chess960: Boolean = false,
) {
    operator fun get(square: Int) = board[square]

    val pieces: List<Pair<Int, Piece>> by lazy {
        (0..63).mapNotNull { s -> board[s]?.let { s to it } }
    }

    fun king(white: Boolean) = board.indexOf(Piece(Kind.KING, white)).takeIf { it >= 0 }

    val isCheck: Boolean by lazy { inCheck(whiteToMove) }

    private fun inCheck(white: Boolean) = king(white)?.let { attackers(it, !white).isNotEmpty() } ?: false

    /** Squares of the pieces of one side that attack `target`. */
    fun attackers(target: Int, white: Boolean): List<Int> {
        val found = ArrayList<Int>(4)
        fun look(file: Int, rank: Int, vararg kinds: Kind): Boolean {
            val piece = board[square(file, rank)] ?: return false
            if (piece.white == white && piece.kind in kinds) found += square(file, rank)
            return true
        }
        val f = fileOf(target)
        val r = rankOf(target)
        for ((df, dr) in KNIGHT_STEPS) if (onBoard(f + df, r + dr)) look(f + df, r + dr, Kind.KNIGHT)
        for ((df, dr) in ALL_STEPS) {
            if (onBoard(f + df, r + dr)) look(f + df, r + dr, Kind.KING)
            val slider = if (df == 0 || dr == 0) Kind.ROOK else Kind.BISHOP
            var x = f + df
            var y = r + dr
            while (onBoard(x, y) && !look(x, y, slider, Kind.QUEEN)) { x += df; y += dr }
        }
        val behind = if (white) r - 1 else r + 1
        for (df in intArrayOf(-1, 1)) if (onBoard(f + df, behind)) look(f + df, behind, Kind.PAWN)
        return found
    }

    val legalMoves: List<Move> by lazy {
        if (king(whiteToMove) == null) emptyList()
        else possibleMoves().filter { isSafe(it) } + castlingMoves()
    }

    private fun isSafe(move: Move): Boolean = !after(move).inCheck(whiteToMove)

    /** Every move that follows how the pieces move, even if it leaves the king in check. */
    private fun possibleMoves(): List<Move> {
        val moves = ArrayList<Move>(48)
        for ((from, piece) in pieces) {
            if (piece.white != whiteToMove) continue
            val f = fileOf(from)
            val r = rankOf(from)
            fun free(x: Int, y: Int) = onBoard(x, y) && board[square(x, y)]?.white != whiteToMove
            when (piece.kind) {
                Kind.PAWN -> pawnMoves(from, moves)
                Kind.KNIGHT -> for ((df, dr) in KNIGHT_STEPS)
                    if (free(f + df, r + dr)) moves += Move(from, square(f + df, r + dr))
                Kind.KING -> for ((df, dr) in ALL_STEPS)
                    if (free(f + df, r + dr)) moves += Move(from, square(f + df, r + dr))
                else -> {
                    val steps = when (piece.kind) {
                        Kind.ROOK -> ROOK_STEPS
                        Kind.BISHOP -> BISHOP_STEPS
                        else -> ALL_STEPS
                    }
                    for ((df, dr) in steps) {
                        var x = f + df
                        var y = r + dr
                        while (free(x, y)) {
                            moves += Move(from, square(x, y))
                            if (board[square(x, y)] != null) break
                            x += df; y += dr
                        }
                    }
                }
            }
        }
        return moves
    }

    private fun pawnMoves(from: Int, moves: MutableList<Move>) {
        val f = fileOf(from)
        val r = rankOf(from)
        val up = if (whiteToMove) 1 else -1
        if (r + up !in 0..7) return
        fun add(to: Int) {
            if (rankOf(to) == 0 || rankOf(to) == 7) PROMOTIONS.forEach { moves += Move(from, to, it) }
            else moves += Move(from, to)
        }
        if (board[square(f, r + up)] == null) {
            add(square(f, r + up))
            if (r == (if (whiteToMove) 1 else 6) && board[square(f, r + 2 * up)] == null) add(square(f, r + 2 * up))
        }
        for (df in intArrayOf(-1, 1)) {
            if (!onBoard(f + df, r + up)) continue
            val to = square(f + df, r + up)
            val taken = board[to]
            if (taken != null && taken.white != whiteToMove || to == enPassant) add(to)
        }
    }

    private fun castlingMoves(): List<Move> {
        val king = king(whiteToMove) ?: return emptyList()
        if (isCheck) return emptyList()
        return castling.filter { board[it] == Piece(Kind.ROOK, whiteToMove) && rankOf(it) == rankOf(king) }
            .mapNotNull { rook ->
                val (kingTo, rookTo) = castledSquares(king, rook)
                val path = between(king, kingTo) + between(rook, rookTo)
                if (path.any { it != king && it != rook && board[it] != null }) return@mapNotNull null
                val withoutKing = Position(board.toMutableList().also { it[king] = null }, whiteToMove)
                if (between(king, kingTo).any { withoutKing.attackers(it, !whiteToMove).isNotEmpty() })
                    return@mapNotNull null
                Move(king, if (chess960) rook else kingTo).takeIf { isSafe(it) }
            }
    }

    private fun between(a: Int, b: Int) = (min(a, b)..max(a, b)).toList()

    private fun castledSquares(king: Int, rook: Int): Pair<Int, Int> {
        val rank = rankOf(king)
        return if (rook > king) square(6, rank) to square(5, rank) else square(2, rank) to square(3, rank)
    }

    /** The rook this move castles with, or null if it isn't castling. */
    fun castlingRook(move: Move): Int? {
        val piece = board[move.from]
        if (piece?.kind != Kind.KING) return null
        if (board[move.to] == Piece(Kind.ROOK, piece.white)) return move.to
        if (!chess960 && abs(fileOf(move.from) - fileOf(move.to)) == 2)
            return square(if (move.to > move.from) 7 else 0, rankOf(move.from))
        return null
    }

    fun isEnPassant(move: Move) = board[move.from]?.kind == Kind.PAWN && move.to == enPassant &&
        fileOf(move.from) != fileOf(move.to)

    fun isCapture(move: Move) = isEnPassant(move) || board[move.to]?.let { it.white != whiteToMove } ?: false

    /** Moves the pieces, without working out what en passant allows next. */
    private fun after(move: Move): Position {
        val next = board.toMutableList()
        val piece = requireNotNull(board[move.from])
        val rook = castlingRook(move)
        if (rook != null) {
            val (kingTo, rookTo) = castledSquares(move.from, rook)
            next[move.from] = null
            next[rook] = null
            next[kingTo] = piece
            next[rookTo] = Piece(Kind.ROOK, piece.white)
        } else {
            if (isEnPassant(move)) next[square(fileOf(move.to), rankOf(move.from))] = null
            next[move.from] = null
            next[move.to] = move.promotion?.let { Piece(it, piece.white) } ?: piece
        }
        val rights = castling.filterTo(LinkedHashSet()) {
            it != move.from && it != move.to && !(piece.kind == Kind.KING && board[it]?.white == piece.white)
        }
        val restart = piece.kind == Kind.PAWN || isCapture(move)
        return Position(next, !whiteToMove, rights, null, if (restart) 0 else halfMoves + 1,
            fullMoves + if (whiteToMove) 0 else 1, chess960)
    }

    fun play(move: Move): Position {
        val next = after(move)
        val twoSteps = board[move.from]?.kind == Kind.PAWN && abs(rankOf(move.from) - rankOf(move.to)) == 2
        if (!twoSteps) return next
        return next.withEnPassant((move.from + move.to) / 2)
    }

    /** Keeps the en passant square only if a pawn can legally take there. */
    private fun withEnPassant(target: Int): Position {
        val open = Position(board, whiteToMove, castling, target, halfMoves, fullMoves, chess960)
        val usable = open.attackers(target, whiteToMove).any {
            board[it]?.kind == Kind.PAWN && open.isSafe(Move(it, target))
        }
        return if (usable) open else this
    }

    // --- How a game can end ---

    val isCheckmate get() = isCheck && legalMoves.isEmpty()
    val isStalemate get() = !isCheck && legalMoves.isEmpty()

    val isInsufficientMaterial: Boolean
        get() = cannotWin(true) && cannotWin(false)

    private fun cannotWin(white: Boolean): Boolean {
        val own = pieces.filter { it.second.white == white }
        val kinds = own.map { it.second.kind }
        if (kinds.any { it == Kind.PAWN || it == Kind.ROOK || it == Kind.QUEEN }) return false
        if (Kind.KNIGHT in kinds)
            return own.size <= 2 && pieces.none {
                it.second.white != white && it.second.kind != Kind.KING && it.second.kind != Kind.QUEEN
            }
        if (Kind.BISHOP in kinds) {
            val shades = pieces.filter { it.second.kind == Kind.BISHOP }
                .map { (fileOf(it.first) + rankOf(it.first)) % 2 }.toSet()
            return shades.size == 1 && pieces.none { it.second.kind == Kind.PAWN || it.second.kind == Kind.KNIGHT }
        }
        return true
    }

    /** The same for two positions that count as a repetition. */
    val repetitionKey: String by lazy { fen.split(" ").take(4).joinToString(" ") }

    // --- Writing moves and positions ---

    fun san(move: Move): String {
        val piece = requireNotNull(board[move.from])
        val text = StringBuilder()
        val rook = castlingRook(move)
        when {
            rook != null -> text.append(if (rook > move.from) "O-O" else "O-O-O")
            piece.kind == Kind.PAWN -> {
                if (isCapture(move)) text.append('a' + fileOf(move.from)).append('x')
                text.append(squareName(move.to))
                move.promotion?.let { text.append('=').append(it.letter.uppercaseChar()) }
            }
            else -> {
                text.append(piece.kind.letter.uppercaseChar())
                val others = legalMoves.filter {
                    it.to == move.to && it.from != move.from && board[it.from] == piece && castlingRook(it) == null
                }
                if (others.isNotEmpty()) {
                    val sameFile = others.any { fileOf(it.from) == fileOf(move.from) }
                    val sameRank = others.any { rankOf(it.from) == rankOf(move.from) }
                    if (!sameFile || sameRank) text.append('a' + fileOf(move.from))
                    if (sameFile) text.append(rankOf(move.from) + 1)
                }
                if (isCapture(move)) text.append('x')
                text.append(squareName(move.to))
            }
        }
        val next = play(move)
        if (next.isCheck) text.append(if (next.legalMoves.isEmpty()) '#' else '+')
        return text.toString()
    }

    val placement: String by lazy {
        (7 downTo 0).joinToString("/") { rank ->
            buildString {
                var empty = 0
                for (file in 0..7) {
                    val piece = board[square(file, rank)]
                    if (piece == null) { empty++; continue }
                    if (empty > 0) append(empty)
                    empty = 0
                    append(piece.symbol)
                }
                if (empty > 0) append(empty)
            }
        }
    }

    val fen: String by lazy {
        "$placement ${if (whiteToMove) "w" else "b"} ${castlingText()} " +
            "${enPassant?.let(::squareName) ?: "-"} $halfMoves $fullMoves"
    }

    private fun castlingText(): String {
        val text = StringBuilder()
        for (white in listOf(true, false)) {
            val king = king(white) ?: continue
            for (rook in castling.filter { board[it]?.white == white }.sortedDescending()) {
                val left = rook < king
                // K and Q mean the outermost rook; otherwise the rook's file is named.
                val further = (0..7).any {
                    val other = square(it, rankOf(rook))
                    other != rook && board[other] == Piece(Kind.ROOK, white) && (other < rook) == left
                }
                val letter = if (further) 'a' + fileOf(rook) else if (left) 'q' else 'k'
                text.append(if (white) letter.uppercaseChar() else letter)
            }
        }
        return text.ifEmpty { "-" }.toString()
    }

    // --- Setting up positions ---

    /** Why this position can't be played, or null if it can. */
    fun problem(): String? {
        if (pieces.isEmpty()) return "The board is empty."
        for (white in listOf(true, false)) {
            val kings = pieces.count { it.second == Piece(Kind.KING, white) }
            if (kings == 0) return "${sideName(white)} needs a king."
            if (kings > 1) return "Each side can have only one king."
        }
        if (pieces.any { it.second.kind == Kind.PAWN && rankOf(it.first) in listOf(0, 7) })
            return "Pawns can't stand on the first or last row."
        for (white in listOf(true, false)) {
            if (pieces.count { it.second == Piece(Kind.PAWN, white) } > 8)
                return "${sideName(white)} has more than 8 pawns."
            if (pieces.count { it.second.white == white } > 16)
                return "${sideName(white)} has more than 16 pieces."
        }
        if (inCheck(!whiteToMove)) return "The side that just moved can't be in check. Change who moves."
        val king = requireNotNull(king(whiteToMove))
        val checkers = attackers(king, !whiteToMove)
        if (checkers.size > 2 || checkers.size == 2 && inLine(checkers[0], king, checkers[1]))
            return "That check can't happen in a real game."
        return null
    }

    private fun inLine(a: Int, b: Int, c: Int): Boolean {
        val (x1, y1) = fileOf(b) - fileOf(a) to rankOf(b) - rankOf(a)
        val (x2, y2) = fileOf(c) - fileOf(a) to rankOf(c) - rankOf(a)
        val straight = x2 == 0 || y2 == 0 || abs(x2) == abs(y2)
        return straight && x1 * y2 == x2 * y1
    }

    fun with(square: Int, piece: Piece?) =
        Position(board.toMutableList().also { it[square] = piece }, whiteToMove, chess960 = chess960)

    fun withTurn(white: Boolean) = Position(board, white, chess960 = chess960)

    /** A set-up position as a fresh game: castling allowed wherever king and rook are at home. */
    fun asNewGame(): Position {
        val rights = LinkedHashSet<Int>()
        for (white in listOf(true, false)) {
            val rank = if (white) 0 else 7
            if (board[square(4, rank)] != Piece(Kind.KING, white)) continue
            for (file in listOf(7, 0))
                if (board[square(file, rank)] == Piece(Kind.ROOK, white)) rights += square(file, rank)
        }
        return Position(board, whiteToMove, rights)
    }

    companion object {
        const val START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
        val EMPTY = Position(List(64) { null })
        val START = fromFen(START_FEN)

        private fun onBoard(file: Int, rank: Int) = file in 0..7 && rank in 0..7

        /** Throws IllegalArgumentException if the text isn't a position. */
        fun fromFen(fen: String, chess960: Boolean = false): Position {
            val parts = fen.split(" ")
            require(parts.size == 6) { "bad position" }
            val board = arrayOfNulls<Piece>(64)
            val rows = parts[0].split("/")
            require(rows.size == 8) { "bad position" }
            rows.forEachIndexed { row, text ->
                var file = 0
                for (c in text) {
                    if (c in '1'..'8') { file += c - '0'; continue }
                    val kind = requireNotNull(Kind.of(c)) { "bad position" }
                    require(file < 8) { "bad position" }
                    board[square(file++, 7 - row)] = Piece(kind, c.isUpperCase())
                }
                require(file == 8) { "bad position" }
            }
            require(parts[1] == "w" || parts[1] == "b") { "bad position" }
            val rights = LinkedHashSet<Int>()
            for (c in if (parts[2] == "-") "" else parts[2]) {
                val white = c.isUpperCase()
                val rank = if (white) 0 else 7
                val king = board.indexOf(Piece(Kind.KING, white))
                val rooks = (0..7).map { square(it, rank) }.filter { board[it] == Piece(Kind.ROOK, white) }
                val rook = when (c.lowercaseChar()) {
                    'k' -> rooks.lastOrNull { it > king }
                    'q' -> rooks.firstOrNull { it < king }
                    in 'a'..'h' -> rooks.firstOrNull { fileOf(it) == c.lowercaseChar() - 'a' }
                    else -> throw IllegalArgumentException("bad position")
                }
                if (rook != null && king >= 0 && rankOf(king) == rank) rights += rook
            }
            val half = requireNotNull(parts[4].toIntOrNull()?.takeIf { it >= 0 }) { "bad position" }
            val full = requireNotNull(parts[5].toIntOrNull()?.takeIf { it >= 1 }) { "bad position" }
            val position = Position(board.toList(), parts[1] == "w", rights, null, half, full, chess960)
            return if (parts[3] == "-") position else position.withEnPassant(parseSquare(parts[3]))
        }

        /** One of the 960 Chess960 starting positions, in the standard numbering. */
        fun chess960Start(number: Int): Position {
            val row = arrayOfNulls<Kind>(8)
            row[number % 4 * 2 + 1] = Kind.BISHOP
            row[number / 4 % 4 * 2] = Kind.BISHOP
            fun free() = (0..7).filter { row[it] == null }
            row[free()[number / 16 % 6]] = Kind.QUEEN
            val knights = (0..4).flatMap { a -> (a + 1..4).map { b -> a to b } }[number / 96]
            val open = free()
            row[open[knights.first]] = Kind.KNIGHT
            row[open[knights.second]] = Kind.KNIGHT
            free().zip(listOf(Kind.ROOK, Kind.KING, Kind.ROOK)).forEach { (file, kind) -> row[file] = kind }
            val back = row.joinToString("") { it!!.letter.toString() }
            return fromFen("$back/pppppppp/8/8/8/8/PPPPPPPP/${back.uppercase()} w KQkq - 0 1", chess960 = true)
        }

        fun isChess960Start(position: Position) = (0 until 960).any { chess960Start(it).fen == position.fen }
    }
}
