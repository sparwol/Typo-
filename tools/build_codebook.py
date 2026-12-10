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

usage: build_codebook.py FONT.ttf --letters abcdefghij --out codebook.json [--eps 0.012]
"""
from __future__ import annotations
import argparse, json, sys
import numpy as np
from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import DecomposingRecordingPen
from PIL import Image, ImageDraw, ImageFilter

SIZE = 64          # classifier-side raster size (paper uses 200x200 CNN input; proxy is smaller)
SS = 4             # supersampling


def outline(font, ch):
    gs = font.getGlyphSet()
    name = font.getBestCmap()[ord(ch)]
    pen = DecomposingRecordingPen(gs)
    gs[name].draw(pen)
    return pen.value, font["head"].unitsPerEm


def flatten(rec, steps=8):
    """RecordingPen value -> list of contours (each a list of (x,y))."""
    contours, cur = [], []
    def quad(p0, p1, p2):
        return [((1-t)**2*p0[0]+2*(1-t)*t*p1[0]+t*t*p2[0],
                 (1-t)**2*p0[1]+2*(1-t)*t*p1[1]+t*t*p2[1]) for t in np.linspace(0, 1, steps)[1:]]
    def cubic(p0, p1, p2, p3):
        return [((1-t)**3*p0[0]+3*(1-t)**2*t*p1[0]+3*(1-t)*t*t*p2[0]+t**3*p3[0],
                 (1-t)**3*p0[1]+3*(1-t)**2*t*p1[1]+3*(1-t)*t*t*p2[1]+t**3*p3[1]) for t in np.linspace(0, 1, steps)[1:]]
    for op, args in rec:
        if op == "moveTo":
            cur = [args[0]]
        elif op == "lineTo":
            cur.append(args[0])
        elif op == "qCurveTo":
            pts = list(args)
            if pts[-1] is None:        # closed all-off-curve contour: rare; skip safely
                continue
            p0 = cur[-1]
            offs, end = pts[:-1], pts[-1]
            for i, off in enumerate(offs):
                nxt = end if i == len(offs)-1 else ((off[0]+offs[i+1][0])/2, (off[1]+offs[i+1][1])/2)
                cur += quad(p0, off, nxt); p0 = nxt
        elif op == "curveTo":
            cur += cubic(cur[-1], *args)
        elif op in ("closePath", "endPath"):
            if cur: contours.append(cur)
            cur = []
    return contours


def perturb(rec, rng, amp):
    """Jitter every control point by gaussian noise clipped to +-amp font units."""
    def j(p):
        d = np.clip(rng.normal(0, amp / 2, 2), -amp, amp)
        return (p[0] + float(d[0]), p[1] + float(d[1]))
    out = []
    for op, args in rec:
        out.append((op, tuple(j(p) if p is not None else None for p in args)))
    return out


def perturb_smooth(rec, rng, amp, upem, n_waves=3):
    """Smooth low-frequency warp: every control point is displaced by the same continuous
    vector field (sum of a few random sinusoids), so neighbouring points move together and
    strokes stay clean. Peak displacement is scaled to `amp` font units."""
    waves = [(rng.uniform(0.5, 2.0) * 2 * np.pi / upem, rng.uniform(0.5, 2.0) * 2 * np.pi / upem,
              rng.uniform(0, 2 * np.pi), rng.normal(size=2)) for _ in range(n_waves)]
    def field(p):
        d = np.zeros(2)
        for fx, fy, ph, v in waves:
            d += v * np.sin(fx * p[0] + fy * p[1] + ph)
        return d
    peak = max(np.linalg.norm(field((x, y))) for x in range(0, upem, upem // 16) for y in range(0, upem, upem // 16))
    k = amp / peak if peak > 0 else 0
    def j(p):
        d = field(p) * k
        return (p[0] + float(d[0]), p[1] + float(d[1]))
    return [(op, tuple(j(p) if p is not None else None for p in args)) for op, args in rec]


MODES = {"jitter": lambda rec, rng, amp, upem: perturb(rec, rng, amp),
         "smooth": perturb_smooth}


def render(contours, upem, scale=1.0, dx=0.0, dy=0.0, size=SIZE):
    big = size * SS
    acc = np.zeros((big, big), dtype=bool)
    m = 0.15
    s = big * (1 - 2 * m) / upem * scale
    off = big * m + (big * (1 - 2*m) * (1 - scale)) / 2
    for c in contours:
        pts = [((x * s) + off + dx * SS, big - ((y * s) + off + dy * SS)) for x, y in c]
        if len(pts) < 3: continue
        im = Image.new("1", (big, big), 0)
        ImageDraw.Draw(im).polygon(pts, fill=1)
        acc ^= np.array(im, dtype=bool)          # even-odd via XOR of contour masks
    im = Image.fromarray((acc * 255).astype(np.uint8)).resize((size, size), Image.BOX)
    return im


def degrade(img, rng):
    k = rng.uniform(0, 1.2)
    im = img.filter(ImageFilter.GaussianBlur(k)) if k > 0.05 else img
    a = np.asarray(im, dtype=np.float32) / 255
    a += rng.normal(0, rng.uniform(0, 0.08), a.shape)
    return np.clip(a, 0, 1)


def variant_images(rec, upem, rng, n_aug):
    cont = flatten(rec)
    out = []
    for _ in range(n_aug):
        im = render(cont, upem, scale=rng.uniform(0.96, 1.04), dx=rng.uniform(-1, 1), dy=rng.uniform(-1, 1))
        out.append(degrade(im, rng).ravel())
    return np.stack(out)


def pair_accuracy(A, B, ta, tb):
    """Nearest-template classification of augmented samples of A and B (template = clean mean)."""
    def pred(X):
        da = ((X - ta) ** 2).sum(1); db = ((X - tb) ** 2).sum(1)
        return da < db
    return (pred(A).mean() + (~pred(B)).mean()) / 2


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
