"""Shared outline/render/perturb helpers for the GlyphCode codebook builder and codec.

Pulled out of build_codebook.py so glyphcode_codec.py (encoder/decoder) can reconstruct the
exact same per-variant renders the builder used for separability testing, deterministically,
from nothing but the font file and the (seed, mode, amp) a variant was built with. Nothing
here is new relative to build_codebook.py's original inline versions; see docs/DESIGN.md
section 3/4 for what these approximate from the FontCode paper and what they don't.
"""
from __future__ import annotations
import numpy as np
from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import DecomposingRecordingPen
from PIL import Image, ImageDraw, ImageFilter

SIZE = 64          # classifier-side raster size (paper uses 200x200 CNN input; proxy is smaller)
SS = 4             # supersampling


def outline(font: TTFont, ch: str):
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


def perturb(rec, rng, amp, upem=None):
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
    vector field (sum of a few random sinusoids), so neighboring points move together and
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


MODES = {"jitter": perturb, "smooth": perturb_smooth}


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


def variant_outline(font: TTFont, entry: dict, variant: dict):
    """Reconstruct the exact outline a codebook variant was built with: variant {"id": 0,
    "seed": None} is the untouched glyph; any other variant re-derives its perturbation from
    the stored seed via the same MODES[mode] function build_codebook.py used, so this is
    bit-for-bit what the builder rendered when it decided to keep that variant."""
    rec0, upem = outline(font, entry["char"])
    if variant["seed"] is None:
        return rec0, upem
    rng = np.random.default_rng(variant["seed"])
    rec = MODES[entry["mode"]](rec0, rng, entry["amp_units"], upem)
    return rec, upem
