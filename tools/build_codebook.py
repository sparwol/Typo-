#!/usr/bin/env python3
"""Offline GlyphCode codebook builder (FontCode-style, simplified).

For each letter of a font, find a set of glyph variants made by bounded outline-point
perturbations that (i) stay within `--eps` of the original (visibility proxy) and
(ii) remain separable under synthetic degradation (blur, shift, scale, noise).

Differences from the FontCode paper (see docs/DESIGN.md):
  * no generative font manifold: variants are random bounded jitter of outline points
  * separability uses a template-matching proxy, not their CNN; it is a gate for picking
    candidates, not a measure of real camera robustness. Re-validate with a trained
    classifier before trusting the capacity numbers.

Shared outline/render/perturb code lives in glyphcode_lib.py, so glyphcode_codec.py (the
encoder/decoder) can reconstruct exactly what this builder rendered for each variant.

usage: build_codebook.py FONT.ttf --letters abcdefghij --out codebook.json [--eps 0.012]
"""
from __future__ import annotations
import argparse, json, sys
import numpy as np
from fontTools.ttLib import TTFont

from glyphcode_lib import MODES, flatten, outline, render, variant_images, pair_accuracy


def build_letter(font, ch, eps, n_cand, n_aug, min_acc, max_variants, seed, mode="jitter"):
    rec0, upem = outline(font, ch)
    rng = np.random.default_rng(seed + ord(ch))
    amp = eps * upem
    templates = [np.asarray(render(flatten(rec0), upem), dtype=np.float32).ravel() / 255]
    samples = [variant_images(rec0, upem, rng, n_aug)]
    kept = [{"id": 0, "seed": None}]
    for c in range(1, n_cand + 1):
        if len(kept) >= max_variants: break
        cseed = int(rng.integers(1 << 31))
        rec = MODES[mode](rec0, np.random.default_rng(cseed), amp, upem)
        t = np.asarray(render(flatten(rec), upem), dtype=np.float32).ravel() / 255
        s = variant_images(rec, upem, rng, n_aug)
        if all(pair_accuracy(s, samples[i], t, templates[i]) >= min_acc for i in range(len(kept))):
            templates.append(t); samples.append(s); kept.append({"id": len(kept), "seed": cseed})
    return {"char": ch, "mode": mode, "amp_units": amp, "upem": upem, "variants": kept}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("font"); ap.add_argument("--letters", default="abcdefghijklmnopqrstuvwxyz")
    ap.add_argument("--eps", type=float, default=0.012, help="max point displacement / em")
    ap.add_argument("--cand", type=int, default=60); ap.add_argument("--aug", type=int, default=30)
    ap.add_argument("--min-acc", type=float, default=0.95); ap.add_argument("--max-variants", type=int, default=16)
    ap.add_argument("--seed", type=int, default=1); ap.add_argument("--mode", choices=sorted(MODES), default="smooth"); ap.add_argument("--out", default="codebook.json")
    a = ap.parse_args()
    font = TTFont(a.font)
    book = {"font": a.font, "mode": a.mode, "eps": a.eps, "min_acc": a.min_acc, "proxy_classifier": "template-matching", "letters": {}}
    for ch in a.letters:
        e = build_letter(font, ch, a.eps, a.cand, a.aug, a.min_acc, a.max_variants, a.seed, a.mode)
        book["letters"][ch] = e
        print(f"{ch}: {len(e['variants'])} variants", file=sys.stderr)
    json.dump(book, open(a.out, "w"), indent=1)
    n = [len(v["variants"]) for v in book["letters"].values()]
    print(f"letters={len(n)} mean_variants={np.mean(n):.1f} min={min(n)} max={max(n)}", file=sys.stderr)


if __name__ == "__main__":
    main()
