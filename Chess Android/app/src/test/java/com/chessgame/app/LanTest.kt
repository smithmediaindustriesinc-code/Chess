package com.chessgame.app

import com.chessgame.app.lan.Finder
import com.chessgame.app.lan.Host
import com.chessgame.app.lan.Joiner
import com.chessgame.app.lan.Match
import com.chessgame.app.rules.Position
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.net.DatagramSocket
import java.net.ServerSocket
import java.net.Socket
import kotlin.concurrent.thread

/** Real connections on this computer, including whole games against the real PC app's code. */
class LanTest {
    private val gamePort = ServerSocket(0).use { it.localPort }
    private val searchPort = DatagramSocket(0).use { it.localPort }
    private val closeLater = ArrayList<() -> Unit>()

    @After
    fun closeEverything() = closeLater.forEach { it() }

    private fun app(opponent: Opponent, name: String, color: String = "White", chess960: Boolean = false): AppModel {
        val app = AppModel(STOCKFISH, gamePort = gamePort, searchPort = searchPort)
        app.change(Settings(opponent = opponent, playerName = name, color = color, chess960 = chess960))
        app.startGame()
        closeLater += app::showMenu
        return app
    }

    private val AppModel.game get() = (screen as? GameScreen)?.controller

    private fun AppModel.joinFirstGame() {
        waitFor("a game in the list") { update(); (screen as JoinScreen).games.isNotEmpty() }
        val found = (screen as JoinScreen).games[0]
        (screen as JoinScreen).join(found.address, found.port)
    }

    /** A PC and a phone play each other; returns what the PC printed at the end. */
    private fun playPc(pcRole: String, seed: Int, plies: Int, ending: String, color: String = "White",
                       atEnd: (AppModel) -> Unit = {}): Map<String, String> {
        val root = File(STOCKFISH).parentFile!!.parentFile!!
        fun startPc() = ProcessBuilder(
            File(root, ".venv/Scripts/python.exe").path, File(root.parentFile, "Chess Android/test tools/pc_player.py").path,
            pcRole, "$gamePort", "$searchPort", "$seed", "$plies", ending,
        ).redirectErrorStream(true).start()

        val phone: AppModel
        val pc: Process
        if (pcRole == "join") {
            phone = app(Opponent.HOST, "Phone", color, seed % 2 == 1)
            pc = startPc()
        } else {
            pc = startPc()
            phone = app(Opponent.JOIN, "Phone")
            phone.joinFirstGame()
        }
        var output = ""
        val reader = thread { output = pc.inputStream.bufferedReader().readText() }
        closeLater += { pc.destroy() }
        waitFor("the game to start") { phone.update(); phone.game != null }
        val game = phone.game!!
        waitFor("the game to end\n$output", 60) {
            phone.update()
            if (game.view.canMove && game.view.sans.size < plies) game.move(game.view.position.legalMoves.random())
            atEnd(phone)
            !game.view.active
        }
        phone.showMenu()
        reader.join(10_000)
        val facts = output.lines().filter { " " in it }.associate { it.substringBefore(" ") to it.substringAfter(" ").trim() }
        assertEquals("$output\nphone: ${game.view.status}", game.view.position.fen, facts["fen"])
        return facts + ("phone" to game.view.status)
    }

    @Test
    fun phoneHostsAndPcResigns() {
        val facts = playPc("join", seed = 2, plies = 60, ending = "resign")
        assertEquals("Phone", facts["found"])
        assertEquals("Phone", facts["opponent"])
        if (facts["result"]!!.contains("resignation")) assertEquals("White wins by resignation", facts["phone"])
    }

    @Test
    fun phoneHostsChess960AsBlackAndAcceptsADraw() {
        val facts = playPc("join", seed = 3, plies = 41, ending = "offer", color = "Black") { phone ->
            if (phone.game!!.view.drawOfferLabel == "Accept draw") phone.game!!.offerDraw()
        }
        assertEquals("(None, 'agreement')", facts["result"])
        assertEquals("Draw by agreement", facts["phone"])
    }

    @Test
    fun phoneJoinsAPcGameAndThePcLeaves() {
        val facts = playPc("host", seed = 4, plies = 30, ending = "leave")
        assertEquals("PC host left the game.", facts["phone"])
    }

    @Test
    fun phoneJoinsAChess960PcGame() {
        val facts = playPc("host", seed = 5, plies = 50, ending = "resign")
        assertTrue(facts["phone"]!!, facts["phone"]!!.contains("wins by"))
    }

