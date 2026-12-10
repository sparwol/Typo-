package com.wolfe.typo.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.IDN

class ScannerTest {
    private val prot = listOf("paypal.com", "microsoft.com")

    @Test fun extractsUrlHostEmailDomainAndBareDomain() {
        val c = Extractor.candidates("Go to https://paypal.com/login, mail bob@microsoft.com or see example.org.")
        assertEquals(listOf("paypal.com", "microsoft.com", "example.org"), c)
    }

    @Test fun doesNotTreatEmailLocalPartAsDomain() {
        assertEquals(listOf("x.com"), Extractor.candidates("john.smith@x.com"))
    }

    @Test fun stripsInvisibleCharactersThatHideADomain() {
        val sneaky = "pay​pal.com"           // zero-width space inside
        assertTrue(Extractor.hasInvisibleCharacters(sneaky))
        assertEquals(listOf("paypal.com"), Extractor.candidates(sneaky))
    }

    @Test fun decodesPunycodeToUnicodeSoHomoglyphsAreVisible() {
        val ace = IDN.toASCII("pаypal.com")        // Cyrillic а
        assertTrue(ace.startsWith("xn--"))
        assertEquals(listOf("pаypal.com"), Extractor.candidates("visit $ace now"))
    }

    @Test fun scanFlagsLookalikesAndIgnoresGenuineAndUnrelated() {
        val text = "Visit https://pаypal.com/login or email bob@rnicrosoft.com. Legit: paypal.com, example.org"
        val hits = Scanner.scan(text, prot)
        assertEquals(setOf("pаypal.com", "rnicrosoft.com"), hits.map { it.candidate }.toSet())
        assertEquals(5, hits.first().report.score)        // homoglyph ranks first
        assertFalse(hits.any { it.candidate == "paypal.com" || it.candidate == "example.org" })
    }

    @Test fun scanOfPunycodeHomographFindsIt() {
        val ace = IDN.toASCII("pаypal.com")
        assertEquals(1, Scanner.scan("click $ace", prot).size)
    }

    @Test fun emptyProtectedListScansNothing() = assertTrue(Scanner.scan("paypa1.com", emptyList()).isEmpty())
}
