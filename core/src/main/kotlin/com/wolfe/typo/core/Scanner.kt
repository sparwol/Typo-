package com.wolfe.typo.core

import java.net.IDN
import java.text.Normalizer

/** Pulls domain-like tokens (bare domains, URL hosts, email domains) out of free text such as OCR output. */
object Extractor {
    // zero-width, bidi controls, BOM, soft hyphen: invisible in rendered text, but they change a string's identity
    private val INVISIBLES = Regex("[\\u200B-\\u200F\\u202A-\\u202E\\u2060-\\u2064\\uFEFF\\u00AD]")

    // labels of letters/digits/hyphens (any script), joined by dots, ending in an alphabetic TLD.
    // Not preceded by a label character; not followed by one or by '@' (so "john.smith@x.com" yields x.com only).
    private val DOMAIN = Regex(
        "(?<![\\p{L}\\p{N}.-])" +
            "((?:[\\p{L}\\p{N}](?:[\\p{L}\\p{N}-]{0,61}[\\p{L}\\p{N}])?\\.)+[\\p{L}]{2,24})" +
            "(?![\\p{L}\\p{N}@-])"
    )

    fun hasInvisibleCharacters(text: String): Boolean = INVISIBLES.containsMatchIn(text)

    /** Distinct candidates, in order of appearance, NFKC-normalized, lowercased, punycode decoded. */
    fun candidates(text: String): List<String> {
        val cleaned = Normalizer.normalize(INVISIBLES.replace(text, ""), Normalizer.Form.NFKC)
        return DOMAIN.findAll(cleaned)
            .map { decode(it.groupValues[1].lowercase()) }
            .distinct()
            .toList()
    }

    private fun decode(domain: String): String =
        try { IDN.toUnicode(domain) } catch (e: Exception) { domain }
}

/** Extract candidates from text and report those that imitate a protected domain. */
object Scanner {
    data class Hit(val candidate: String, val report: Lookalike.Report)

    fun scan(text: String, protectedDomains: List<String>): List<Hit> {
        if (protectedDomains.isEmpty()) return emptyList()
        return Extractor.candidates(text)
            .map { Hit(it, Lookalike.analyze(it, protectedDomains)) }
            .filter { it.report.score > 0 }
            .sortedByDescending { it.report.score }
    }
}
