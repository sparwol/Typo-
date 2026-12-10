import itertools, random, sys, os
sys.path.insert(0, os.path.dirname(__file__))
from typo_ref import lookalike as L, crt_code as C

P = ["paypal.com", "microsoft.com", "deer-brook.com"]

def tech(c): return {f.technique for f in L.analyze(c, P).findings}

def test_homoglyph():   assert "homoglyph" in tech("pаypal.com")        # Cyrillic а
def test_mixed():       assert "mixed-script" in tech("pаypal.com")
def test_rn_m():        assert "ascii-confusion" in tech("rnicrosoft.com")
def test_bitsquat():    assert "bitsquat" in tech("paypal.com".replace("paypal", "pcypal"))
def test_transpose():   assert "transposition" in tech("paypla.com")
def test_omission():    assert "omission" in tech("paypl.com")
def test_tld():         assert "tld-swap" in tech("paypal.co")
def test_genuine():     assert L.analyze("paypal.com", P).score == 0
def test_unrelated():   assert L.analyze("example.org", P).score == 0
def test_bitflip_valid():
    assert all(set(v) <= L.DOMAIN_CHARS for v in L.bitflips("paypal"))
    assert "pcypal" in L.bitflips("paypal")       # 'a'(0x61) ^ 0x02 = 'c'
def test_generate_roundtrip():
    # everything generate() emits must be flagged by analyze()
    for kind, vs in L.generate("paypal.com").items():
        for v in list(vs)[:50]:
            assert L.analyze(v + ".com", ["paypal.com"]).score > 0, (kind, v)

def test_crt_roundtrip_and_single_error_correction():
    mods = C.coprime_moduli([30, 28, 26, 25, 23])
    cap = C.block_capacity_bits(mods)
    rng = random.Random(1)
    for _ in range(300):
        m = rng.randrange(2 ** cap)
        r = C.encode(m, mods)
        assert C.decode(r, mods)[0] == m
        bad = list(r); i = rng.randrange(5)
        bad[i] = (bad[i] + 1 + rng.randrange(mods[i] - 1)) % mods[i]   # misrecognised glyph
        assert C.decode(bad, mods)[0] == m, (m, r, bad)

if __name__ == "__main__":
    n = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); n += 1; print("ok", name)
    print(n, "passed")
