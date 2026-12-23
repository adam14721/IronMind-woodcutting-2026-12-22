package org.rsmod.content.other.devpotato

import org.rsmod.api.player.protect.ProtectedAccess

private const val PAGE_SIZE = 4
private const val NEXT_PAGE = -1
private const val CLOSE = -2
private const val MAX_LABEL = 60

/**
 * Shows [labels] as chat options, four at a time with a "More..." option to page through.
 * Returns the index of the picked label, or null if the player closes it.
 */
internal suspend fun ProtectedAccess.pickOption(title: String, labels: List<String>): Int? {
    if (labels.isEmpty()) {
        return null
    }
    if (labels.size == 1) {
        val ok = choice2(labels[0].take(MAX_LABEL), true, "Cancel", false, title)
        return if (ok) 0 else null
    }
    var page = 0
    val pageCount = (labels.size + PAGE_SIZE - 1) / PAGE_SIZE
    while (true) {
        val start = page * PAGE_SIZE
        val shown = (start until minOf(start + PAGE_SIZE, labels.size)).toList()
        val names = shown.map { labels[it].take(MAX_LABEL) }.toMutableList()
        val results = shown.toMutableList()
        if (pageCount > 1) {
            names += if (page + 1 < pageCount) "More... (${page + 1}/$pageCount)" else "Back to start"
            results += NEXT_PAGE
        }
        if (names.size < 2) {
            names += "Close"
            results += CLOSE
        }
        val selected =
            when (names.size) {
                2 -> choice2(names[0], results[0], names[1], results[1], title)
                3 -> choice3(names[0], results[0], names[1], results[1], names[2], results[2], title)
                4 ->
                    choice4(
                        names[0], results[0], names[1], results[1],
                        names[2], results[2], names[3], results[3], title,
                    )
                else ->
                    choice5(
                        names[0], results[0], names[1], results[1], names[2], results[2],
                        names[3], results[3], names[4], results[4], title,
                    )
            }
        when (selected) {
            CLOSE -> return null
            NEXT_PAGE -> page = (page + 1) % pageCount
            else -> return selected
        }
    }
}
