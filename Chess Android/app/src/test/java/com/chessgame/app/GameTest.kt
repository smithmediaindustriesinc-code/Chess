package com.chessgame.app

import com.chessgame.app.engine.*
import com.chessgame.app.game.*
import com.chessgame.app.rules.*
import org.junit.After
import org.junit.Assert.*
import org.junit.Test

class GameTest {
    private val closeLater = ArrayList<() -> Unit>()
    @After fun closeEverything() = closeLater.forEach { it() }

    private fun humans(line: GameLine = line()) = Session(HumanPlayer("White"), HumanPlayer("Black"), line)
    private fun Session.play(moves: String) =
        moves.split(" ").forEach { assertTrue(it, humanMove(Move.parse(it))) }

    @Test fun checkmateAndUndo() {
        val game = humans()
        game.play("f2f3 e7e5 g2g4 d8h4")
        assertEquals(Result(false, "checkmate"), game.result)
        assertEquals(listOf("f3", "e5", "g4", "Qh4#"), game.sans)
        assertFalse(game.humanMove(Move.parse("e2e3")))
        game.undo()
        assertNull(game.result)
        assertEquals(3, game.sans.size)
    }

    @Test fun drawsAreNoticed() {
        val game = humans()
        game.play("g1f3 g8f6 f3g1 f6g8 g1f3 g8f6 f3g1")
        assertNull(game.result)
        game.play("f6g8")
        assertEquals(Result(null, "threefold repetition"), game.result)
        val fifty = humans(GameLine(Position.fromFen("7k/8/8/8/8/8/R7/K7 w - - 99 80")))
        fifty.play("a2a3")
        assertEquals(Result(null, "fifty-move rule"), fifty.result)
    }

    @Test fun drawOffersAndResigning() {
        val remote = FakeRemote()
        val game = Session(HumanPlayer(), remote, line())
        remote.events += PlayerEvent.DRAW_OFFER
        game.update()
        assertTrue(game.hasOfferedDraw(false))
        game.play("e2e4") // moving declines it
        assertFalse(game.hasOfferedDraw(false))
        game.offerOrAcceptDraw(true)
        remote.events += PlayerEvent.DRAW_ACCEPT
        game.update()
        assertEquals(Result(null, "agreement"), game.result)
        val other = Session(HumanPlayer(), FakeRemote(), line())
        other.play("e2e4")
        other.resign()
        assertEquals(Result(false, "resignation"), other.result)
        assertEquals(0, other.undoCount())
    }

    @Test fun illegalMovesFromOutsideStopTheGame() {
        val remote = FakeRemote()
        val game = Session(remote, HumanPlayer(), line())
        remote.incoming += "e2e5"
        game.update()
        assertTrue(game.error!!.contains("illegal"))
    }

    private fun controller(opponent: Opponent, change: (Settings) -> Settings = { it }): GameController {
        val app = AppModel(STOCKFISH)
        app.change(change(Settings(opponent = opponent, level = "Maximum", thinkTime = 100)))
        app.startGame()
        closeLater += app::showMenu
        return (app.screen as GameScreen).controller
    }

    private fun GameController.waitUntil(what: String, condition: (GameView) -> Boolean) =
        waitFor(what) { update(); condition(view) }

    @Test fun stockfishReplies() {
        val game = controller(Opponent.STOCKFISH)
        game.move(Move.parse("e2e4"))
        assertEquals("Stockfish is thinking...", game.view.status)
        game.waitUntil("a reply") { it.sans.size == 2 }
        game.undo()
        assertEquals(0, game.view.sans.size)
        game.move(Move.parse("d2d4"))
        game.undo() // while it is thinking
        assertEquals("White to move", game.view.status)
        Thread.sleep(400)
        game.update()
        assertEquals(0, game.view.sans.size)
    }

    @Test fun stockfishPlaysChess960AndCastles() {
        // Castling is the only good way out here, written as the king taking its rook.
        val start = Position.fromFen("4k3/8/8/8/8/8/8/1R3KR1 w KQ - 0 1", chess960 = true)
        val engine = Reviewer(STOCKFISH, 200, 1, 50)
        closeLater += engine::close
        val line = GameLine(start)
        engine.want(listOf(line))
        waitFor("analysis") { engine.error != null || engine.get(line) != null }
        assertNull(engine.error)
        val moves = engine.get(line)!!.lines.map { it.move }
        assertEquals(start.legalMoves.toSet(), moves.toSet())
        assertTrue(moves.any { start.castlingRook(it) != null })
    }

