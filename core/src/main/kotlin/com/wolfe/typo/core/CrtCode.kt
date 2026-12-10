package com.wolfe.typo.core

import java.math.BigInteger

/** Chinese Remainder error-correcting code over glyph-variant integers. Port of crt_code.py. */
object CrtCode {

    private fun gcd(a: Long, b: Long): Long = if (b == 0L) a else gcd(b, a % b)

    fun coprimeModuli(capacities: List<Int>): List<Long> {
        val out = ArrayList<Long>()
        for (cap in capacities) {
            var p = cap.toLong()
            while (p > 1 && out.any { gcd(p, it) != 1L }) p--
            require(p >= 2) { "cannot find coprime modulus <= $cap" }
            out += p
        }
        return out
    }

    private fun smallestProduct(moduli: List<Long>, k: Int): BigInteger =
        moduli.sorted().take(k).fold(BigInteger.ONE) { acc, p -> acc.multiply(BigInteger.valueOf(p)) }

    fun blockCapacityBits(moduli: List<Long>, k: Int = 3): Int = smallestProduct(moduli, k).bitLength() - 1

    fun crt(residues: List<Long>, moduli: List<Long>): BigInteger {
        val big = moduli.fold(BigInteger.ONE) { acc, p -> acc.multiply(BigInteger.valueOf(p)) }
        var x = BigInteger.ZERO
        for ((r, p) in residues.zip(moduli)) {
            val bp = BigInteger.valueOf(p)
            val m = big.divide(bp)
            x = x.add(BigInteger.valueOf(r).multiply(m).multiply(m.modInverse(bp)))
        }
        return x.mod(big)
    }

    fun encode(m: BigInteger, moduli: List<Long>, k: Int = 3): List<Long> {
        require(m.signum() >= 0 && m < smallestProduct(moduli, k)) { "message does not fit block" }
        return moduli.map { m.mod(BigInteger.valueOf(it)).toLong() }
    }

    /** Returns (message, number of residues that agree with it). */
    fun decode(residues: List<Long>, moduli: List<Long>, k: Int = 3): Pair<BigInteger, Int> {
        val limit = smallestProduct(moduli, k)
        var best: Pair<BigInteger, Int>? = null
        for (idx in combinations(moduli.size, k)) {
            val m = crt(idx.map { residues[it] }, idx.map { moduli[it] })
            if (m >= limit) continue
            val agree = residues.indices.count { m.mod(BigInteger.valueOf(moduli[it])).toLong() == residues[it] }
            if (best == null || agree > best.second) best = m to agree
        }
        return best ?: throw IllegalArgumentException("uncorrectable block")
    }

    private fun combinations(n: Int, k: Int): List<List<Int>> {
        val out = ArrayList<List<Int>>()
        fun rec(start: Int, cur: List<Int>) {
            if (cur.size == k) { out += cur; return }
            for (i in start until n) rec(i + 1, cur + i)
        }
        rec(0, emptyList())
        return out
    }
}
