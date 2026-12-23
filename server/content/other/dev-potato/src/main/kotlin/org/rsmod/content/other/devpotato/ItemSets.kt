package org.rsmod.content.other.devpotato

import jakarta.inject.Inject
import jakarta.inject.Singleton
import org.rsmod.api.player.protect.ProtectedAccess
import org.rsmod.game.type.enums.EnumTypeList
import org.rsmod.game.type.obj.ObjTypeList

/**
 * Grand Exchange item sets (armour sets and the like), read from the game cache.
 *
 * Enum 1034 maps each set item to another enum; in that enum, key -1 is the set item and keys
 * 0, 1, 2... are the pieces. This is the same data the real "Sets" screen uses.
 */
@Singleton
class ItemSets
@Inject
constructor(private val enumTypes: EnumTypeList, private val objTypes: ObjTypeList) {
    /** Set obj id -> piece obj ids, in order. */
    val sets: Map<Int, List<Int>> by lazy {
        val index = enumTypes.types[SETS_ENUM] ?: return@lazy emptyMap()
        buildMap {
            for ((key, value) in index.primitiveMap) {
                val setId = (key as? Number)?.toInt() ?: continue
                val enumId = (value as? Number)?.toInt() ?: continue
                val parts = enumTypes.types[enumId]?.primitiveMap ?: continue
                val pieces =
                    parts.entries
                        .mapNotNull { (k, v) ->
                            val slot = (k as? Number)?.toInt() ?: return@mapNotNull null
                            val obj = (v as? Number)?.toInt() ?: return@mapNotNull null
                            if (slot < 0) null else slot to obj
                        }
                        .sortedBy { it.first }
                        .map { it.second }
                if (pieces.isNotEmpty()) {
                    put(setId, pieces)
                }
            }
        }
    }

    fun name(id: Int): String = objTypes[id]?.name ?: "item $id"

    /** Lets the player unpack a set they're holding, or pack pieces they hold into a set. */
    suspend fun ProtectedAccess.openSetsMenu(pick: suspend ProtectedAccess.(String, List<String>) -> Int?) {
        val held = inv.mapNotNull { it?.id }.toSet()
        val canUnpack = sets.keys.filter { it in held }
        val canPack = sets.filter { (_, pieces) -> pieces.all { it in held } }.keys.toList()
        if (canUnpack.isEmpty() && canPack.isEmpty()) {
            mes("You aren't holding a set or a full set of pieces. Noted sets need un-noting first.")
            return
        }
        val labels = canUnpack.map { "Unpack: ${name(it)}" } + canPack.map { "Pack: ${name(it)}" }
        val picked = pick("Item sets", labels) ?: return
        if (picked < canUnpack.size) {
            unpack(canUnpack[picked])
        } else {
            pack(canPack[picked - canUnpack.size])
        }
    }

    private fun ProtectedAccess.unpack(setId: Int) {
        val pieces = sets.getValue(setId)
        // The set's own slot frees up, so one fewer free slot is needed.
        if (inv.freeSpace() + 1 < pieces.size) {
            mes("You need ${pieces.size - 1} free inventory slots to unpack ${name(setId)}.")
            return
        }
        invDel(inv, objTypes.getValue(setId), count = 1)
        for (piece in pieces) {
            invAdd(inv, objTypes.getValue(piece), count = 1)
        }
        mes("You unpack the ${name(setId)}.")
    }

    private fun ProtectedAccess.pack(setId: Int) {
        val pieces = sets.getValue(setId)
        for (piece in pieces) {
            invDel(inv, objTypes.getValue(piece), count = 1)
        }
        invAdd(inv, objTypes.getValue(setId), count = 1)
        mes("You pack the pieces into a ${name(setId)}.")
    }

    private companion object {
        const val SETS_ENUM = 1034
    }
}