    @Test fun topMovesNeverRepeat() {
        val engine = Reviewer(STOCKFISH, 300, 2, TOP_MOVES)
        closeLater += engine::close
        val lines = listOf("", "e2e4", "e2e4 c7c5", "d2d4 d7d5 c2c4", "e2e4 e7e5 f1c4", "c2c4", "g1f3 g8f6", "e2e4 e7e6")
            .map { line(it) }
        engine.want(lines)
        for (line in lines) {
            waitFor("analysis") { engine.get(line) != null }
            assertEquals(TOP_MOVES, engine.get(line)!!.lines.map { it.move }.toSet().size)
        }
    }

    @Test fun hintsAndEvaluation() {
        val game = controller(Opponent.STOCKFISH) { it.copy(showEval = true) }
        assertEquals(emptyList<Move>(), game.view.hints)
        game.hint()
        game.waitUntil("hints") { it.hints.size == 3 }
        assertTrue(game.view.evaluationText!!, game.view.evaluationText!!.contains("White "))
        assertNull(game.view.teaching)
    }

    @Test fun missingStockfishIsExplained() {
        val engines = Engines("no such program", Settings(level = "Maximum"))
        val game = GameController(Session(engines.stockfishPlayer(), HumanPlayer(), line()), engines, showEval = false)
        game.waitUntil("an error") { it.statusIsProblem }
        assertTrue(game.view.status, game.view.status.contains("stopped working"))
    }

    @Test fun lookingBackChangesNothing() {
        val game = controller(Opponent.SAME_PHONE)
        "e2e4 e7e5 g1f3".split(" ").forEach { game.move(Move.parse(it)) }
        val now = game.view.position.fen
        game.step(-1)
        game.step(-1)
        assertEquals(1, game.view.ply)
        assertTrue(game.view.viewing)
        assertFalse(game.view.canMove)
        assertEquals("Looking back at 1. e4. Tap the board to return.", game.view.note)
        game.move(Move.parse("d7d5"))
        assertEquals(3, game.view.sans.size)
        game.lookAt(0)
        assertEquals(Position.START_FEN, game.view.position.fen)
        game.step(-1)
        assertEquals(0, game.view.ply)
        game.returnToGame()
        assertEquals(now, game.view.position.fen)
        assertFalse(game.view.viewing)
        game.lookAt(2)
        game.undo() // the position looked at is now the latest
        assertFalse(game.view.viewing)
    }

    @Test fun teachingReviewsMovesAndHandsOverSides() {
        val game = controller(Opponent.TEACHING)
        game.switchSide(false)
        game.move(Move.parse("f2f3"))
        game.move(Move.parse("e7e5"))
        game.move(Move.parse("g2g4"))
        game.waitUntil("labels") { it.teaching!!.labels.size == 3 }
        assertEquals(Label.BLUNDER, game.view.teaching!!.labels[2])
        assertTrue(game.view.teaching!!.verdict!!, game.view.teaching!!.verdict!!.startsWith("2. g4 is a blunder. Best was"))
        assertEquals(TOP_MOVES, game.view.teaching!!.topMoves.size)
        assertEquals("Qh4#" to "-M1", game.view.teaching!!.topMoves[0])
        assertEquals(3, game.view.hints.size)
        assertEquals(parseSquare("g4") to Label.BLUNDER, game.view.badge)
        game.switchArrows(); assertEquals(1, game.view.hints.size)
        game.switchArrows(); assertEquals(0, game.view.hints.size)
        game.switchSide(false) // Stockfish takes over Black and mates
        game.waitUntil("mate") { it.status == "Black wins by checkmate" }
        game.waitUntil("last label") { it.teaching!!.labels.size == 4 }
        assertEquals("Game over", game.view.teaching!!.topMovesNote)
        game.startPosition()
        assertEquals(0, game.view.sans.size)
    }

