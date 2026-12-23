package org.rsmod.content.skills.woodcutting

import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.Paths
import java.util.Properties

/**
 * Dev-only tree settings, set from the dev potato ("Tree settings"). Saved to
 * `.data/dev-potato/tree-settings.properties`, so they survive a server restart.
 *
 * Every pair is min..max. 0..0 means "normal" (the tree's own live values). min == max is a fixed
 * value; min < max rolls a random value in that range.
 */
object WoodcuttingTestSettings {
    /** Successful chops before a tree falls. Rolled per tree each time it grows back. */
    @Volatile var logsMin: Int = 0
    @Volatile var logsMax: Int = 0

    /** Seconds before a fallen tree grows back. Rolled each time a tree falls. */
    @Volatile var respawnSecMin: Int = 0
    @Volatile var respawnSecMax: Int = 0

    /** 0 = no seed (game random). Otherwise the logs and respawn rolls repeat for the same seed. */
    @Volatile var seed: Long = 0
        set(value) {
            field = value
            seeded = if (value != 0L) java.util.Random(value) else null
        }

    @Volatile private var seeded: java.util.Random? = null

    /** Writes tree fell / will grow back lines to [EVENTS_FILE] and the server log. */
    @Volatile var logEvents: Boolean = false

    val EVENTS_FILE: Path = Paths.get(".data", "dev-potato", "tree-events.log")

    /** Random whole number in lo..hi: from the seed when set, else from [fallback]. */
    fun roll(lo: Int, hi: Int, fallback: (Int, Int) -> Int): Int {
        if (hi <= lo) return lo
        val r = seeded ?: return fallback(lo, hi)
        synchronized(r) { return lo + r.nextInt(hi - lo + 1) }
    }

    /** Starts the seeded sequence again from the beginning (same seed). */
    fun restartSeed() {
        seed = seed
    }

    fun logEvent(line: String) {
        if (!logEvents) return
        val stamped = "${java.time.LocalDateTime.now().withNano(0)}\t$line"
        try {
            Files.createDirectories(EVENTS_FILE.parent)
            Files.writeString(
                EVENTS_FILE,
                stamped + System.lineSeparator(),
                java.nio.file.StandardOpenOption.CREATE,
                java.nio.file.StandardOpenOption.APPEND,
            )
        } catch (_: Exception) {
            // Logging is a test aid; never let it break woodcutting.
        }
    }

    val logsOverridden: Boolean
        get() = logsMax > 0

    val respawnOverridden: Boolean
        get() = respawnSecMax > 0

    val FILE: Path = Paths.get(".data", "dev-potato", "tree-settings.properties")

    fun describeLogs(): String =
        when {
            !logsOverridden -> "normal"
            logsMin == logsMax -> "$logsMin log${if (logsMin == 1) "" else "s"}"
            else -> "random $logsMin-$logsMax logs"
        }

    fun describeRespawn(): String =
        when {
            !respawnOverridden -> "normal"
            respawnSecMin == respawnSecMax -> "$respawnSecMin sec"
            else -> "random $respawnSecMin-$respawnSecMax sec"
        }

    fun load() {
        if (!Files.exists(FILE)) {
            return
        }
        val p = Properties()
        Files.newBufferedReader(FILE).use { p.load(it) }
        logsMin = p.getProperty("logs_min", "0").toIntOrNull() ?: 0
        logsMax = p.getProperty("logs_max", "0").toIntOrNull() ?: 0
        respawnSecMin = p.getProperty("respawn_sec_min", "0").toIntOrNull() ?: 0
        respawnSecMax = p.getProperty("respawn_sec_max", "0").toIntOrNull() ?: 0
        seed = p.getProperty("seed", "0").toLongOrNull() ?: 0
        logEvents = p.getProperty("log_events", "false").toBoolean()
    }

    fun save() {
        Files.createDirectories(FILE.parent)
        val p = Properties()
        p.setProperty("logs_min", logsMin.toString())
        p.setProperty("logs_max", logsMax.toString())
        p.setProperty("respawn_sec_min", respawnSecMin.toString())
        p.setProperty("respawn_sec_max", respawnSecMax.toString())
        p.setProperty("seed", seed.toString())
        p.setProperty("log_events", logEvents.toString())
        Files.newBufferedWriter(FILE).use { p.store(it, "Dev potato tree settings (0 = normal)") }
    }
}
