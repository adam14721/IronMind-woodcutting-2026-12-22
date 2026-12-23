package org.rsmod.content.other.devpotato

import jakarta.inject.Inject
import org.rsmod.api.player.protect.ProtectedAccess
import org.rsmod.api.script.onOpNpc1
import org.rsmod.api.script.onOpNpc2
import org.rsmod.api.script.onOpNpc3
import org.rsmod.api.script.onOpNpc4
import org.rsmod.api.script.onOpNpc5
import org.rsmod.game.entity.Npc
import org.rsmod.plugin.scripts.PluginScript
import org.rsmod.plugin.scripts.ScriptContext

/**
 * Grand Exchange clerks: "Sets" packs and unpacks item sets. The Exchange itself isn't built on
 * this server, so the other options just say so. Talk-to offers the sets too.
 */
class GeClerkScript @Inject constructor(private val itemSets: ItemSets) : PluginScript() {
    override fun ScriptContext.startup() {
        for (clerk in potato_npcs.ge_clerks) {
            onOpNpc1(clerk) { handle(it.npc, 1) }
            onOpNpc2(clerk) { handle(it.npc, 2) }
            onOpNpc3(clerk) { handle(it.npc, 3) }
            onOpNpc4(clerk) { handle(it.npc, 4) }
            onOpNpc5(clerk) { handle(it.npc, 5) }
        }
    }

    private suspend fun ProtectedAccess.handle(npc: Npc, op: Int) {
        val label = npc.type.op.getOrNull(op - 1)?.lowercase() ?: ""
        when {
            "sets" in label -> sets()
            "talk" in label -> talk(npc)
            else -> mes("The Grand Exchange isn't available on this server yet. Try \"Sets\".")
        }
    }

    private suspend fun ProtectedAccess.talk(npc: Npc) {
        startDialogue(npc) {
            chatNpc(happy, "Welcome to the Grand Exchange. I can pack or unpack item sets for you.")
        }
        sets()
    }

    private suspend fun ProtectedAccess.sets() {
        with(itemSets) { openSetsMenu { title, labels -> pickOption(title, labels) } }
    }
}