    @Test fun settingUpAPosition() {
        val game = controller(Opponent.TEACHING)
        game.switchSide(true) // Stockfish is to move, but waits while you set up
        game.startSetup()
        game.clearSetup()
        assertEquals("The board is empty.", game.view.teaching!!.setupProblem)
        game.finishSetup()
        assertNotNull(game.view.teaching!!.setup)
        game.place(parseSquare("e1"), Piece(Kind.KING, true))
        game.place(parseSquare("e8"), Piece(Kind.KING, false))
        game.place(parseSquare("a1"), Piece(Kind.ROOK, true))
        game.place(parseSquare("d4"), Piece(Kind.PAWN, true))
        game.moveSetupPiece(parseSquare("a1"), parseSquare("h1"))
        game.moveSetupPiece(parseSquare("d4"), null)
        Thread.sleep(300)
        game.update()
        assertNull(game.view.teaching!!.setupProblem)
        game.switchSetupTurn()
        game.finishSetup()
        assertEquals("4k3/8/8/8/8/8/8/4K2R b K - 0 1", game.view.position.fen)
        assertTrue(game.view.canMove.not() || game.view.teaching!!.blackIsHuman)
    }

    @Test fun labelsFollowTheLossOfChances() {
        fun option(uci: String, points: Double, pawns: Int = 0) =
            Line(Move.parse(uci), Score(pawns), Math.round(points * 1000).toInt(), 0, Math.round((1 - points) * 1000).toInt())
        val before = Analysis(listOf(option("e2e4", .60), option("d2d4", .59), option("g1f3", .56),
            option("c2c4", .52), option("b1c3", .45), option("f2f3", .30)))
        val after = Analysis(listOf(option("a7a6", .5)))
        val expected = mapOf("e2e4" to Label.BEST, "d2d4" to Label.EXCELLENT, "g1f3" to Label.GOOD,
            "c2c4" to Label.INACCURACY, "b1c3" to Label.MISTAKE, "f2f3" to Label.BLUNDER)
        expected.forEach { (move, label) -> assertEquals(move, label, classify(line(move), before, after)) }
        assertEquals(Label.GREAT, classify(line("e2e4"), Analysis(listOf(option("e2e4", .5), option("d2d4", .2))), after))
        val lost = Analysis(listOf(option("e2e4", .0, -900), option("g1f3", .0, -950), option("a2a4", .0, -1200)))
        assertEquals(Label.EXCELLENT, classify(line("g1f3"), lost, after))
        assertEquals(Label.GOOD, classify(line("a2a4"), lost, after))
        val sacrifice = line("e1e5", Position.fromFen("6k1/8/5p2/8/8/8/8/4R1K1 w - - 0 1"))
        assertEquals(Label.BRILLIANT, classify(sacrifice, Analysis(listOf(option("e1e5", .6), option("g1g2", .58))), after))
    }

    @Test fun settingsSurviveAndBadOnesAreIgnored() {
        val saved = HashMap<String, String>()
        val chosen = Settings(Opponent.HOST, "Black", "Elo 1900", 2000, 1, 128, true, true, true, "Ann")
        chosen.save(saved::put)
        assertEquals(chosen, Settings.load(saved::get))
        saved["level"] = "God"; saved["threads"] = "99"; saved["opponent"] = "?"
        assertEquals(chosen.copy(opponent = Opponent.STOCKFISH, level = "Casual", threads = Settings().threads),
            Settings.load(saved::get))
        assertEquals("Player", cleanName("  \n "))
        assertEquals("abcdefghijklmnop", cleanName("abc\u0000defghijklmnopqrstu"))
    }

    @Test fun localGamesSurviveAndroidClosingTheApp() {
        val app = AppModel(STOCKFISH)
        app.change(Settings(opponent = Opponent.SAME_PHONE, chess960 = true))
        app.startGame()
        val game = (app.screen as GameScreen).controller
        repeat(5) { game.move(game.view.position.legalMoves.first()) }
        val saved = app.saveGame()!!
        val later = AppModel(STOCKFISH)
        later.restoreGame(saved)
        assertEquals(game.view.position.fen, (later.screen as GameScreen).controller.view.position.fen)
        assertEquals(game.view.sans, (later.screen as GameScreen).controller.view.sans)
        val fresh = AppModel(STOCKFISH)
        listOf("", "{}", saved.replace("\"moves\":[\"", "\"moves\":[\"a1a8\",\"")).forEach(fresh::restoreGame)
        assertSame(MenuScreen, fresh.screen)
    }
}
