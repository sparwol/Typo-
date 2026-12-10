package com.wolfe.typo.util

import android.content.Context

/**
 * The user's protected domains (client domains, brands to compare scanned text against).
 * Stored in app-private storage only. TODO: encrypt at rest (see docs/DESIGN.md).
 */
object ProtectedStore {
    private const val PREFS = "typo"
    private const val KEY = "protected"

    fun parse(raw: String): List<String> =
        raw.split(Regex("[\\s,;]+")).map { it.trim().lowercase() }.filter { it.isNotEmpty() }.distinct()

    fun load(context: Context): List<String> =
        parse(context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY, "") ?: "")

    fun save(context: Context, domains: List<String>) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
            .putString(KEY, domains.joinToString("\n")).apply()
    }
}