    @Test
    fun twoPhonesPlayOfferAndResign() {
        val host = app(Opponent.HOST, "Ann", "Black", chess960 = true)
        val guest = app(Opponent.JOIN, "Bob")
        guest.joinFirstGame()
        waitFor("both games") { host.update(); guest.update(); host.game != null && guest.game != null }
        val (ann, bob) = host.game!! to guest.game!!
        assertEquals("You (White) vs Ann (Black)", bob.view.names)
        assertEquals("Bob is thinking...", ann.view.status)
        assertTrue(ann.view.flipped)
        assertFalse(ann.view.canHint)
        assertFalse(ann.view.canUndo)
        assertNull(host.saveGame())
        fun both(what: String, condition: () -> Boolean) = waitFor(what) { host.update(); guest.update(); condition() }
        bob.offerDraw()
        both("the offer") { ann.view.drawOfferLabel == "Accept draw" }
        bob.move(bob.view.position.legalMoves[0])
        both("the move") { ann.view.sans.size == 1 }
        assertEquals("Accept draw", ann.view.drawOfferLabel)  // an offer stands until the other side moves
        ann.move(ann.view.position.legalMoves[0])
        both("the answer") { bob.view.sans.size == 2 }
        assertEquals(null, bob.view.note)
        bob.resign()
        guest.showMenu() // resigning and leaving at once still counts as resigning
        waitFor("the resignation") { host.update(); !ann.view.active }
        assertEquals("Black wins by resignation", ann.view.status)
    }

    @Test
    fun wrongAddressesAndBusyPortsAreExplained() {
        val guest = app(Opponent.JOIN, "Bob")
        val screen = guest.screen as JoinScreen
        screen.join("127.0.0.1", ServerSocket(0).use { it.localPort })
        waitFor("an error") { guest.update(); screen.message?.startsWith("Could not connect") == true }
        assertFalse(screen.connecting)
        ServerSocket(gamePort).use {
            val host = app(Opponent.HOST, "Ann")
            waitFor("an error") { host.update(); (host.screen as HostScreen).error != null }
        }
    }

    /** What a joining phone makes of whatever a strange host answers. */
    private fun answer(text: String): Pair<Match?, String?> = ServerSocket(0).use { server ->
        thread {
            server.accept().use { it.getOutputStream().write(text.toByteArray()); Thread.sleep(500) }
        }
        val joiner = Joiner("Bob", "127.0.0.1", server.localPort)
        var match: Match? = null
        waitFor("an answer") { match = joiner.takeMatch(); match != null || joiner.error != null }
        joiner.close()
        match to joiner.error
    }

    @Test
    fun strangeHostsAreRefused() {
        fun start(fen: String, chess960: Boolean) =
            """{"type":"start","version":1,"name":"X","fen":"$fen","chess960":$chess960,"guest_color":"white"}""" + "\n"
        assertNotNull(answer(start(Position.START_FEN, false)).first)
        assertNotNull(answer(start(Position.chess960Start(0).fen, true)).first)
        for (bad in listOf(
            "hello\n", "[]\n", "{}\n", "{\"type\":5}\n", "x".repeat(5000), "[".repeat(2000) + "\n",
            start(Position.START_FEN, false).replace("\"version\":1", "\"version\":2"),
            start("4k3/8/8/8/8/8/8/4K2R w K - 0 1", false), start("4k3/8/8/8/8/8/8/4K2R w K - 0 1", true),
            start("nonsense", false), start(Position.chess960Start(0).fen, false),
        )) assertNotNull(bad.take(60), answer(bad).second)
        assertEquals("Too old", answer("""{"type":"refused","reason":"Too old"}""" + "\n").second)
    }

    @Test
    fun strangeGuestsDontStopTheHost() {
        val host = Host("Ann", true, Position.START, gamePort, searchPort)
        closeLater += host::close
        waitFor("hosting") { host.port != 0 }
        for (bad in listOf("", "x\n", "{\"type\":\"move\"}\n", "{\"type\":\"hello\",\"version\":9}\n"))
            Socket("127.0.0.1", gamePort).use { it.getOutputStream().write(bad.toByteArray()) }
        val finder = Finder(searchPort)
        closeLater += finder::close
        waitFor("finding") { finder.games().isNotEmpty() }
        val joiner = Joiner("Bob", "127.0.0.1", gamePort)
        closeLater += joiner::close
        var match: Match? = null
        waitFor("a match") { match = host.takeMatch(); match != null }
        assertEquals("Bob", match!!.opponent)
        closeLater += { match!!.connection.close() }

        waitFor("the guest") { joiner.takeMatch()?.let { closeLater += { it.connection.close() } } != null }
        assertNull(host.error)
        assertFalse(match!!.connection.lost)
    }
}
