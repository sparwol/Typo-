#!/usr/bin/env python3
"""Regression tests for the GlyphCode recognizer (glyphcode_codec.py), in the style of
reference/test_ref.py: no pytest dependency, just assertions and a pass count.

Builds its own small codebook (not committed; same builder as tools/build_codebook.py) so
this runs standalone and stays in sync with the actual encode/render/classify/decode code
path, rather than asserting against a stale fixture.

    python3 -I tools/glyphcode_selftest.py
"""
from __future__ import annotations
import json
import tempfile
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont

from build_codebook import build_letter
from glyphcode_codec import Codec, encode, _blocks_to_message

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
LETTERS = "abcdefghijklmnopqrstuvwxyz"
TEXT = ("the quick brown fox jumps over the lazy dog and a few more words here to pad "
        "out the cover text so there is enough carrier capacity for the payload we want "
        "to embed in this demonstration run")


def _codebook_path() -> str:
    font = TTFont(FONT)
    book = {"font": FONT, "mode": "smooth", "eps": 0.026, "min_acc": 0.95,
            "proxy_classifier": "template-matching", "letters": {}}
    for ch in LETTERS:
        book["letters"][ch] = build_letter(font, ch, eps=0.026, n_cand=60, n_aug=30,
                                            min_acc=0.95, max_variants=16, seed=7, mode="smooth")
    f = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False)
    json.dump(book, f)
    f.close()
    return f.name


def test_block_formation_does_not_crash_on_small_capacities(codec: Codec):
    # Regression: crt_code.coprime_moduli's greedy search can fail when a block happens to
    # contain two carrier letters of the same small capacity (common with this codebook's
    # actual 1-9 capacity range -- see glyphcode_codec.py's module docstring). Before
    # Codec.blocks() retried instead of propagating the ValueError, this raised.
    blocks = codec.blocks(TEXT)
    assert len(blocks) > 0, "expected at least one valid block from a 190-char cover text"
    assert codec.bit_budget(TEXT) > 0


def test_clean_roundtrip(codec: Codec):
    payload = b"hi"
    img, residues = encode(codec, TEXT, payload)
    recovered = {pos: codec.classify(TEXT[pos], codec.crop_cell(img, pos))
                 for b in codec.blocks(TEXT) for pos in b}
    assert recovered == residues, "clean render should classify back to exactly what was encoded"
    message, corrected = _blocks_to_message(recovered, TEXT, codec)
    assert corrected == 0, "no real misclassification occurred, so no block should need correction"
    raw = message.to_bytes((message.bit_length() + 7) // 8 or 1, "big")
    assert raw[1:1 + raw[0]] == payload


def test_single_misread_is_corrected(codec: Codec):
    # Forces one *real* wrong-variant classification (not a synthetic integer flip, unlike
    # reference/test_ref.py's CRT test) and confirms the block still recovers the exact
    # payload -- proof the n=3/k=2 CRT block actually does what it's for in this pipeline.
    payload = b"hi"
    img, residues = encode(codec, TEXT, payload)
    recovered = {pos: codec.classify(TEXT[pos], codec.crop_cell(img, pos))
                 for b in codec.blocks(TEXT) for pos in b}
    pos = codec.blocks(TEXT)[0][0]
    cap = codec.capacity(TEXT[pos])
    assert cap >= 2
    corrupted = dict(recovered)
    corrupted[pos] = (residues[pos] + 1) % cap
    message, corrected = _blocks_to_message(corrupted, TEXT, codec)
    assert corrected >= 1, "the block containing the forced misread should report correction"
    raw = message.to_bytes((message.bit_length() + 7) // 8 or 1, "big")
    assert raw[1:1 + raw[0]] == payload, "payload must still decode exactly despite the misread"


def test_moderate_degrade_still_exact(codec: Codec):
    # Empirically (see docs/DESIGN.md section 4), this pipeline decodes exactly up to about
    # degrade=1.1 and degrades sharply after ~1.2-1.4 (block_k=2 of 3 is exceeded). 0.5 is
    # comfortably inside the solid region; this is a floor, not the measured threshold.
    from PIL import Image, ImageFilter
    payload = b"hi"
    img, residues = encode(codec, TEXT, payload)
    rng = np.random.default_rng(1)
    degrade = 0.5
    blurred = np.asarray(img.filter(ImageFilter.GaussianBlur(degrade * 1.2)), dtype=np.float32) / 255
    noisy = np.clip(blurred + rng.normal(0, degrade * 0.08, blurred.shape), 0, 1)
    sheet = Image.fromarray((noisy * 255).astype(np.uint8))
    recovered = {pos: codec.classify(TEXT[pos], codec.crop_cell(sheet, pos))
                 for b in codec.blocks(TEXT) for pos in b}
    message, _ = _blocks_to_message(recovered, TEXT, codec)
    raw = message.to_bytes((message.bit_length() + 7) // 8 or 1, "big")
    assert raw[1:1 + raw[0]] == payload


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    path = _codebook_path()
    try:
        codec = Codec(path, block_n=3, block_k=2)
        n = 0
        for name, fn in list(globals().items()):
            if name.startswith("test_"):
                fn(codec)
                n += 1
                print("ok", name)
        print(n, "passed")
    finally:
        Path(path).unlink(missing_ok=True)
