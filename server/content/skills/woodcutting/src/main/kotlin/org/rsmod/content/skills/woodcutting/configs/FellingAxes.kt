package org.rsmod.content.skills.woodcutting.configs

import org.rsmod.api.config.refs.content
import org.rsmod.api.config.refs.params
import org.rsmod.api.type.editors.obj.ObjEditor
import org.rsmod.api.type.refs.obj.ObjReferences
import org.rsmod.api.type.refs.seq.SeqReferences
import org.rsmod.game.type.obj.ObjType
import org.rsmod.game.type.seq.SeqType

internal typealias felling_axes = FellingAxes

/**
 * Forestry felling axes. They chop at the same rates as the regular axe of the same metal; with
 * Forester's rations in the inventory they give +10% XP (see Woodcutting.applyRations).
 */
object FellingAxes : ObjReferences() {
    val bronze = find("bronze_axe_2h")
    val iron = find("iron_axe_2h")
    val steel = find("steel_axe_2h")
    val black = find("black_axe_2h")
    val mithril = find("mithril_axe_2h")
    val adamant = find("adamant_axe_2h")
    val rune = find("rune_axe_2h")
    val dragon = find("dragon_axe_2h")
    val crystal = find("crystal_axe_2h")
    val crystal_inactive = find("crystal_axe_2h_inactive")
    val third_age = find("3a_axe_2h")

    val forestry_ration = find("forestry_ration")

    val all: List<ObjType>
        get() =
            listOf(
                bronze,
                iron,
                steel,
                black,
                mithril,
                adamant,
                rune,
                dragon,
                crystal,
                crystal_inactive,
                third_age,
            )
}

internal object FellingAxeSeqs : SeqReferences() {
    val bronze = find("forestry_2h_axe_chopping_bronze")
    val iron = find("forestry_2h_axe_chopping_iron")
    val steel = find("forestry_2h_axe_chopping_steel")
    val black = find("forestry_2h_axe_chopping_black")
    val mithril = find("forestry_2h_axe_chopping_mithril")
    val adamant = find("forestry_2h_axe_chopping_adamant")
    val rune = find("forestry_2h_axe_chopping_rune")
    val dragon = find("forestry_2h_axe_chopping_dragon")
    val crystal = find("forestry_2h_axe_chopping_crystal")
    val crystal_inactive = find("forestry_2h_axe_chopping_crystal_inactive")
    val third_age = find("forestry_2h_axe_chopping_3a")
}

internal object FellingAxeEditor : ObjEditor() {
    init {
        axe(felling_axes.bronze, FellingAxeSeqs.bronze, 1)
        axe(felling_axes.iron, FellingAxeSeqs.iron, 1)
        axe(felling_axes.steel, FellingAxeSeqs.steel, 6)
        axe(felling_axes.black, FellingAxeSeqs.black, 11)
        axe(felling_axes.mithril, FellingAxeSeqs.mithril, 21)
        axe(felling_axes.adamant, FellingAxeSeqs.adamant, 31)
        axe(felling_axes.rune, FellingAxeSeqs.rune, 41)
        axe(felling_axes.dragon, FellingAxeSeqs.dragon, 61)
        axe(felling_axes.crystal, FellingAxeSeqs.crystal, 71)
        axe(felling_axes.crystal_inactive, FellingAxeSeqs.crystal_inactive, 71)
        axe(felling_axes.third_age, FellingAxeSeqs.third_age, 65)
    }

    private fun axe(type: ObjType, anim: SeqType, level: Int) {
        edit(type) {
            contentGroup = content.woodcutting_axe
            param[params.skill_anim] = anim
            param[params.levelrequire] = level
        }
    }
}
