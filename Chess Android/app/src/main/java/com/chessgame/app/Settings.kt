package com.chessgame.app

import com.chessgame.app.engine.Level

enum class Opponent(val label: String) {
    STOCKFISH("Stockfish"), TEACHING("Teaching"), SAME_PHONE("Someone here"),
    HOST("LAN: host a game"), JOIN("LAN: join a game"),
}

const val MAX_NAME = 16

private val HIDDEN = setOf(
    Character.CONTROL, Character.FORMAT, Character.SURROGATE, Character.PRIVATE_USE, Character.UNASSIGNED,
    Character.LINE_SEPARATOR, Character.PARAGRAPH_SEPARATOR,
).map { it.toInt() }

/** A safe, short player name from anything typed or received. */
fun cleanName(text: String?): String {
    fun characters(value: String, count: Int) = value.codePoints().toArray().take(count)
    fun join(codes: List<Int>) = codes.joinToString("") { String(Character.toChars(it)) }.trim()
    val shown = join(characters(text.orEmpty(), 200).filter { Character.getType(it) !in HIDDEN })
    return join(characters(shown, MAX_NAME)).ifEmpty { "Player" }
}

/** The choices on the menu, remembered between runs. */
data class Settings(
    val opponent: Opponent = Opponent.STOCKFISH,
    val color: String = "White",
    val level: String = "Casual",
    val thinkTime: Int = 1000,   // milliseconds
    val threads: Int = THREADS.last { it <= 2 },
    val hashMb: Int = 64,
    val showEval: Boolean = false,
    val chess960: Boolean = false,
    val dark: Boolean = false,
    val playerName: String = "Player",  // shown to LAN opponents
) {
    val levelInfo get() = Level.ALL.first { it.name == level }

    fun save(put: (String, String) -> Unit) {
        put("opponent", opponent.name)
        put("color", color)
        put("level", level)
        put("thinkTime", thinkTime.toString())
        put("threads", threads.toString())
        put("hashMb", hashMb.toString())
        put("showEval", showEval.toString())
        put("chess960", chess960.toString())
        put("dark", dark.toString())
        put("playerName", playerName)
    }

    companion object {
        val COLORS = listOf("White", "Black", "Random")
        val THINK_TIMES = listOf(100, 500, 1000, 2000, 5000, 10000)
        val THREADS = listOf(1, 2, 4, 6, 8).filter { it <= Runtime.getRuntime().availableProcessors() }
        val HASHES = listOf(16, 32, 64, 128, 256)

        /** Anything missing or no longer allowed falls back to the default. */
        fun load(get: (String) -> String?): Settings {
            val base = Settings()
            return Settings(
                opponent = Opponent.entries.firstOrNull { it.name == get("opponent") } ?: base.opponent,
                color = get("color")?.takeIf { it in COLORS } ?: base.color,
                level = get("level")?.takeIf { name -> Level.ALL.any { it.name == name } } ?: base.level,
                thinkTime = get("thinkTime")?.toIntOrNull()?.takeIf { it in THINK_TIMES } ?: base.thinkTime,
                threads = get("threads")?.toIntOrNull()?.takeIf { it in THREADS } ?: base.threads,
                hashMb = get("hashMb")?.toIntOrNull()?.takeIf { it in HASHES } ?: base.hashMb,
                showEval = get("showEval") == "true",
                chess960 = get("chess960") == "true",
                dark = get("dark") == "true",
                playerName = cleanName(get("playerName")),
            )
        }
    }
}
