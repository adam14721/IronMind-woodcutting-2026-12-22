package org.rsmod.content.other.devpotato

import org.rsmod.api.type.builders.enums.EnumBuilder
import org.rsmod.api.type.refs.enums.EnumReferences
import org.rsmod.api.type.refs.obj.ObjReferences
import org.rsmod.game.type.obj.ObjType

internal typealias potato_enums = DevPotatoEnums

/**
 * Real items the potato's item search offers. The list in spawnable-objs.txt leaves out objs named
 * "null", noted copies, bank placeholders and other template copies, which the client's search
 * would otherwise show but which can't be used. Rebuild it with `tools\build_spawnable_objs.py`.
 */
object DevPotatoSpawnableObjs : ObjReferences() {
    val all: List<ObjType> =
        DevPotatoSpawnableObjs::class
            .java
            .getResourceAsStream("spawnable-objs.txt")
            ?.bufferedReader()
            ?.useLines { lines -> lines.map(String::trim).filter(String::isNotEmpty).toList() }
            .orEmpty()
            .map { find(it) }
}

object DevPotatoEnums : EnumReferences() {
    val spawnable = find<ObjType, Boolean>("dev_potato_spawnable_objs")
}

/** Sent to the client, which uses it to filter the item search box. Needs `packCache`. */
internal object DevPotatoEnumBuilder : EnumBuilder() {
    init {
        build<ObjType, Boolean>("dev_potato_spawnable_objs") {
            transmit = true
            for (obj in DevPotatoSpawnableObjs.all) {
                this[obj] = true
            }
        }
    }
}
