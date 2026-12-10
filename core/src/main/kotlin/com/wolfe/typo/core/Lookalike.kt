package com.wolfe.typo.core

import java.text.Normalizer

/**
 * Lookalike-domain analysis: homoglyphs, bitsquatting, transpositions and friends.
 * Port of reference/typo_ref/lookalike.py; keep the two in lockstep (same test cases).
 * Requires Kotlin >= 1.5 (lowercase(), Char.code).
 */
object Lookalike {

    // lookalike -> ASCII it imitates. TODO: load UTS #39 confusables.txt instead.
    val CONFUSABLES: Map<Char, Char> = mapOf(
        'а' to 'a', 'е' to 'e', 'о' to 'o', 'р' to 'p', 'с' to 'c', 'х' to 'x', 'у' to 'y',
        'і' to 'i', 'ј' to 'j', 'ѕ' to 's', 'ԁ' to 'd', 'ɡ' to 'g', 'һ' to 'h', 'ӏ' to 'l',
        'ԛ' to 'q', 'ԝ' to 'w', 'ո' to 'n',
        'α' to 'a', 'ο' to 'o', 'ν' to 'v', 'ρ' to 'p', 'τ' to 't', 'υ' to 'u', 'ι' to 'i',
        'ɑ' to 'a', 'ƅ' to 'b', 'ɩ' to 'i', 'ɭ' to 'l', 'ʋ' to 'v', 'ƽ' to 's',
        '０' to '0', '１' to '1', 'ǀ' to 'l', 'І' to 'i', 'Ӏ' to 'l', 'О' to 'o', 'Ο' to 'o'
    )
    private val SEQUENCE_CONFUSIONS = listOf("rn" to "m", "vv" to "w", "cl" to "d", "cj" to "g", "nn" to "m")
    private val CHAR_CONFUSIONS = mapOf('0' to 'o', '1' to 'l', 'l' to 'i', '5' to 's', '3' to 'e')
    val DOMAIN_CHARS: Set<Char> = (('a'..'z') + ('0'..'9') + '-').toSet()

    data class Finding(val technique: String, val imitates: String, val severity: Int, val detail: String = "")

    data class Report(val candidate: String, val findings: List<Finding>) {
        val score: Int get() = findings.maxOfOrNull { it.severity } ?: 0
    }

    fun scriptsOf(label: String): Set<Character.UnicodeScript> =
        label.codePoints().toArray()
            .filter { Character.isLetter(it) }
            .map { Character.UnicodeScript.of(it) }
            .toSet()

    fun mixedScript(label: String): Set<Character.UnicodeScript> =
        scriptsOf(label).let { if (it.size > 1) it else emptySet() }

    fun skeleton(s: String): String {
        var t = Normalizer.normalize(s, Normalizer.Form.NFKC).lowercase()
        t = t.map { CONFUSABLES[it] ?: it }.joinToString("")
        for ((seq, rep) in SEQUENCE_CONFUSIONS) t = t.replace(seq, rep)
        return t.map { CHAR_CONFUSIONS[it] ?: it }.joinToString("")
    }

    fun bitflips(label: String): Set<String> {
        val out = HashSet<String>()
        for (i in label.indices) {
            val ch = label[i]
            for (bit in 0 until 8) {
                val f = (ch.code xor (1 shl bit)).toChar().lowercaseChar()
                if (f in DOMAIN_CHARS && f != ch) out += label.substring(0, i) + f + label.substring(i + 1)
            }
        }
        return out
    }

    fun transpositions(label: String): Set<String> =
        (0 until label.length - 1)
            .filter { label[it] != label[it + 1] }
            .map { label.substring(0, it) + label[it + 1] + label[it] + label.substring(it + 2) }
            .toSet()

    fun omissions(label: String): Set<String> =
        label.indices.map { label.removeRange(it, it + 1) }.filter { it.isNotEmpty() }.toSet()

    fun repetitions(label: String): Set<String> =
        label.indices.map { label.substring(0, it) + label[it] + label.substring(it) }.toSet()

    fun homoglyphVariants(label: String, maxSubs: Int = 2): Set<String> {
        val rev = HashMap<String, MutableList<String>>()
        for ((k, v) in CONFUSABLES) rev.getOrPut(v.toString()) { mutableListOf() }.add(k.toString())
        for ((seq, rep) in SEQUENCE_CONFUSIONS) rev.getOrPut(rep) { mutableListOf() }.add(seq)
        var results: Set<String> = setOf(label)
        repeat(maxSubs) {
            val next = HashSet<String>()
            for (w in results) for (i in w.indices) {
                for (alt in rev[w[i].toString()] ?: emptyList<String>()) {
                    next += w.substring(0, i) + alt + w.substring(i + 1)
                }
            }
            results = results + next
        }
        return results - label
    }

    fun damerauLevenshtein(a: String, b: String): Int {
        val d = Array(a.length + 1) { IntArray(b.length + 1) }
        for (i in 0..a.length) d[i][0] = i
        for (j in 0..b.length) d[0][j] = j
        for (i in 1..a.length) for (j in 1..b.length) {
            val cost = if (a[i - 1] == b[j - 1]) 0 else 1
            d[i][j] = minOf(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
            if (i > 1 && j > 1 && a[i - 1] == b[j - 2] && a[i - 2] == b[j - 1]) {
                d[i][j] = minOf(d[i][j], d[i - 2][j - 2] + 1)
            }
        }
        return d[a.length][b.length]
    }

    private fun label(domain: String): String {
        val parts = domain.trim().lowercase().trimEnd('.').split(".")
        return if (parts.size >= 2) parts[parts.size - 2] else parts[0]
    }

    fun analyze(candidate: String, protectedDomains: List<String>): Report {
        val findings = ArrayList<Finding>()
        val cl = label(candidate)
        for (prot in protectedDomains) {
            val pl = label(prot)
            if (cl == pl) {
                if (candidate.trim().lowercase() != prot.trim().lowercase()) {
                    findings += Finding("tld-swap", pl, 3, "same label, different TLD")
                }
                continue
            }
            val ms = mixedScript(cl)
            val nonAscii = cl.any { it.code > 127 }
            if (skeleton(cl) == skeleton(pl)) {
                findings += Finding(if (nonAscii) "homoglyph" else "ascii-confusion", pl,
                    if (nonAscii) 5 else 4, "visual skeleton matches")
                if (ms.isNotEmpty()) findings += Finding("mixed-script", pl, 5, ms.map { it.name }.sorted().joinToString("+"))
                continue
            }
            if (cl in bitflips(pl)) findings += Finding("bitsquat", pl, 4, "single bit flip")
            if (cl in transpositions(pl)) findings += Finding("transposition", pl, 4, "adjacent swap")
            if (cl in omissions(pl)) findings += Finding("omission", pl, 3, "dropped character")
            if (cl in repetitions(pl)) findings += Finding("repetition", pl, 3, "doubled character")
            if (findings.isEmpty() && pl.length >= 5 && damerauLevenshtein(cl, pl) == 1) {
                findings += Finding("edit-distance-1", pl, 2)
            }
        }
        return Report(candidate, findings)
    }

    fun generate(protectedDomain: String): Map<String, Set<String>> {
        val pl = label(protectedDomain)
        return mapOf(
            "bitsquat" to bitflips(pl), "transposition" to transpositions(pl),
            "omission" to omissions(pl), "repetition" to repetitions(pl),
            "homoglyph" to homoglyphVariants(pl)
        )
    }
}
