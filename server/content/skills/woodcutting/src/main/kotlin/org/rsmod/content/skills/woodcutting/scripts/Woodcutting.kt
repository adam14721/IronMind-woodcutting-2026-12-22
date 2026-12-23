package org.rsmod.content.skills.woodcutting.scripts

import jakarta.inject.Inject
import org.rsmod.api.config.Constants
import org.rsmod.api.config.locParam
import org.rsmod.api.config.locXpParam
import org.rsmod.api.config.objParam
import org.rsmod.api.config.refs.content
import org.rsmod.api.config.refs.controllers
import org.rsmod.api.config.refs.params
import org.rsmod.api.config.refs.stats
import org.rsmod.api.config.refs.synths
import org.rsmod.api.config.refs.varcons
import org.rsmod.api.controller.vars.intVarCon
import org.rsmod.api.player.output.ClientScripts
import org.rsmod.api.player.protect.ProtectedAccess
import org.rsmod.api.player.righthand
import org.rsmod.api.player.stat.woodcuttingLvl
import org.rsmod.api.random.GameRandom
import org.rsmod.api.repo.controller.ControllerRepository
import org.rsmod.api.repo.loc.LocRepository
import org.rsmod.api.repo.player.PlayerRepository
import org.rsmod.api.script.onAiConTimer
import org.rsmod.api.script.onOpLoc1
import org.rsmod.api.script.onOpLoc3
import org.rsmod.api.script.onOpLocU
import org.rsmod.api.stats.levelmod.InvisibleLevels
import org.rsmod.api.stats.xpmod.XpModifiers
import org.rsmod.api.player.output.UpdateRun
import org.rsmod.content.skills.woodcutting.WoodcuttingTestSettings
import org.rsmod.content.skills.woodcutting.configs.WoodcuttingParams
import org.rsmod.content.skills.woodcutting.configs.felling_axes
import org.rsmod.events.UnboundEvent
import org.rsmod.game.MapClock
import org.rsmod.game.entity.Controller
import org.rsmod.game.entity.Player
import org.rsmod.game.inv.InvObj
import org.rsmod.game.loc.BoundLocInfo
import org.rsmod.game.type.enums.EnumTypeList
import org.rsmod.game.type.enums.find
import org.rsmod.game.type.loc.LocType
import org.rsmod.game.type.loc.LocTypeList
import org.rsmod.game.type.loc.UnpackedLocType
import org.rsmod.game.type.obj.ObjType
import org.rsmod.game.type.obj.ObjTypeList
import org.rsmod.game.type.obj.UnpackedObjType
import org.rsmod.game.type.seq.SeqType
import org.rsmod.map.zone.ZoneKey
import org.rsmod.plugin.scripts.PluginScript
import org.rsmod.plugin.scripts.ScriptContext

