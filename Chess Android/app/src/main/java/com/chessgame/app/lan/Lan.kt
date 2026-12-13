package com.chessgame.app.lan

import com.chessgame.app.cleanName
import com.chessgame.app.rules.Position
import com.chessgame.app.rules.sideName
import org.json.JSONException
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.Inet4Address
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketException
import java.net.SocketTimeoutException
import java.security.SecureRandom
import java.util.concurrent.ConcurrentLinkedDeque
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

/*
 * Connects two copies of the game on the same network. This is the same conversation as lan.py in
 * the Chess App, so phones and computers can play each other: one JSON message per line over TCP,
 * and UDP searches for hosted games. Nothing received is trusted: messages are size-limited and
 * checked, and Session verifies that every move is legal.
 */

const val LAN_VERSION = 1
const val GAME_PORT = 52734
const val SEARCH_PORT = 52735
private const val MAX_MESSAGE = 2048      // bytes
private const val MAX_WAITING = 200       // unread messages before the other side is cut off
private const val PING_SECONDS = 3L
private const val LOST_MS = 12_000        // silence after which the connection counts as lost
private const val HANDSHAKE_MS = 5_000
private const val SEARCH = "chess-lan-search"

/** A guest and host that have agreed to play. */
class Match(val connection: Connection, val opponent: String, val start: Position, val localWhite: Boolean)

class Connection(private val socket: Socket) {
    private val input = BufferedInputStream(socket.getInputStream())
    private val inbox = ConcurrentLinkedDeque<JSONObject>()
    private val outbox = LinkedBlockingQueue<JSONObject>()
    private val end = JSONObject()

    @Volatile
    var lost = false   // true once nothing more can be received
        private set

    @Volatile
    private var closed = false

    init {
        socket.tcpNoDelay = true
    }

    // write() and read() are used directly only during the handshake, before start().
    fun write(message: JSONObject) {
        socket.getOutputStream().write((message.toString() + "\n").toByteArray())
    }

    fun read(): JSONObject {
        val text = ByteArrayOutputStream()
        while (true) {
            val byte = input.read()
            if (byte < 0 || text.size() >= MAX_MESSAGE) throw IOException("connection closed or message too long")
            if (byte == '\n'.code) break
            text.write(byte)
        }
        val message = parse(text.toString("UTF-8"))
        if (message.opt("type") !is String) throw IOException("not a message")
        return message
    }

    /** Begins sending and receiving in the background. */
    fun start() {
        socket.soTimeout = LOST_MS
        thread(isDaemon = true, name = "lan receive") { receive() }
        thread(isDaemon = true, name = "lan send") { sendWaiting() }
    }

    fun send(kind: String, vararg details: Pair<String, Any>) {
        if (!closed) outbox.put(message(kind, *details))
    }

    fun peek(): JSONObject? = inbox.peekFirst()

    fun pop() {
        inbox.pollFirst()
    }

    /** Sends anything still waiting, then disconnects (in the background). */
    fun close() {
        if (closed) return
        closed = true
        outbox.put(end)
    }

    /** Disconnects at once. For connections that never finished the handshake. */
    fun abort() {
        closed = true
        try {
            socket.close()
        } catch (_: IOException) {
        }
    }

    private fun receive() {
        try {
            while (inbox.size < MAX_WAITING) {
                val message = read()
                if (message.optString("type") != "ping") inbox.addLast(message)
            }
        } catch (_: IOException) {
        }
        lost = true
    }

    private fun sendWaiting() {
        try {
            while (true) {
                val message = outbox.poll(PING_SECONDS, TimeUnit.SECONDS) ?: message("ping")
                if (message === end) break
                write(message)
            }
            socket.shutdownOutput()
            Thread.sleep(100) // lets the last message arrive before the line is cut
        } catch (_: IOException) {
        }
        abort()
    }
}

private fun message(kind: String, vararg details: Pair<String, Any>) =
    JSONObject().put("type", kind).apply { details.forEach { (key, value) -> put(key, value) } }

