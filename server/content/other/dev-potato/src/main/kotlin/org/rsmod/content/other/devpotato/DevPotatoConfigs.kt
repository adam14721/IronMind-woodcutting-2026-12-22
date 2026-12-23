package org.rsmod.content.other.devpotato

import org.rsmod.api.config.refs.params
import org.rsmod.api.type.editors.obj.ObjEditor
import org.rsmod.api.type.refs.npc.NpcReferences
import org.rsmod.api.type.refs.obj.ObjReferences

internal typealias potato_objs = DevPotatoObjs

internal typealias potato_npcs = DevPotatoNpcs

object DevPotatoObjs : ObjReferences() {
    val rotten_potato = find("rotten_potato")
    val redwood_logs = find("redwood_logs")
}

/**
 * Renames the potato's right-click options to the menu categories in [DevPotatoScript]. Changing
 * these needs `gradlew packCache` before the server starts, so the client gets the new names.
 */
internal object DevPotatoObjEditor : ObjEditor() {
    init {
        edit(potato_objs.rotten_potato) {
            iop1 = "Player"
            iop2 = "Items"
            iop3 = "Teleport"
            iop4 = "NPCs"
            // Can't be deposited; the bank says so and leaves it in the inventory.
            param[params.no_bank] = 1
        }
    }
}

object DevPotatoNpcs : NpcReferences() {
    val jungle_bird_green = find("mm_jungle_bird_green")
    val jungle_bird_blue = find("mm_jungle_bird_blue")
    val ge_clerk_1 = find("ge_clerk_1")
    val ge_clerk_2 = find("ge_clerk_2")
    val ge_clerk_3 = find("ge_clerk_3")
    val ge_clerk_4 = find("ge_clerk_4")

    val ge_clerks
        get() = listOf(ge_clerk_1, ge_clerk_2, ge_clerk_3, ge_clerk_4)
}
