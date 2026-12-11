"""Chinese Remainder error-correcting code over glyph-variant integers (FontCode, section 5).

Each carrier letter c has s_c distinguishable glyph variants, so it can carry an integer
in [0, s_c). Take blocks of n=5 letters whose capacities are pairwise coprime moduli
p_1..p_5 (in practice the letter's capacity is lowered to the nearest coprime value).
The block message m < p_a*p_b*p_c (the three smallest moduli) is stored as residues
r_i = m mod p_i. Any 3 residues recover m (CRT), so with n=5,k=3 the decoder can
correct one wrongly recognized glyph: try each 3-subset, keep the m consistent with the
most residues.

This is the part of FontCode that is deterministic math, and is fully testable without
the CNN glyph recognizer or the font-manifold generator.
"""
from __future__ import annotations

from itertools import combinations
from math import gcd, prod


def coprime_moduli(capacities: list[int]) -> list[int]:
    """Greedily lower each capacity to the largest value coprime with all earlier ones."""
    out: list[int] = []
    for cap in capacities:
        p = cap
        while p > 1 and any(gcd(p, q) != 1 for q in out):
            p -= 1
        if p < 2:
            raise ValueError(f"cannot find coprime modulus <= {cap}")
        out.append(p)
    return out


def block_capacity_bits(moduli: list[int], k: int = 3) -> int:
    return prod(sorted(moduli)[:k]).bit_length() - 1  # floor(log2(prod))


def crt(residues: list[int], moduli: list[int]) -> int:
    big = prod(moduli)
    x = 0
    for r, p in zip(residues, moduli):
        m = big // p
        x += r * m * pow(m, -1, p)
    return x % big


def encode(m: int, moduli: list[int], k: int = 3) -> list[int]:
    if not 0 <= m < prod(sorted(moduli)[:k]):
        raise ValueError("message does not fit block")
    return [m % p for p in moduli]


def decode(residues: list[int], moduli: list[int], k: int = 3) -> tuple[int, int]:
    """Return (message, residues_that_agreed). Corrects up to n-k-? errors by consensus."""
    limit = prod(sorted(moduli)[:k])
    best = (-1, -1)
    for idx in combinations(range(len(moduli)), k):
        m = crt([residues[i] for i in idx], [moduli[i] for i in idx])
        if m >= limit:
            continue
        agree = sum(1 for r, p in zip(residues, moduli) if m % p == r)
        if agree > best[1]:
            best = (m, agree)
    if best[0] < 0:
        raise ValueError("uncorrectable block")
    return best