private fun parse(text: String): JSONObject = try {
    JSONObject(text)
} catch (problem: JSONException) {
    throw IOException("not a message", problem)
} catch (_: StackOverflowError) {
    throw IOException("not a message")
}

private fun networkCards() = try {
    NetworkInterface.getNetworkInterfaces()?.toList().orEmpty()
        .filter { it.isUp && !it.isLoopback }
        .sortedBy { if (it.name.startsWith("wlan")) 0 else 1 }
        .flatMap { it.interfaceAddresses }
        .filter { it.address is Inet4Address && it.address.isSiteLocalAddress }
} catch (_: SocketException) {
    emptyList()
}

/** This device's addresses on the local network, Wi-Fi first. */
fun localAddresses() = networkCards().mapNotNull { it.address.hostAddress }.distinct()

/** Something that will produce a Match. Check `error` and takeMatch() often. */
abstract class Meeting {
    @Volatile
    var error: String? = null
        protected set

    @Volatile
    protected var closed = false
    private var match: Match? = null

    @Synchronized
    fun takeMatch() = match.also { match = null }

    @Synchronized
    protected fun found(match: Match) {
        if (closed) match.connection.close() else this.match = match
    }

    @Synchronized
    open fun close() {
        closed = true
        takeMatch()?.connection?.close()
    }
}

/** Waits for one guest. */
class Host(
    private val name: String,
    private val isWhite: Boolean,
    private val start: Position,
    private val gamePort: Int = GAME_PORT,
    private val searchPort: Int = SEARCH_PORT,
) : Meeting() {
    private val id = ByteArray(8).also { SecureRandom().nextBytes(it) }.joinToString("") { "%02x".format(it) }

    @Volatile
    private var answering = true

    @Volatile
    var port = 0
        private set

    init {
        thread(isDaemon = true, name = "lan host") { listen() }
    }

    override fun close() {
        answering = false
        super.close()
    }

    private fun listen() {
        try {
            ServerSocket().use { listener ->
                // On Windows (where the tests run) reuse would let two games share the port.
                listener.reuseAddress = !System.getProperty("os.name").orEmpty().startsWith("Windows")
                listener.bind(InetSocketAddress(gamePort), 10)
                listener.soTimeout = 300
                port = listener.localPort
                thread(isDaemon = true, name = "lan search answers") { answerSearches() }
                while (!closed) {
                    val socket = try {
                        listener.accept()
                    } catch (_: SocketTimeoutException) {
                        continue
                    }
                    val match = greet(socket) ?: continue
                    found(match)
                    break
                }
            }
        } catch (_: IOException) {
            error = "Could not host. Is another game already being hosted here?"
        }
        answering = false
    }

    private fun greet(socket: Socket): Match? {
        var connection: Connection? = null
        try {
            socket.soTimeout = HANDSHAKE_MS
            connection = Connection(socket)
            val hello = connection.read()
            if (hello.optString("type") == "hello") {
                if (hello.opt("version") == LAN_VERSION) {
                    connection.write(
                        message(
                            "start", "version" to LAN_VERSION, "name" to name, "fen" to start.fen,
                            "chess960" to start.chess960, "guest_color" to sideName(!isWhite).lowercase(),
                        )
                    )
                    connection.start()
                    return Match(connection, cleanName(hello.opt("name") as? String), start, isWhite)
                }
                connection.write(message("refused", "reason" to "The two games are different versions."))
            }
        } catch (_: IOException) {
        }
        connection?.abort() ?: socket.close()
        return null
    }

    private fun answerSearches() {
        val answer = JSONObject().put("game", "chess-lan").put("version", LAN_VERSION).put("id", id)
            .put("name", name).put("port", port).toString().toByteArray()
        try {
            DatagramSocket(searchPort).use { socket ->
                socket.soTimeout = 300
                val packet = DatagramPacket(ByteArray(64), 64)
                while (answering) {
                    try {
                        packet.length = 64
                        socket.receive(packet)
                        if (String(packet.data, 0, packet.length) == SEARCH)
                            socket.send(DatagramPacket(answer, answer.size, packet.socketAddress))
                    } catch (_: IOException) {
                    }
                }
            }
        } catch (_: IOException) { // guests can still type the address
        }
    }
}

