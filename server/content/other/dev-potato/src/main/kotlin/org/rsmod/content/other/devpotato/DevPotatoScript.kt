package org.rsmod.content.other.devpotato

import com.github.michaelbull.logging.InlineLogger
import org.rsmod.content.skills.woodcutting.WoodcuttingTestSettings
import jakarta.inject.Inject
import org.rsmod.api.config.refs.interfaces
import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.Paths
import org.rsmod.api.player.protect.ProtectedAccess
import org.rsmod.api.player.stat.PlayerSkillXP
import org.rsmod.api.player.stat.statAdd
import org.rsmod.api.player.stat.statAdvance
import org.rsmod.api.player.stat.statBase
import org.rsmod.api.player.stat.statRestore
import org.rsmod.api.player.stat.statRestoreAll
import org.rsmod.api.player.ui.PlayerInterfaceUpdates
import org.rsmod.api.repo.npc.NpcRepository
import org.rsmod.api.script.onGameStartup
import org.rsmod.api.script.onOpHeld1
import org.rsmod.api.script.onOpHeld2
import org.rsmod.api.script.onOpHeld3
import org.rsmod.api.script.onOpHeld4
import org.rsmod.game.entity.Npc
import org.rsmod.game.entity.npc.NpcMode
import org.rsmod.game.stat.PlayerSkillXPTable
import org.rsmod.game.stat.PlayerStatMap
import org.rsmod.game.type.npc.NpcType
import org.rsmod.game.type.npc.NpcTypeList
import org.rsmod.game.type.npc.UnpackedNpcType
import org.rsmod.game.type.obj.ObjTypeList
import org.rsmod.game.type.stat.StatTypeList
import org.rsmod.game.type.stat.UnpackedStatType
import org.rsmod.map.CoordGrid
import org.rsmod.plugin.scripts.PluginScript
import org.rsmod.plugin.scripts.ScriptContext
import org.rsmod.routefinder.collision.CollisionFlagMap

/**
 * Local-server admin menu on the rotten potato, like the Jmod potato.
 *
 * Each right-click option on the potato is a category (Player, Items, Teleport, NPCs; Drop still
 * drops it). To add something, add one [Action] line to the right category below: a label and
 * what it does. A category with one action runs it straight away; more than four pages itself.
 * The option names come from [DevPotatoObjEditor].
 */
