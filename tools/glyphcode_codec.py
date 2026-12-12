#!/usr/bin/env python3
"""GlyphCode encoder/decoder: the recognizer piece of docs/ROADMAP.md section 4.

What this is: a working encode -> render -> recognize -> CRT-decode round trip for the
*isolated, known-text* raster case. Payload bits are embedded as which glyph variant is
drawn for each occurrence of a carrier letter in a cover text the decoder is also given
(FontCode is a watermark/obfuscation scheme, not a secrecy scheme without a keyed codebook
permutation -- see docs/DESIGN.md's open design questions; this tool doesn't add a key).

What this is NOT: the "vector-PDF decoder" and "raster classifier -> TFLite -> on-device
decode" steps in docs/ROADMAP.md section 4 are still open. This recognizer:
  * lays out each character as its own fixed SIZE x SIZE cell (glyphcode_lib.render's own
    per-glyph canvas), not a realistically shaped/kerned line of text -- a real vector-PDF
    decoder needs real font shaping and must *find* each glyph's position itself;
  * classifies each cell with the same nearest-template proxy classifier build_codebook.py
    uses to gate variant separability, not a trained CNN, and has not been run against an
    actual camera photo -- only against this script's own synthetic blur/noise degradation
    (see --degrade below). Treat the numbers --demo prints as a bound on the easy, controlled
    case, not a photo-decode error rate.

Block size (--block-n/--block-k, default 3/2, not the paper's 5/3): forming a CRT block
needs that many *pairwise coprime* moduli no bigger than each letter's variant count. The
codebook this ships against (tools/build_codebook.py at the eps docs/DESIGN.md calls the
honest, still-legible operating point) produces small capacities, mostly 2-9 -- and there is
no set of 5 pairwise-coprime integers <=9 at all (at most 4 exist below 10, e.g. 5,7,8,9).
So n=5 blocks can never form with this codebook regardless of cover text; n=3 blocks (any 2
of 3 residues recover the block, so 1 misread is still corrected) succeed often enough in
practice. This was not caught by crt_code's own tests, which use hand-picked, widely-spaced
moduli (30/28/26/25/23) that were never exercised against what the codebook builder actually
produces until this script wired the two together.

Usage:
    glyphcode_codec.py encode CODEBOOK.json --text "..." --payload "secret" --out out.png
    glyphcode_codec.py decode CODEBOOK.json --text "..." --in out.png
    glyphcode_codec.py demo   CODEBOOK.json --text "..." --payload "secret" [--degrade 0.4]

`--text` must use only letters present in CODEBOOK and spaces (build the codebook over
a-z for ordinary English cover text). The same `--text` must be given to encode and decode:
it is the known public layout, not part of the secret.
"""
from __future__ import annotations
import argparse, json, sys
from math import prod
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "reference"))
from typo_ref import crt_code as C

from glyphcode_lib import SIZE, flatten, render, variant_outline


