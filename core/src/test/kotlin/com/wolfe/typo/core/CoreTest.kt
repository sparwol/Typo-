package com.wolfe.typo.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.math.BigInteger
import java.util.Random

/** Mirrors reference/test_ref.py case for case. */
class CoreTest {
    private val protectedList = listOf("paypal.com", "microsoft.com", "deer-brook.com")
    private fun tech(c: String) = Lookalike.analyze(c, protectedList).findings.map { it.technique }.toSet()

    @Test fun homoglyph() = assertTrue("homoglyph" in tech("pаypal.com"))      // Cyrillic а
    @Test fun mixedScript() = assertTrue("mixed-script" in tech("pаypal.com"))
    @Test fun rnForM() = assertTrue("ascii-confusion" in tech("rnicrosoft.com"))
    @Test fun bitsquat() = assertTrue("bitsquat" in tech("pcypal.com"))
    @Test fun transposition() = assertTrue("transposition" in tech("paypla.com"))
    @Test fun omission() = assertTrue("omission" in tech("paypl.com"))
    @Test fun tldSwap() = assertTrue("tld-swap" in tech("paypal.co"))
    @Test fun genuineScoresZero() = assertEquals(0, Lookalike.analyze("paypal.com", protectedList).score)
    @Test fun unrelatedScoresZero() = assertEquals(0, Lookalike.analyze("example.org", protectedList).score)

    @Test fun bitflipsAreValidAndContainExpected() {
        val flips = Lookalike.bitflips("paypal")
        assertTrue(flips.all { s -> s.all { it in Lookalike.DOMAIN_CHARS } })
        assertTrue("pcypal" in flips)
    }

    @Test fun everythingGeneratedIsFlagged() {
        for ((kind, vs) in Lookalike.generate("paypal.com")) {
            for (v in vs.take(50)) {
                assertTrue("$kind $v", Lookalike.analyze("$v.com", listOf("paypal.com")).score > 0)
            }
        }
    }

    @Test fun crtCorrectsOneMisreadGlyph() {
        val mods = CrtCode.coprimeModuli(listOf(30, 28, 26, 25, 23))
        val cap = CrtCode.blockCapacityBits(mods)
        val rng = Random(1)
        repeat(300) {
            val m = BigInteger(cap, rng)
            val r = CrtCode.encode(m, mods)
            val bad = r.toMutableList()
            val i = rng.nextInt(5)
            bad[i] = (bad[i] + 1 + rng.nextInt((mods[i] - 1).toInt())) % mods[i]
            assertEquals(m, CrtCode.decode(bad, mods).first)
        }
    }
}