class DevPotatoScript
@Inject
constructor(
    private val npcRepo: NpcRepository,
    private val statTypes: StatTypeList,
    private val objTypes: ObjTypeList,
    private val npcTypes: NpcTypeList,
    private val collision: CollisionFlagMap,
) : PluginScript() {
    private val logger = InlineLogger()

    private class Action(val label: String, val run: suspend ProtectedAccess.() -> Unit)

    /** Op 1, also the left-click option. */
    private val playerMenu: List<Action> =
        listOf(
            Action("Open bank") { openBank() },
            Action("Restore stats + heal") { restoreStats() },
            Action("Set stats + profiles") { statsMenu() },
            Action("Max all stats (99)") { maxStats() },
            Action("Show my position") { showPosition() },
            Action("Tree settings") { treeSettings() },
        )

    /** Op 2. */
    private val itemsMenu: List<Action> =
        listOf(
            Action("Spawn item (search list)") { spawnFromSearch() },
            Action("Spawn again (recent items)") { spawnRecent() },
            Action("Fill inventory: redwood logs") { fillInv() },
            Action("Empty inventory (keeps potato)") { emptyInv() },
        )

    /** Op 3. */
    private val teleportMenu: List<Action> =
        listOf(Action("Teleport (search)") { teleportSearch() })

    /** Op 4. */
    private val npcsMenu: List<Action> =
        listOf(
            Action("Spawn NPC (search)") { spawnNpcSearch() },
            Action("Remove nearest spawned NPC") { removeNearestNpc() },
            Action("Spawn 2 birds (1 hour)") { spawnBirds() },
        )

    override fun ScriptContext.startup() {
        // Op 5 (Drop) is left alone, so the potato can still be dropped.
        onOpHeld1(potato_objs.rotten_potato) { openMenu("Player", playerMenu) }
        onOpHeld2(potato_objs.rotten_potato) { openMenu("Items", itemsMenu) }
        onOpHeld3(potato_objs.rotten_potato) { openMenu("Teleport", teleportMenu) }
        onOpHeld4(potato_objs.rotten_potato) { openMenu("NPCs", npcsMenu) }
        onGameStartup {
            loadSavedNpcs()
            try {
                WoodcuttingTestSettings.load()
                val s = WoodcuttingTestSettings
                logger.info { "Dev potato: tree settings logs=${s.describeLogs()} respawn=${s.describeRespawn()} seed=${s.seed} logEvents=${s.logEvents}" }
            } catch (e: Exception) {
                logger.error(e) { "Dev potato: couldn't load tree settings" }
            }
        }
    }

    private suspend fun ProtectedAccess.openMenu(title: String, actions: List<Action>) {
        if (actions.size == 1) {
            actions[0].run(this)
            return
        }
        val picked = pickOption("Dev potato: $title", actions.map { it.label }) ?: return
        actions[picked].run(this)
    }

    /**
     * Tree settings for testing: logs per tree, respawn time (fixed or random), an optional random
     * seed, and event logging. Server-wide, saved to .data/dev-potato/tree-settings.properties so
     * they survive restarts.
     */
    private suspend fun ProtectedAccess.treeSettings() {
        val s = WoodcuttingTestSettings
        while (true) {
            val labels =
                listOf(
                    "Logs per tree: ${s.describeLogs()}",
                    "Respawn time: ${s.describeRespawn()}",
                    "Random seed: ${if (s.seed == 0L) "off" else s.seed.toString()}",
                    "Event logging: ${if (s.logEvents) "on" else "off"}",
                    "Reset all to normal",
                )
            when (pickOption("Dev potato: Tree settings", labels) ?: return) {
                0 -> treeLogsSetting()
                1 -> treeRespawnSetting()
                2 -> treeSeedSetting()
                3 -> {
                    s.logEvents = !s.logEvents
                    mes(
                        if (s.logEvents) "Tree events now go to ${s.EVENTS_FILE}."
                        else "Tree event logging is off."
                    )
                }
                else -> {
                    s.logsMin = 0
                    s.logsMax = 0
                    s.respawnSecMin = 0
                    s.respawnSecMax = 0
                    s.seed = 0
                    s.logEvents = false
                    mes("Trees are back to normal live rules.")
                }
            }
            s.save()
        }
    }

    private suspend fun ProtectedAccess.treeLogsSetting() {
        val s = WoodcuttingTestSettings
        val fixed = listOf(1, 2, 3, 5, 10)
        val labels =
            listOf("Normal (live rules)") + fixed.map { "Fixed: $it log${if (it == 1) "" else "s"}" } +
                listOf("Random: 1-3 logs", "Random: choose min and max")
        val picked = pickOption("Logs before a tree falls (now: ${s.describeLogs()})", labels) ?: return
        when {
            picked == 0 -> {
                s.logsMin = 0
                s.logsMax = 0
            }
            picked <= fixed.size -> {
                s.logsMin = fixed[picked - 1]
                s.logsMax = fixed[picked - 1]
            }
            picked == fixed.size + 1 -> {
                s.logsMin = 1
                s.logsMax = 3
            }
            else -> {
                val lo = countDialog("Fewest logs before a tree falls (1 or more):").coerceAtLeast(1)
                val hi = countDialog("Most logs before a tree falls:").coerceAtLeast(lo)
                s.logsMin = lo
                s.logsMax = hi
            }
        }
        mes("Logs per tree: ${s.describeLogs()}. Trees roll a new number each time they grow back.")
    }

    private suspend fun ProtectedAccess.treeRespawnSetting() {
        val s = WoodcuttingTestSettings
        val fixed = listOf(3, 6, 9, 12, 15)
        val labels =
            listOf("Normal (live rules)") + fixed.map { "Fixed: $it seconds" } +
                listOf("Fixed: choose seconds", "Random: choose min and max")
        val picked = pickOption("Respawn time (now: ${s.describeRespawn()})", labels) ?: return
        when {
            picked == 0 -> {
                s.respawnSecMin = 0
                s.respawnSecMax = 0
            }
            picked <= fixed.size -> {
                s.respawnSecMin = fixed[picked - 1]
                s.respawnSecMax = fixed[picked - 1]
            }
            picked == fixed.size + 1 -> {
                val sec = countDialog("Seconds before a tree grows back:").coerceAtLeast(1)
                s.respawnSecMin = sec
                s.respawnSecMax = sec
            }
            else -> {
                val lo = countDialog("Shortest respawn, in seconds:").coerceAtLeast(1)
                val hi = countDialog("Longest respawn, in seconds:").coerceAtLeast(lo)
                s.respawnSecMin = lo
                s.respawnSecMax = hi
            }
        }
        mes("Respawn time: ${s.describeRespawn()} (rounded to 0.6 second game ticks).")
    }

    private suspend fun ProtectedAccess.treeSeedSetting() {
        val s = WoodcuttingTestSettings
        val labels = listOf("Off (normal randomness)", "Set a seed number", "Restart the same seed")
        when (pickOption("Random seed (now: ${if (s.seed == 0L) "off" else s.seed})", labels) ?: return) {
            0 -> {
                s.seed = 0
                mes("Random seed off.")
            }
            1 -> {
                s.seed = countDialog("Seed number (any number above 0):").coerceAtLeast(1).toLong()
                mes("Seed ${s.seed} set: the logs and respawn rolls now repeat in the same order.")
            }
            else -> {
                s.restartSeed()
                mes("Seed ${s.seed} restarted from the beginning.")
            }
        }
    }

    /** Opens the bank from anywhere, the same way a bank booth does. */
    private fun ProtectedAccess.openBank() {
        ifOpenMainSidePair(main = interfaces.bank_main, side = interfaces.bank_side)
    }

    /* ---------- Items ---------- */

    /** Last few items each player spawned, newest first. Kept in memory until a restart. */
    private val recentSpawns = HashMap<String, ArrayDeque<Pair<Int, Int>>>()

    /** Opens the game's item search box (like the Grand Exchange), then asks how many. */
    private suspend fun ProtectedAccess.spawnFromSearch() {
        val picked =
            objDialog(
                "Spawn which item?",
                stockMarketRestriction = false,
                enumRestriction = potato_enums.spawnable,
            )
        // Backstop in case the client still has an old item list: turn a bank placeholder or
        // noted copy into the real item, and refuse anything without a name.
        val type =
            when {
                picked.isPlaceholder -> objTypes[picked.placeholderlink]
                picked.isCert -> objTypes[picked.certlink]
                else -> picked
            }
        if (type == null || type.name.isBlank() || type.name == "null") {
            mes("That item can't be spawned. Try another one.")
            return
        }
        val count = countDialog("How many ${type.name}?")
        if (count <= 0) {
            return
        }
        spawnObj(type.id, count)
    }

    private suspend fun ProtectedAccess.spawnRecent() {
        val recent = recentSpawns[player.username].orEmpty().take(4)
        if (recent.isEmpty()) {
            mes("Nothing spawned yet. Use \"Spawn item\" first.")
            return
        }
        val labels = recent.map { (id, count) -> "${objTypes.getValue(id).name} x $count" }
        val picked = pickOption("Spawn again", labels) ?: return
        val (id, count) = recent[picked]
        spawnObj(id, count)
    }

    /**
     * Puts [count] of an item in the inventory. If that many won't fit and the item can be
     * noted, it comes noted instead.
     */
    private fun ProtectedAccess.spawnObj(id: Int, count: Int) {
        val type = objTypes.getValue(id)
        val fits = type.isStackable || count <= inv.freeSpace()
        val noted = !fits && type.canCert
        val result = invAdd(inv, type, count = count, strict = false, cert = noted)
        val added = result.completed()
        val note = if (noted) " (noted, as $count wouldn't fit)" else ""
        if (added < count) {
            mes("Spawned ${type.name} x $added$note. Not enough space for the rest.")
        } else {
            mes("Spawned ${type.name} x $added$note.")
        }

        val history = recentSpawns.getOrPut(player.username) { ArrayDeque() }
        history.removeAll { it.first == id }
        history.addFirst(id to count)
        while (history.size > 4) {
            history.removeLast()
        }
    }

    private fun ProtectedAccess.fillInv() {
        invAdd(inv, potato_objs.redwood_logs, count = inv.size, strict = false)
        mes("Filled your inventory with redwood logs.")
    }

    private fun ProtectedAccess.emptyInv() {
        for (slot in inv.indices) {
            val obj = inv[slot] ?: continue
            if (obj.id != potato_objs.rotten_potato.id) {
                val type = objTypes[obj.id] ?: continue
                invDel(inv, type, count = obj.count, slot = slot, strict = false)
            }
        }
        mes("Emptied your inventory, apart from the potato.")
    }

    /* ---------- NPCs ---------- */

    /** NPCs spawned from the potato, so they can be removed again. Value is true if saved. */
    private val potatoNpcs = LinkedHashMap<Npc, Boolean>()

    private suspend fun ProtectedAccess.spawnNpcSearch() {
        val query = stringDialog("NPC search (e.g. clerk, banker, goblin):").trim()
        if (query.isEmpty()) {
            return
        }
        val words = query.lowercase().split(Regex("\\s+"))
        val matches =
            npcTypes.values
                .filter { it.name.isNotBlank() && it.name != "null" }
                .filter { type ->
                    val text = "${type.name} ${type.internalName ?: ""}".lowercase()
                    words.all { it in text }
                }
                .sortedWith(compareBy({ it.name.lowercase() }, { it.id }))
        if (matches.isEmpty()) {
            mes("No NPCs found for \"$query\".")
            return
        }
        val shown = matches.take(MAX_NPC_RESULTS)
        if (matches.size > shown.size) {
            mes("${matches.size} NPCs match \"$query\"; showing the first $MAX_NPC_RESULTS. Try more words.")
        }
        val labels = shown.map { npcLabel(it) }
        val picked = pickOption("NPCs: $query", labels) ?: return
        val type = shown[picked]

        val keep =
            choice3(
                "Keep it after restarts", KEEP_SAVED,
                "Until the server restarts", KEEP_SESSION,
                "For 1 hour", KEEP_HOUR,
                "How long should it stay?",
            )
        val npc = Npc(type, coords)
        when (keep) {
            KEEP_SAVED -> {
                npcRepo.add(npc, Int.MAX_VALUE)
                saveNpc(type, coords)
                potatoNpcs[npc] = true
                mes("Spawned ${type.name}. It's saved and will be here after restarts.")
            }
            KEEP_SESSION -> {
                npcRepo.add(npc, Int.MAX_VALUE)
                potatoNpcs[npc] = false
                mes("Spawned ${type.name} until the server restarts.")
            }
            else -> {
                npcRepo.add(npc, HOUR_TICKS)
                potatoNpcs[npc] = false
                mes("Spawned ${type.name} for 1 hour.")
            }
        }
    }

    private fun npcLabel(type: UnpackedNpcType): String {
        val level = if (type.vislevel > 0) " (lvl ${type.vislevel})" else ""
        return "${type.name}$level - ${type.internalName ?: type.id}"
    }

    private fun ProtectedAccess.removeNearestNpc() {
        // Timed spawns that already expired lose their slot.
        potatoNpcs.keys.removeAll { !it.isSlotAssigned }
        val here = coords
        val nearest =
            potatoNpcs.keys
                .filter { it.coords.level == here.level }
                .minByOrNull { it.coords.chebyshev(here) }
        if (nearest == null || nearest.coords.chebyshev(here) > REMOVE_RANGE) {
            mes("No potato-spawned NPC within $REMOVE_RANGE tiles.")
            return
        }
        val saved = potatoNpcs.remove(nearest) == true
        if (saved) {
            unsaveNpc(nearest.type.id, nearest.spawnCoords)
        }
        npcRepo.del(nearest, Int.MAX_VALUE)
        mes("Removed ${nearest.type.name}${if (saved) " and its saved spawn" else ""}.")
    }

    private fun CoordGrid.chebyshev(other: CoordGrid): Int =
        maxOf(kotlin.math.abs(x - other.x), kotlin.math.abs(z - other.z))

    private fun ProtectedAccess.spawnBirds() {
        spawnStillNpc(potato_npcs.jungle_bird_green, coords.translate(1, 1))
        spawnStillNpc(potato_npcs.jungle_bird_blue, coords.translate(-1, 1))
        mes("Spawned 2 jungle birds for 1 hour. Hit each once to make it fight back.")
    }

    private fun spawnStillNpc(type: NpcType, at: CoordGrid) {
        val npc = Npc(npcTypes.getValue(type.id), at)
        npc.mode = NpcMode.None
        npcRepo.add(npc, HOUR_TICKS)
        potatoNpcs[npc] = false
    }

    /* Saved NPC spawns: one line per NPC in .data/dev-potato/npc-spawns.tsv */

    private fun saveNpc(type: UnpackedNpcType, at: CoordGrid) {
        Files.createDirectories(SPAWNS_FILE.parent)
        val line = "${type.id}\t${at.x}\t${at.z}\t${at.level}\t${type.internalName ?: type.name}\n"
        Files.writeString(
            SPAWNS_FILE,
            line,
            java.nio.file.StandardOpenOption.CREATE,
            java.nio.file.StandardOpenOption.APPEND,
        )
    }

    private fun unsaveNpc(id: Int, at: CoordGrid) {
        if (!Files.exists(SPAWNS_FILE)) {
            return
        }
        val prefix = "$id\t${at.x}\t${at.z}\t${at.level}\t"
        val lines = Files.readAllLines(SPAWNS_FILE)
        val index = lines.indexOfFirst { it.startsWith(prefix) }
        if (index >= 0) {
            lines.removeAt(index)
            Files.write(SPAWNS_FILE, lines)
        }
    }

    private fun loadSavedNpcs() {
        if (!Files.exists(SPAWNS_FILE)) {
            return
        }
        var count = 0
        for (line in Files.readAllLines(SPAWNS_FILE)) {
            val cols = line.split('\t')
            if (cols.size < 4) continue
            val id = cols[0].toIntOrNull() ?: continue
            val x = cols[1].toIntOrNull() ?: continue
            val z = cols[2].toIntOrNull() ?: continue
            val level = cols[3].toIntOrNull() ?: continue
            val type = npcTypes[id] ?: continue
            val npc = Npc(type, CoordGrid(x, z, level))
            npcRepo.add(npc, Int.MAX_VALUE)
            potatoNpcs[npc] = true
            count++
        }
        logger.info { "Dev potato: spawned $count saved NPCs from $SPAWNS_FILE" }
    }

    /* ---------- Teleports ---------- */

    private fun ProtectedAccess.teleport(dest: CoordGrid) {
        telejump(dest)
        mes("Teleported to $dest.")
    }

    /**
     * Asks for a search word, then lists matching teleports (spells, jewellery, tablets, capes,
     * fairy rings, spirit trees and minigame teleports) from teleports.tsv.
     */
    private suspend fun ProtectedAccess.teleportSearch() {
        val query = stringDialog("Teleport search (e.g. glory, ape, fairy ring):").trim()
        if (query.isEmpty()) {
            return
        }
        val words = query.lowercase().split(Regex("\\s+"))
        val matches = teleports.filter { tele -> words.all { it in tele.name.lowercase() } }
        // Destinations newer than this server's game version have no map, so hide them.
        val available = matches.filter { it.isOnMap() }
        val hidden = matches.size - available.size
        if (available.isEmpty()) {
            val why = if (hidden > 0) " ($hidden are in areas this server's map doesn't have)" else ""
            mes("No teleports found for \"$query\"$why.")
            return
        }
        if (hidden > 0) {
            mes("$hidden matching teleports were hidden: their areas aren't on this server's map.")
        }
        val picked = pickOption("Teleports: $query", available.map { it.name }) ?: return
        val tele = available[picked]
        telejump(tele.coords)
        mes("Teleported: ${tele.name}.")
    }

    private fun Teleport.isOnMap(): Boolean =
        collision.isZoneAllocated(coords.x, coords.z, coords.level)

    private class Teleport(val name: String, val coords: CoordGrid)

    /** Loaded once from teleports.tsv (columns: x, z, level, name). */
    private val teleports: List<Teleport> by lazy {
        val stream =
            DevPotatoScript::class.java.getResourceAsStream("teleports.tsv")
                ?: return@lazy emptyList()
        stream.bufferedReader().useLines { lines ->
            lines
                .filter { it.isNotBlank() && !it.startsWith("#") }
                .mapNotNull { line ->
                    val cols = line.split('\t')
                    if (cols.size < 4) return@mapNotNull null
                    val x = cols[0].toIntOrNull() ?: return@mapNotNull null
                    val z = cols[1].toIntOrNull() ?: return@mapNotNull null
                    val level = cols[2].toIntOrNull() ?: return@mapNotNull null
                    Teleport(cols[3], CoordGrid(x, z, level))
                }
                .toList()
        }
    }

    /* ---------- Stats and misc ---------- */

    private fun ProtectedAccess.restoreStats() {
        player.statRestoreAll(statTypes.values)
        mes("Stats restored to your base levels.")
    }

    private fun ProtectedAccess.maxStats() {
        val xp = PlayerSkillXPTable.getXPFromLevel(99)
        for (stat in statTypes.values) {
            val delta = xp - player.statMap.getXP(stat)
            if (delta > 0) {
                player.statAdvance(stat, delta.toDouble(), rate = 1.0, globalRate = 1.0)
            }
        }
        player.statRestoreAll(statTypes.values)
        mes("All stats are now at least 99.")
    }

    private val statProfiles = StatProfiles(Paths.get(".data", "dev-potato", "stat-profiles.tsv"))

    /** Skills the player can set, by name. */
    private val skillsByName: Map<String, UnpackedStatType> by lazy {
        statTypes.values.filter { !it.unreleased }.sortedBy { it.id }.associateBy { it.displayName }
    }

    /** Set stats by typing them, or save and load named sets of stats (stats only, no items). */
    private suspend fun ProtectedAccess.statsMenu() {
        val labels =
            listOf(
                "Set stats (type them)",
                "Load a profile",
                "Save my stats as a profile",
                "Delete a profile",
            )
        when (pickOption("Dev potato: Stats", labels) ?: return) {
            0 -> typeStats()
            1 -> loadProfile()
            2 -> saveProfile()
            else -> deleteProfile()
        }
    }

    private suspend fun ProtectedAccess.typeStats() {
        val text = stringDialog("Set stats (e.g. woodcutting 50, or: all 1, wc 50):")
        val requests =
            try {
                StatText.parse(text, skillsByName.keys.toList())
            } catch (e: IllegalArgumentException) {
                mes(e.message ?: "Couldn't read that.")
                return
            }
        // Later entries win, so "all 1, wc 50" works.
        val levels = requests.associate { it.skill to it.level }
        applyStats(
            levels.mapValues { (skill, level) ->
                val minLevel = skillsByName.getValue(skill).minLevel
                PlayerSkillXPTable.getFineXPFromLevel(level.coerceAtLeast(minLevel))
            }
        )
        val same = levels.values.distinct().singleOrNull()
        val summary =
            when {
                levels.size == 1 -> {
                    val stat = skillsByName.getValue(levels.keys.first())
                    "${stat.displayName} is now ${player.statBase(stat)}"
                }
                levels.size == skillsByName.size && same != null -> "All stats are now $same"
                else -> "Set ${levels.size} stats"
            }
        mes("$summary. To undo, load \"$UNDO_PROFILE\".")
    }

    private suspend fun ProtectedAccess.loadProfile() {
        val profiles = statProfiles.load()
        if (profiles.isEmpty()) {
            mes("No profiles saved yet. Set your stats, then use \"Save my stats as a profile\".")
            return
        }
        val names = profiles.keys.toList()
        val name = names[pickOption("Load which profile?", names) ?: return]
        applyStats(profiles.getValue(name))
        mes("Loaded profile \"$name\".")
    }

    private suspend fun ProtectedAccess.saveProfile() {
        val existing = statProfiles.load().keys
        val name = StatProfiles.cleanName(stringDialog("Name for this profile (e.g. ai start):"), existing)
        if (name.isEmpty() || name.equals(UNDO_PROFILE, ignoreCase = true)) {
            mes("Pick a different name.")
            return
        }
        if (name in existing && !choice2("Replace it", true, "Cancel", false, "\"$name\" already exists")) {
            return
        }
        statProfiles.put(name, currentStats())
        mes("Saved your stats as \"$name\".")
    }

    private suspend fun ProtectedAccess.deleteProfile() {
        val names = statProfiles.load().keys.toList()
        if (names.isEmpty()) {
            mes("No profiles saved yet.")
            return
        }
        val name = names[pickOption("Delete which profile?", names) ?: return]
        // A single profile already gets a yes/cancel choice from pickOption.
        if (names.size > 1 && !choice2("Delete it", true, "Cancel", false, "Delete \"$name\"?")) {
            return
        }
        statProfiles.remove(name)
        mes("Deleted profile \"$name\".")
    }

    private fun ProtectedAccess.currentStats(): Map<String, Int> =
        skillsByName.mapValues { (_, stat) -> player.statMap.getFineXP(stat) }

    /** Sets the XP (in tenths) and level of each skill, up or down, keeping the old stats first. */
    private fun ProtectedAccess.applyStats(fineXpBySkill: Map<String, Int>) {
        statProfiles.put(UNDO_PROFILE, currentStats())
        for ((skill, savedXp) in fineXpBySkill) {
            val stat = skillsByName[skill] ?: continue
            val minXp = PlayerSkillXPTable.getFineXPFromLevel(stat.minLevel)
            val fineXp = savedXp.coerceIn(minXp, PlayerStatMap.MAX_FINE_XP)
            val level = PlayerSkillXPTable.getLevelFromFineXP(fineXp).coerceAtMost(stat.maxLevel)
            player.statMap.setFineXP(stat, fineXp)
            player.statMap.setBaseLevel(stat, level.toByte())
            player.statRestore(stat)
            // Adding 0 sends the new XP to the client even if the level didn't change.
            player.statAdd(stat, constant = 0, percent = 0)
        }
        player.appearance.combatLevel = PlayerSkillXP.calculateCombatLevel(player)
        PlayerInterfaceUpdates.updateCombatLevel(player)
    }

    private fun ProtectedAccess.showPosition() {
        val c = coords
        mes("You are at ${c.x}, ${c.z}, level ${c.level}.")
        mes("::tele ${c.level} ${c.x / 64} ${c.z / 64} ${c.x % 64} ${c.z % 64}")
    }

    private companion object {
        const val HOUR_TICKS = 6000
        const val MAX_NPC_RESULTS = 40
        const val REMOVE_RANGE = 10
        const val UNDO_PROFILE = "Before last change"
        const val KEEP_SAVED = 0
        const val KEEP_SESSION = 1
        const val KEEP_HOUR = 2

        val SPAWNS_FILE: Path = Paths.get(".data", "dev-potato", "npc-spawns.tsv")
    }
}