class Codec:
    def __init__(self, codebook_path: str, block_n: int = 3, block_k: int = 2, lookahead: int | None = None):
        if block_k >= block_n:
            raise ValueError("block_k must be < block_n (need redundancy to correct errors)")
        self.block_n = block_n
        self.block_k = block_k
        # How many pending carrier positions blocks() is willing to search through at once
        # looking for a workable combination, before giving up on the oldest one. Bigger
        # finds more valid blocks (fewer carrier letters wasted to collisions) at the cost of
        # trying more combinations; default scales with block_n and stays cheap (<=20 choose
        # block_n is at most a few thousand combinations, all integer gcd checks).
        self.lookahead = lookahead if lookahead is not None else max(4 * block_n, 15)
        self.book = json.load(open(codebook_path))
        self.font = TTFont(self.book["font"])
        self.letters = self.book["letters"]
        # Precompute each kept variant's clean template image for every letter in the book.
        self.templates: dict[str, list[np.ndarray]] = {}
        for ch, entry in self.letters.items():
            tmpls = []
            for v in entry["variants"]:
                rec, upem = variant_outline(self.font, entry, v)
                tmpls.append(np.asarray(render(flatten(rec), upem), dtype=np.float32).ravel() / 255)
            self.templates[ch] = tmpls

    def capacity(self, ch: str) -> int:
        return len(self.letters[ch]["variants"]) if ch in self.letters else 1

    # ---- layout: deterministic from `text` alone, shared by encode and decode ----
    def carrier_positions(self, text: str) -> list[int]:
        """Indices into `text` of characters this codebook can carry >=1 bit on."""
        return [i for i, c in enumerate(text) if self.capacity(c) >= 2]

    def blocks(self, text: str) -> list[list[int]]:
        """Group carrier positions into blocks of block_n whose capacities admit pairwise
        coprime moduli (crt_code.coprime_moduli's greedy search can fail -- e.g. two carrier
        letters in the same window with the same small capacity leave no second coprime
        modulus that low -- and this codebook's capacities are small and repeat often, so
        collisions are common; see docs/DESIGN.md section 5).

        A first version used a strict FIFO window of block_n positions and gave up on the
        oldest one the moment that exact window failed. That wasted a lot of carrier letters:
        with a wider lookahead buffer, some *other* block_n-combination from the same
        positions often does admit coprime moduli even when the oldest-first window doesn't.
        So this instead buffers up to self.lookahead pending positions and searches
        itertools.combinations(pending, block_n) for the first combination that works.
        combinations() enumerates in an order that holds the earliest elements fixed longest,
        so the search is still biased toward using the oldest pending positions first (same
        preference as before) -- it just isn't limited to only the single oldest-first window.
        Only when no combination at all works, and the buffer is at capacity, does the oldest
        position get dropped (that letter ends up carrying nothing, as before)."""
        from itertools import combinations
        pos = self.carrier_positions(text)
        blocks: list[list[int]] = []
        pending: list[int] = []
        for p in pos:
            pending.append(p)
            while len(pending) >= self.block_n:
                found = None
                for combo in combinations(pending, self.block_n):
                    order = sorted(combo, key=lambda i: -self.capacity(text[i]))
                    try:
                        C.coprime_moduli([self.capacity(text[i]) for i in order])
                    except ValueError:
                        continue
                    found = order
                    break
                if found is not None:
                    blocks.append(found)
                    pending = [i for i in pending if i not in found]
                    continue
                if len(pending) >= self.lookahead:
                    pending.pop(0)  # buffer full and still nothing works; give up on the oldest
                break
        return blocks

    def block_moduli(self, text: str, block: list[int]) -> list[int]:
        return C.coprime_moduli([self.capacity(text[i]) for i in block])

    def bit_budget(self, text: str) -> int:
        return sum(C.block_capacity_bits(self.block_moduli(text, b), self.block_k) for b in self.blocks(text))

    # ---- rendering a full cover text as a grid of per-glyph cells ----
    def render_text(self, text: str, residues: dict[int, int], cols: int = 20) -> Image.Image:
        """residues: text-index -> variant id for carrier positions; everything else draws
        as the plain original glyph (variant 0) or stays blank (spaces, unknown chars)."""
        rows = (len(text) + cols - 1) // cols
        sheet = Image.new("L", (cols * SIZE, max(rows, 1) * SIZE), 0)
        for i, ch in enumerate(text):
            if ch == " " or ch not in self.letters:
                continue
            vid = residues.get(i, 0)
            entry = self.letters[ch]
            variant = entry["variants"][vid]
            rec, upem = variant_outline(self.font, entry, variant)
            glyph = render(flatten(rec), upem)
            sheet.paste(glyph, ((i % cols) * SIZE, (i // cols) * SIZE))
        return sheet

    def crop_cell(self, sheet: Image.Image, i: int, cols: int = 20) -> np.ndarray:
        box = ((i % cols) * SIZE, (i // cols) * SIZE, (i % cols) * SIZE + SIZE, (i // cols) * SIZE + SIZE)
        return np.asarray(sheet.crop(box), dtype=np.float32).ravel() / 255

    def classify(self, ch: str, cell: np.ndarray) -> int:
        """Nearest-template classification: same proxy the builder used to gate variants."""
        d = [((cell - t) ** 2).sum() for t in self.templates[ch]]
        return int(np.argmin(d))


def _message_to_blocks(message: int, text: str, codec: Codec) -> dict[int, int]:
    blocks = codec.blocks(text)
    limits = [prod(sorted(codec.block_moduli(text, b))[:codec.block_k]) for b in blocks]
    total_bits = sum(l.bit_length() - 1 for l in limits)
    if message.bit_length() > total_bits:
        raise ValueError(
            f"payload needs {message.bit_length()} bits but cover text only carries "
            f"{total_bits} bits ({len(blocks)} full blocks of {codec.block_n} carrier letters, "
            f"{len(codec.carrier_positions(text))} carrier letters found total); "
            "use a longer cover text or a smaller payload"
        )
    # Mixed-radix split, least-significant block last in `blocks` order.
    residual = message
    chunks = [0] * len(blocks)
    for bi in reversed(range(len(blocks))):
        chunks[bi] = residual % limits[bi]
        residual //= limits[bi]
    if residual:
        raise ValueError("payload does not fit even after mixed-radix split (internal error)")
    residues: dict[int, int] = {}
    for b, chunk in zip(blocks, chunks):
        moduli = codec.block_moduli(text, b)
        rs = C.encode(chunk, moduli, codec.block_k)
        for pos, r in zip(b, rs):
            residues[pos] = r
    return residues


def _blocks_to_message(recovered: dict[int, int], text: str, codec: Codec) -> tuple[int, int]:
    """Returns (message, blocks_corrected): blocks_corrected counts blocks where the CRT
    decode's majority vote did not agree with all block_n raw residues (i.e. it used error
    correction, whether or not a real misclassification happened to occur there)."""
    blocks = codec.blocks(text)
    message = 0
    corrected = 0
    for b in blocks:
        moduli = codec.block_moduli(text, b)
        rs = [recovered[pos] for pos in b]
        limit = prod(sorted(moduli)[:codec.block_k])
        m, agree = C.decode(rs, moduli, codec.block_k)
        if agree < codec.block_n:
            corrected += 1
        message = message * limit + m
    return message, corrected


def encode(codec: Codec, text: str, payload: bytes) -> tuple[Image.Image, dict[int, int]]:
    if len(payload) > 255:
        raise ValueError("payload must be <= 255 bytes (1-byte length prefix)")
    message = int.from_bytes(bytes([len(payload)]) + payload, "big")
    residues = _message_to_blocks(message, text, codec)
    return codec.render_text(text, residues), residues


def decode(codec: Codec, text: str, sheet: Image.Image) -> bytes:
    recovered = {}
    for b in codec.blocks(text):
        for pos in b:
            cell = codec.crop_cell(sheet, pos)
            recovered[pos] = codec.classify(text[pos], cell)
    message, _ = _blocks_to_message(recovered, text, codec)
    raw = message.to_bytes((message.bit_length() + 7) // 8 or 1, "big")
    n = raw[0]
    return raw[1:1 + n]


def cmd_encode(a):
    codec = Codec(a.codebook, a.block_n, a.block_k, a.lookahead)
    img, _ = encode(codec, a.text, a.payload.encode())
    img.save(a.out)
    bits = codec.bit_budget(a.text)
    print(f"embedded {len(a.payload.encode())} bytes into a {bits}-bit budget -> {a.out}", file=sys.stderr)


def cmd_decode(a):
    codec = Codec(a.codebook, a.block_n, a.block_k, a.lookahead)
    sheet = Image.open(a.input).convert("L")
    payload = decode(codec, a.text, sheet)
    sys.stdout.buffer.write(payload)


def cmd_demo(a):
    """Encode, optionally degrade the rendered image (blur+noise), decode, and report real
    per-glyph and per-block numbers -- the "measure real bits/char and photo-decode error
    rate; document honestly" item in docs/ROADMAP.md section 4, for the clean-render /
    synthetically-degraded case (not yet an actual camera photo)."""
    codec = Codec(a.codebook, a.block_n, a.block_k, a.lookahead)
    payload = a.payload.encode()
    img, residues = encode(codec, a.text, payload)
    bits = codec.bit_budget(a.text)
    carriers = codec.carrier_positions(a.text)
    used = sum(len(b) for b in codec.blocks(a.text))
    print(f"cover text: {len(a.text)} chars, {len(carriers)} carrier letters, "
          f"{used} packed into {len(codec.blocks(a.text))} valid blocks of {codec.block_n} "
          f"({used/len(carriers):.0%} of carriers used, rest skipped by coprime-modulus "
          f"collisions) -> {bits}-bit budget")

    rng = np.random.default_rng(a.seed)
    if a.degrade > 0:
        # Same blur+noise recipe as glyphcode_lib.degrade(), but scaled by --degrade in [0,1]
        # instead of its fixed random range, so --demo can sweep a controlled severity knob.
        blurred = np.asarray(img.filter(ImageFilter.GaussianBlur(a.degrade * 1.2)), dtype=np.float32) / 255
        noisy = np.clip(blurred + rng.normal(0, a.degrade * 0.08, blurred.shape), 0, 1)
        sheet = Image.fromarray((noisy * 255).astype(np.uint8))
    else:
        sheet = img

    recovered = {}
    wrong = 0
    total = 0
    for b in codec.blocks(a.text):
        for pos in b:
            cell = codec.crop_cell(sheet, pos)
            recovered[pos] = codec.classify(a.text[pos], cell)
            total += 1
            if recovered[pos] != residues[pos]:
                wrong += 1
    message, corrected = _blocks_to_message(recovered, a.text, codec)
    raw = message.to_bytes((message.bit_length() + 7) // 8 or 1, "big")
    n = raw[0] if raw else 0
    decoded_payload = raw[1:1 + n] if raw else b""

    pct = f"{wrong/total:.1%}" if total else "n/a"
    print(f"degrade={a.degrade}: {wrong}/{total} glyph misclassifications ({pct}), "
          f"{corrected}/{len(codec.blocks(a.text))} blocks needed CRT correction")
    print(f"payload recovered exactly: {decoded_payload == payload}")
    if decoded_payload != payload:
        print(f"  expected {payload!r}, got {decoded_payload!r}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add_block_args(p):
        p.add_argument("--block-n", type=int, default=3, help="letters per CRT block (default 3)")
        p.add_argument("--block-k", type=int, default=2, help="residues needed to recover a block (default 2)")
        p.add_argument("--lookahead", type=int, default=None,
                       help="how many pending carrier positions blocks() searches at once "
                            "for a workable combination (default: scales with --block-n)")

    pe = sub.add_parser("encode")
    pe.add_argument("codebook"); pe.add_argument("--text", required=True)
    pe.add_argument("--payload", required=True); pe.add_argument("--out", default="glyphcode_out.png")
    add_block_args(pe); pe.set_defaults(func=cmd_encode)

    pd = sub.add_parser("decode")
    pd.add_argument("codebook"); pd.add_argument("--text", required=True)
    pd.add_argument("--in", dest="input", required=True)
    add_block_args(pd); pd.set_defaults(func=cmd_decode)

    pm = sub.add_parser("demo")
    pm.add_argument("codebook"); pm.add_argument("--text", required=True)
    pm.add_argument("--payload", required=True)
    pm.add_argument("--degrade", type=float, default=0.0, help="0=clean render, 1=heavy blur+noise")
    pm.add_argument("--seed", type=int, default=0)
    add_block_args(pm); pm.set_defaults(func=cmd_demo)

    a = ap.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
