"""Lookalike-domain / lookalike-text analysis: homoglyphs, bitsquatting, transpositions.

Two directions, same primitives:
  * analyze(candidate, protected)  -> what is this string imitating, and how?   (scanner)
  * generate(protected)            -> permutation set for authorized exposure
                                      assessment / takedown watchlists           (lab)

Pure stdlib. The confusables table is deliberately small and hand-curated; the Kotlin
port should load the full Unicode confusables.txt (UTS #39) as an asset instead.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

# --- homoglyphs -------------------------------------------------------------------
# lookalike char -> ASCII it imitates (subset of UTS #39 + common multi-char tricks)
CONFUSABLES = {
    # Cyrillic
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x", "у": "y",
    "і": "i", "ј": "j", "ѕ": "s", "ԁ": "d", "ɡ": "g", "һ": "h", "ӏ": "l",
    "ԛ": "q", "ԝ": "w", "ո": "n",
    # Greek
    "α": "a", "ο": "o", "ν": "v", "ρ": "p", "τ": "t", "υ": "u", "ι": "i",
    # Latin lookalikes / IPA
    "ɑ": "a", "ƅ": "b", "ɩ": "i", "ɭ": "l", "ʋ": "v", "ƽ": "s",
    # digits & punctuation lookalikes
    "０": "0", "１": "1", "ǀ": "l", "І": "i", "Ӏ": "l", "О": "o", "Ο": "o",
}
# ASCII-only visual confusions that survive IDN rules ("rn"->"m", "vv"->"w", "0"->"o" ...)
SEQUENCE_CONFUSIONS = [("rn", "m"), ("vv", "w"), ("cl", "d"), ("cj", "g"), ("nn", "m")]
CHAR_CONFUSIONS = {"0": "o", "1": "l", "l": "i", "5": "s", "3": "e"}  # folded one way

DOMAIN_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789-")


def script_of(ch: str) -> str:
    try:
        return unicodedata.name(ch).split()[0]  # LATIN, CYRILLIC, GREEK, ...
    except ValueError:
        return "UNKNOWN"


def mixed_script(label: str) -> set[str]:
    scripts = {script_of(c) for c in label if c.isalpha()}
    return scripts if len(scripts) > 1 else set()


def skeleton(s: str) -> str:
    """Fold to a visual skeleton: NFKC, lowercase, confusables, ASCII confusions."""
    s = unicodedata.normalize("NFKC", s).lower()
    s = "".join(CONFUSABLES.get(c, c) for c in s)
    for seq, rep in SEQUENCE_CONFUSIONS:
        s = s.replace(seq, rep)
    return "".join(CHAR_CONFUSIONS.get(c, c) for c in s)


# --- bitsquatting -----------------------------------------------------------------
def bitflips(label: str) -> set[str]:
    """Every string reachable by flipping one bit of one character, that is still a valid
    DNS label character set (DNS is case-insensitive, so case-only flips are dropped)."""
    out = set()
    for i, ch in enumerate(label):
        for bit in range(8):
            flipped = chr(ord(ch) ^ (1 << bit))
            f = flipped.lower()
            if f in DOMAIN_CHARS and f != ch:
                out.add(label[:i] + f + label[i + 1:])
    return out


# --- transpositions & friends -----------------------------------------------------
def transpositions(label: str) -> set[str]:
    return {
        label[:i] + label[i + 1] + label[i] + label[i + 2:]
        for i in range(len(label) - 1)
        if label[i] != label[i + 1]
    }


def omissions(label: str) -> set[str]:
    return {label[:i] + label[i + 1:] for i in range(len(label))} - {""}


def repetitions(label: str) -> set[str]:
    return {label[:i] + label[i] + label[i:] for i in range(len(label))}


def homoglyph_variants(label: str, max_subs: int = 2) -> set[str]:
    """ASCII->lookalike substitutions (single and double), including rn/m style sequences."""
    rev: dict[str, list[str]] = {}
    for k, v in CONFUSABLES.items():
        rev.setdefault(v, []).append(k)
    for seq, rep in SEQUENCE_CONFUSIONS:
        rev.setdefault(rep, []).append(seq)
    results = {label}
    for _ in range(max_subs):
        nxt = set()
        for w in results:
            for i, ch in enumerate(w):
                for alt in rev.get(ch, []):
                    nxt.add(w[:i] + alt + w[i + 1:])
        results |= nxt
    results.discard(label)
    return results


def damerau_levenshtein(a: str, b: str) -> int:
    d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        d[i][0] = i
    for j in range(len(b) + 1):
        d[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


# --- analysis ---------------------------------------------------------------------
@dataclass
class Finding:
    technique: str          # homoglyph | mixed-script | bitsquat | transposition | omission | ...
    imitates: str           # which protected label
    severity: int           # 1 (weak) .. 5 (near-certain imitation)
    detail: str = ""


@dataclass
class Report:
    candidate: str
    findings: list[Finding] = field(default_factory=list)

    @property
    def score(self) -> int:
        return max((f.severity for f in self.findings), default=0)


def _label(domain: str) -> str:
    parts = domain.strip().lower().rstrip(".").split(".")
    return parts[-2] if len(parts) >= 2 else parts[0]


def analyze(candidate: str, protected: list[str]) -> Report:
    """Compare a candidate domain/string against protected domains/brands."""
    rep = Report(candidate)
    cl = _label(candidate)
    for prot in protected:
        pl = _label(prot)
        if cl == pl and candidate.strip().lower() != prot.strip().lower():
            rep.findings.append(Finding("tld-swap", pl, 3, "same label, different TLD"))
            continue
        if cl == pl:
            continue  # the real thing
        ms = mixed_script(cl)
        non_ascii = any(ord(c) > 127 for c in cl)
        if skeleton(cl) == skeleton(pl):
            tech = "homoglyph" if non_ascii else "ascii-confusion"
            sev = 5 if non_ascii else 4
            rep.findings.append(Finding(tech, pl, sev, "visual skeleton matches"))
            if ms:
                rep.findings.append(Finding("mixed-script", pl, 5, "+".join(sorted(ms))))
            continue
        if cl in bitflips(pl):
            rep.findings.append(Finding("bitsquat", pl, 4, "single bit flip"))
        if cl in transpositions(pl):
            rep.findings.append(Finding("transposition", pl, 4, "adjacent swap"))
        if cl in omissions(pl):
            rep.findings.append(Finding("omission", pl, 3, "dropped character"))
        if cl in repetitions(pl):
            rep.findings.append(Finding("repetition", pl, 3, "doubled character"))
        if not rep.findings and len(pl) >= 5 and damerau_levenshtein(cl, pl) == 1:
            rep.findings.append(Finding("edit-distance-1", pl, 2, ""))
    return rep


def generate(protected: str) -> dict[str, set[str]]:
    """Permutation sets for one protected label (authorized exposure assessments only)."""
    pl = _label(protected)
    return {
        "bitsquat": bitflips(pl),
        "transposition": transpositions(pl),
        "omission": omissions(pl),
        "repetition": repetitions(pl),
        "homoglyph": homoglyph_variants(pl),
    }