// TODO:
// - bird nests
// - axe effects/charges
class Woodcutting
@Inject
constructor(
    private val objTypes: ObjTypeList,
    private val locTypes: LocTypeList,
    private val enumTypes: EnumTypeList,
    private val locRepo: LocRepository,
    private val conRepo: ControllerRepository,
    private val playerRepo: PlayerRepository,
    private val xpMods: XpModifiers,
    private val invisibleLvls: InvisibleLevels,
    private val mapClock: MapClock,
) : PluginScript() {
    private val fellingAxeIds: Set<Int> by lazy { felling_axes.all.map { it.id }.toSet() }

    /** Successful chops per tree while the dev depletion test is on. */
    private val testChops = HashMap<org.rsmod.map.CoordGrid, Int>()

    /** The rolled 1-3 chop limit per tree while the random depletion test is on. */
    private val testLimits = HashMap<org.rsmod.map.CoordGrid, Int>()

    override fun ScriptContext.startup() {
        onOpLoc1(content.tree) { attempt(it.loc, it.type) }
        onOpLoc3(content.tree) { cut(it.loc, it.type) }
        onOpLocU(content.tree, content.woodcutting_axe) { cut(it.loc, it.type) }
        onAiConTimer(controllers.woodcutting_tree_duration) { controller.treeDespawnTick() }
    }

    private fun ProtectedAccess.attempt(tree: BoundLocInfo, type: UnpackedLocType) {
        if (player.woodcuttingLvl < type.treeLevelReq) {
            mes("You need a Woodcutting level of ${type.treeLevelReq} to chop down this tree.")
            return
        }

        if (inv.isFull()) {
            val product = objTypes[type.treeLogs]
            mes("Your inventory is too full to hold any more ${product.name.lowercase()}.")
            soundSynth(synths.pillory_wrong)
            return
        }

        if (actionDelay < mapClock) {
            actionDelay = mapClock + 3
            skillAnimDelay = mapClock + 3
            opLoc1(tree)
        } else {
            val axe = findAxe(player, objTypes)
            if (axe == null) {
                mes("You need an axe to chop down this tree.")
                mes("You do not have an axe which you have the woodcutting level to use.")
                return
            }
            anim(objTypes[axe].axeWoodcuttingAnim)
            spam("You swing your axe at the tree.")
            cut(tree, type)
        }
    }

    private fun ProtectedAccess.cut(tree: BoundLocInfo, type: UnpackedLocType) {
        val axe = findAxe(player, objTypes)
        if (axe == null) {
            mes("You need an axe to chop down this tree.")
            mes("You do not have an axe which you have the woodcutting level to use.")
            return
        }

        if (player.woodcuttingLvl < type.treeLevelReq) {
            mes("You need a Woodcutting level of ${type.treeLevelReq} to chop down this tree.")
            return
        }

        if (inv.isFull()) {
            val product = objTypes[type.treeLogs]
            mes("Your inventory is too full to hold any more ${product.name.lowercase()}.")
            soundSynth(synths.pillory_wrong)
            return
        }

        if (skillAnimDelay <= mapClock) {
            skillAnimDelay = mapClock + 4
            anim(objTypes[axe].axeWoodcuttingAnim)
        }

        var cutLogs = false
        var despawn: Boolean

        if (actionDelay < mapClock) {
            actionDelay = mapClock + 3
        } else if (actionDelay == mapClock) {
            val (low, high) = cutSuccessRates(type, axe, enumTypes)
            cutLogs = statRandom(stats.woodcutting, low, high, invisibleLvls)
        }

        if (type.hasDespawnTimer) {
            treeSwingDespawnTick(tree, type)
            despawn = cutLogs && isTreeDespawnRequired(tree)
        } else {
            despawn = cutLogs && random.of(1, 255) > type.treeDepleteChance
        }

        // Dev tree settings (dev potato): every tree falls after a set or random number of
        // successful chops, in place of the normal depletion rules. Rolled per tree each time it
        // grows back.
        val settings = WoodcuttingTestSettings
        if (settings.logsOverridden) {
            despawn = false
            if (cutLogs) {
                val limit =
                    testLimits.getOrPut(tree.coords) {
                        val lo = settings.logsMin.coerceAtLeast(1)
                        settings.roll(lo, settings.logsMax.coerceAtLeast(lo)) { a, b ->
                            random.of(a, b)
                        }
                    }
                val chops = (testChops[tree.coords] ?: 0) + 1
                testChops[tree.coords] = chops
                despawn = chops >= limit
            }
        }
        var fellChops: Int? = null
        if (despawn) {
            fellChops = testChops.remove(tree.coords)
            testLimits.remove(tree.coords)
        }

        if (cutLogs) {
            val product = objTypes[type.treeLogs]
            var xp = type.treeXp * xpMods.get(player, stats.woodcutting)
            val felling = objTypes[axe].id in fellingAxeIds
            var gatherLog = true
            // Forester's rations with a felling axe: one ration per successful chop, +10% XP,
            // and a 20% chance of no log (OSRS wiki, Forester's ration).
            if (felling && invTotal(inv, felling_axes.forestry_ration) > 0) {
                invDel(inv, felling_axes.forestry_ration)
                xp *= 1.1
                if (random.of(5) == 0) {
                    gatherLog = false
                    spam(
                        "You consume a Forester's ration to fuel a mighty chop. " +
                            "You strike a clean cut without gathering any material."
                    )
                }
            }
            if (gatherLog) {
                spam("You get some ${product.name.lowercase()}.")
                invAdd(inv, product)
                publish(CutLogs(player, tree, product))
            }
            statAdvance(stats.woodcutting, xp)
            rationRunEnergy(felling)
        }

        if (despawn) {
            val respawnTime =
                if (WoodcuttingTestSettings.respawnOverridden) {
                    // Seconds to game ticks (0.6 s each), at least 1 tick.
                    val lo = WoodcuttingTestSettings.respawnSecMin.coerceAtLeast(0)
                    val hi = WoodcuttingTestSettings.respawnSecMax.coerceAtLeast(lo)
                    val seconds = WoodcuttingTestSettings.roll(lo, hi) { a, b -> random.of(a, b) }
                    ((seconds * 10 + 5) / 6).coerceAtLeast(1)
                } else {
                    type.resolveRespawnTime(random)
                }
            WoodcuttingTestSettings.logEvent(
                "tick=${this@Woodcutting.mapClock.cycle}\tfell\t${type.name}\t${tree.coords.x},${tree.coords.z}," +
                    "${tree.coords.level}\tlogs_this_tree=${fellChops ?: "-"}" +
                    "\trespawn_ticks=$respawnTime\trespawn_sec=${"%.1f".format(respawnTime * 0.6)}" +
                    "\tregrows_at_tick=${this@Woodcutting.mapClock.cycle + respawnTime}" +
                    "\tregrows_at=${java.time.LocalDateTime.now().plusNanos(respawnTime * 600_000_000L).withNano(0)}"
            )
            locRepo.change(tree, type.treeStump, respawnTime)
            resetAnim()
            soundSynth(synths.tree_fall_sound)
            sendLocalOverlayLoc(tree, type, respawnTime)
        }

        opLoc3(tree)
    }

    /**
     * Below 90% run energy, a successful chop has a 30% chance to use a Forester's ration and
     * restore 20% run energy (with a felling axe the chop's ration already paid for it).
     */
    private fun ProtectedAccess.rationRunEnergy(felling: Boolean) {
        if (player.runEnergy >= 9000 || random.of(10) >= 3) {
            return
        }
        if (!felling) {
            if (invTotal(inv, felling_axes.forestry_ration) == 0) {
                return
            }
            invDel(inv, felling_axes.forestry_ration)
        } else if (invTotal(inv, felling_axes.forestry_ration) == 0) {
            return
        }
        player.runEnergy = minOf(10_000, player.runEnergy + 2000)
        UpdateRun.energy(player, player.runEnergy)
        if (felling) {
            spam("The Forester's ration restores some of your energy.")
        } else {
            spam("You consume a Forester's ration and feel energised.")
        }
    }

    private fun Controller.treeDespawnTick() {
        val type = locTypes.getValue(treeLocId)
        val tree = locRepo.findExact(coords, type)
        if (tree == null) {
            // Make sure the controller has lived beyond a single tick. Otherwise, we can make an
            // educated guess that there's an oversight allowing the tree to recreate controllers
            // faster than we'd expect. (1 tick intervals in this case)
            // The dev depletion test can fell a tree on its first chop, so skip the check then.
            if (!WoodcuttingTestSettings.logsOverridden) {
                check(mapClock > creationCycle + 1) { "Tree loc deleted faster than expected." }
            }
            conRepo.del(this)
            return
        }

        // If tree is actively being cut down by a player, increment the associated varcon.
        if (treeLastCut == mapClock.cycle - 1) {
            treeActivelyCutTicks++
        } else {
            treeActivelyCutTicks--
        }

        // If the tree has been idle (not cut) for a duration equal to or longer than the time it
        // was actively cut, the controller is no longer needed and can be safely deleted.
        if (treeActivelyCutTicks <= 0) {
            conRepo.del(this)
            return
        }

        // Reset the timer for next tick.
        aiTimer(1)

        // Keep the controller alive.
        resetDuration()
    }

    private fun treeSwingDespawnTick(tree: BoundLocInfo, type: UnpackedLocType) {
        val controller = conRepo.findExact(tree.coords, controllers.woodcutting_tree_duration)
        if (controller != null) {
            check(controller.treeLocId == tree.id) {
                "Controller in coords is not associated with tree: " +
                    "controller=$controller, treeLoc=$tree, treeType=$type"
            }
            controller.treeLastCut = mapClock.cycle
            return
        }

        val spawn = Controller(controllers.woodcutting_tree_duration, tree.coords)
        conRepo.add(spawn, type.treeDespawnTime)

        spawn.treeLocId = tree.id
        spawn.treeLastCut = mapClock.cycle
        spawn.treeActivelyCutTicks = 0
        spawn.aiTimer(1)
    }

    private fun isTreeDespawnRequired(tree: BoundLocInfo): Boolean {
        val controller = conRepo.findExact(tree.coords, controllers.woodcutting_tree_duration)
        return controller != null && controller.treeActivelyCutTicks >= controller.durationStart
    }

    private fun sendLocalOverlayLoc(tree: BoundLocInfo, type: UnpackedLocType, respawnTime: Int) {
        val players = playerRepo.findAll(ZoneKey.from(tree.coords), zoneRadius = 3)
        for (player in players) {
            ClientScripts.addOverlayTimerLoc(
                player = player,
                coords = tree.coords,
                loc = type,
                shape = tree.shape,
                timer = Constants.overlay_timer_woodcutting,
                ticks = respawnTime,
                colour = 16765184,
            )
        }
    }

    data class CutLogs(val player: Player, val tree: BoundLocInfo, val product: ObjType) :
        UnboundEvent

    companion object {
        var Controller.treeActivelyCutTicks: Int by intVarCon(varcons.woodcutting_tree_cut_ticks)
        var Controller.treeLastCut: Int by intVarCon(varcons.woodcutting_tree_last_cut)
        var Controller.treeLocId: Int by intVarCon(varcons.woodcutting_tree_loc)

        val UnpackedObjType.axeWoodcuttingReq: Int by objParam(params.levelrequire)
        val UnpackedObjType.axeWoodcuttingAnim: SeqType by objParam(params.skill_anim)

        val UnpackedLocType.treeLevelReq: Int by locParam(params.levelrequire)
        val UnpackedLocType.treeLogs: ObjType by locParam(params.skill_productitem)
        val UnpackedLocType.treeXp: Double by locXpParam(params.skill_xp)
        val UnpackedLocType.treeStump: LocType by locParam(params.next_loc_stage)
        val UnpackedLocType.treeDespawnTime: Int by locParam(params.despawn_time)
        val UnpackedLocType.treeDepleteChance: Int by locParam(params.deplete_chance)
        val UnpackedLocType.treeRespawnTime: Int by locParam(params.respawn_time)
        val UnpackedLocType.treeRespawnTimeLow: Int by locParam(params.respawn_time_low)
        val UnpackedLocType.treeRespawnTimeHigh: Int by locParam(params.respawn_time_high)

        private val UnpackedLocType.hasDespawnTimer: Boolean
            get() = hasParam(params.despawn_time)

        fun findAxe(player: Player, objTypes: ObjTypeList): InvObj? {
            val worn = player.wornAxe(objTypes)
            val carried = player.carriedAxe(objTypes)
            if (worn != null && carried != null) {
                if (objTypes[worn].axeWoodcuttingReq >= objTypes[carried].axeWoodcuttingReq) {
                    return worn
                }
                return carried
            }
            return worn ?: carried
        }

        private fun Player.wornAxe(objTypes: ObjTypeList): InvObj? {
            val righthand = righthand ?: return null
            return righthand.takeIf { objTypes[it].isUsableAxe(woodcuttingLvl) }
        }

        private fun Player.carriedAxe(objTypes: ObjTypeList): InvObj? {
            return inv.filterNotNull { objTypes[it].isUsableAxe(woodcuttingLvl) }
                .maxByOrNull { objTypes[it].axeWoodcuttingReq }
        }

        private fun UnpackedObjType.isUsableAxe(woodcuttingLevel: Int): Boolean =
            isContentType(content.woodcutting_axe) && woodcuttingLevel >= axeWoodcuttingReq

        private fun UnpackedLocType.resolveRespawnTime(random: GameRandom): Int {
            val fixed = treeRespawnTime
            if (fixed > 0) {
                return fixed
            }
            return random.of(treeRespawnTimeLow, treeRespawnTimeHigh)
        }

        fun cutSuccessRates(
            treeType: UnpackedLocType,
            axe: InvObj,
            enumTypes: EnumTypeList,
        ): Pair<Int, Int> {
            val axes = treeType.param(WoodcuttingParams.success_rates)
            val rates = enumTypes[axes].find(axe)
            val low = rates shr 16
            val high = rates and 0xFFFF
            return low to high
        }
    }
}