data class FoundGame(val id: String, val name: String, val address: String, val port: Int)

/** Searches the local network for hosted games. */
class Finder(private val searchPort: Int = SEARCH_PORT) {
    private val seen = LinkedHashMap<String, Pair<FoundGame, Long>>()

    @Volatile
    private var closed = false

    init {
        thread(isDaemon = true, name = "lan finder") { search() }
    }

    /** Every game seen in the last few seconds. */
    @Synchronized
    fun games(): List<FoundGame> {
        val now = System.nanoTime()
        return seen.values.filter { now - it.second < 4_000_000_000 }.map { it.first }
    }

    fun close() {
        closed = true
    }

    private fun search() {
        try {
            val targets = (listOf("127.0.0.1", "255.255.255.255") +
                networkCards().mapNotNull { it.broadcast?.hostAddress }).distinct().map(InetAddress::getByName)
            DatagramSocket().use { socket ->
                socket.broadcast = true
                socket.soTimeout = 200
                val question = SEARCH.toByteArray()
                val packet = DatagramPacket(ByteArray(1024), 1024)
                var nextSearch = System.nanoTime()
                while (!closed) {
                    if (System.nanoTime() >= nextSearch) {
                        nextSearch = System.nanoTime() + 1_000_000_000
                        for (target in targets) try {
                            socket.send(DatagramPacket(question, question.size, target, searchPort))
                        } catch (_: IOException) {
                        }
                    }
                    try {
                        packet.length = 1024
                        socket.receive(packet)
                        note(parse(String(packet.data, 0, packet.length)), packet.address.hostAddress.orEmpty())
                    } catch (_: IOException) {
                    }
                }
            }
        } catch (_: IOException) { // no network: the list just stays empty
        }
    }

    @Synchronized
    private fun note(reply: JSONObject, address: String) {
        val id = reply.opt("id") as? String ?: return
        val port = reply.opt("port") as? Int ?: return
        if (reply.opt("game") != "chess-lan" || reply.opt("version") != LAN_VERSION || port !in 1..65535) return
        val old = seen[id]?.first
        if (old == null && seen.size >= 50) return
        // The same game can answer on several addresses: keep the first.
        val game = FoundGame(id, cleanName(reply.opt("name") as? String), old?.address ?: address, port)
        seen[id] = game to System.nanoTime()
    }
}

/** Connects to a host. */
class Joiner(private val name: String, address: String, port: Int = GAME_PORT) : Meeting() {
    init {
        thread(isDaemon = true, name = "lan join") { join(address, port) }
    }

    private fun join(address: String, port: Int) {
        val socket = Socket()
        val connection = try {
            socket.connect(InetSocketAddress(InetAddress.getByName(address), port), HANDSHAKE_MS)
            socket.soTimeout = HANDSHAKE_MS
            Connection(socket)
        } catch (_: Exception) { // no such address, nobody there, or text that can't be an address
            socket.close()
            error = "Could not connect to $address."
            return
        }
        try {
            connection.write(message("hello", "version" to LAN_VERSION, "name" to name))
            found(readStart(connection))
        } catch (_: Exception) {
            connection.abort()
            if (error == null) error = "$address did not answer correctly."
        }
    }

    private fun readStart(connection: Connection): Match {
        val start = connection.read()
        if (start.optString("type") == "refused") {
            error = start.optString("reason").take(100)
            throw IOException("refused")
        }
        val color = start.opt("guest_color")
        if (start.optString("type") != "start" || start.opt("version") != LAN_VERSION ||
            color != "white" && color != "black"
        ) throw IOException("unexpected reply")
        val position = Position.fromFen(start.opt("fen") as String, start.opt("chess960") == true)
        val allowed = if (position.chess960) Position.isChess960Start(position) else position.fen == Position.START_FEN
        if (!allowed) throw IOException("bad position")
        connection.start()
        return Match(connection, cleanName(start.opt("name") as? String), position, color == "white")
    }
}
