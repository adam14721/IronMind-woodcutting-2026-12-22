package org.rsmod.content.other.devpotato

import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.StandardCopyOption

/** One "skill level" pair typed by the player, e.g. "woodcutting 50". */
internal data class StatRequest(val skill: String, val level: Int)

/**
 * Reads text like "woodcutting 50", "wc 50, attack 70" or "all 1". [skills] are the full skill
 * names. Part of a name works if only one skill starts with it.
 */
internal object StatText {
    const val ALL = "all"

    private val aliases =
        mapOf(
            "att" to "attack",
            "str" to "strength",
            "def" to "defence",
            "defense" to "defence",
            "range" to "ranged",
            "hp" to "hitpoints",
            "con" to "construction",
            "wc" to "woodcutting",
            "fm" to "firemaking",
            "rc" to "runecraft",
            "runecrafting" to "runecraft",
        )

    fun findSkill(text: String, skills: List<String>): String? {
        val word = text.trim().lowercase()
        val name = aliases[word] ?: word
        if (name.isEmpty()) {
            return null
        }
        val exact = skills.firstOrNull { it.equals(name, ignoreCase = true) }
        return exact ?: skills.filter { it.startsWith(name, ignoreCase = true) }.singleOrNull()
    }

    /** @throws IllegalArgumentException with a message for the player if any part is wrong. */
    fun parse(text: String, skills: List<String>): List<StatRequest> {
        val parts = text.split(',').map { it.trim() }.filter { it.isNotEmpty() }
        require(parts.isNotEmpty()) { "Type a skill and a level, like: woodcutting 50" }
        return parts.flatMap { part ->
            val words = part.split(Regex("\\s+"))
            val level = words.last().toIntOrNull()
            require(words.size >= 2 && level != null) {
                "Couldn't read \"$part\". Type a skill and a level, like: woodcutting 50"
            }
            require(level in 1..99) { "Levels go from 1 to 99, not $level." }
            val name = words.dropLast(1).joinToString(" ")
            if (name.equals(ALL, ignoreCase = true)) {
                skills.map { StatRequest(it, level) }
            } else {
                val skill = requireNotNull(findSkill(name, skills)) { "No single skill matches \"$name\"." }
                listOf(StatRequest(skill, level))
            }
        }
    }
}

/**
 * Saved sets of stats: profile name to (skill name to XP in tenths). One line per profile in
 * [file], so profiles survive a restart and work on any account.
 */
internal class StatProfiles(private val file: Path) {
    fun load(): Map<String, Map<String, Int>> {
        if (!Files.exists(file)) {
            return emptyMap()
        }
        val profiles = LinkedHashMap<String, Map<String, Int>>()
        for (line in Files.readAllLines(file)) {
            val cols = line.split('\t')
            if (cols.size < 2 || cols[0].isBlank()) continue
            profiles[cols[0]] =
                cols
                    .drop(1)
                    .mapNotNull { col ->
                        val xp = col.substringAfter('=', "").toIntOrNull() ?: return@mapNotNull null
                        col.substringBefore('=') to xp
                    }
                    .toMap()
        }
        return profiles
    }

    fun put(name: String, stats: Map<String, Int>) {
        write(load() + (name to stats))
    }

    fun remove(name: String) {
        write(load() - name)
    }

    private fun write(profiles: Map<String, Map<String, Int>>) {
        Files.createDirectories(file.toAbsolutePath().parent)
        val lines =
            profiles.map { (name, stats) ->
                (listOf(name) + stats.map { (skill, xp) -> "$skill=$xp" }).joinToString("\t")
            }
        // Write a new file and swap it in, so a crash can't leave half a file.
        val temp = file.resolveSibling("${file.fileName}.tmp")
        Files.write(temp, lines)
        Files.move(temp, file, StandardCopyOption.REPLACE_EXISTING)
    }

    companion object {
        const val MAX_NAME = 30

        /** Trims the name and drops tabs and line breaks. Matches an existing name in any case. */
        fun cleanName(text: String, existing: Set<String>): String {
            val name = text.replace(Regex("\\s+"), " ").trim().take(MAX_NAME).trim()
            return existing.firstOrNull { it.equals(name, ignoreCase = true) } ?: name
        }
    }
}
