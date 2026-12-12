# Typo+ design

## 1. Scan pipeline (all on-device)

```
CameraX frame / screenshot / pasted text
  → ML Kit text recognition (existing TextAnalyzer)
  → Extractor: URLs, bare domains, emails, brand-like tokens
  → Normalizer: NFKC, IDNA/punycode decode (xn--), strip zero-width and bidi controls
  → LookalikeEngine.analyze(candidate, protectedList)
  → Overlay on camera view / result list with technique + severity
```

Design notes
* **OCR cannot see homoglyphs.** Recognition maps `а` (Cyrillic) and `a` (Latin) to whichever
  it thinks more likely, so a camera scan alone will miss pure-homoglyph domains. Mitigations:
  (a) for screenshots and pasted text, skip OCR and use the real code points; (b) for camera,
  flag unusual glyph shapes via per-character recognition confidence; (c) report "OCR-visible
  text only" in the result so the limit is explicit. Treat this as the main known weakness.
* **Protected list** is user supplied (client domains, brands) and stored locally in an
  encrypted file. Never bundled, never uploaded.
* **Confusables:** the reference engine has a small hand-built table. The port should load
  Unicode `confusables.txt` (UTS #39) as an asset and derive the skeleton from it.
* Bitsquat generation flips each of 8 bits per character and keeps only DNS-valid results
  (`[a-z0-9-]`, case-folded). Candidates are checked by set membership, not edit distance,
  so a hit means "exactly one bit away".
* Edit-distance-1 is a weak fallback (severity 2) and only for labels of 5+ characters to
  keep false positives down.

## 2. Kotlin port plan

Pure-Kotlin `core` Gradle module (no Android dependency) so JUnit runs on the JVM.
**Done:** `Lookalike.kt` and `CrtCode.kt` are ported from `reference/typo_ref/*.py`, and
`CoreTest.kt` mirrors `reference/test_ref.py` case for case. `core/` is a standalone Gradle
9.1 / Kotlin 2.2 build and `./gradlew test` passes 12/12. It is not part of the legacy root
build, and `app/` does not depend on it yet; see `docs/TOOLCHAIN.md`. The existing project is old (Gradle plugin 4.0.1, Kotlin 1.3.50, `jcenter()`,
applicationId `com.google.mlkit.codelab.translate`); upgrading the toolchain and renaming
the application ID is step zero.

## 3. GlyphCode (FontCode-style)

What the paper does (read from the PDF, SIGGRAPH 2018)
1. Pick a font and, for each letter, a **codebook** of N glyph variants: points on a
   generative *font manifold* near the original glyph. Variants must be (i) nearly
   invisible to a person, (ii) separable by a classifier, (iii) as many as possible.
2. **Embed:** integer i for a letter means "draw variant i of that letter".
3. **Recover:** from vector graphics, compare outlines directly; from a raster image or a
   phone photo, a small CNN per letter (3 conv layers + 2 FC, 200×200 binary input,
   trained with synthetic print/camera augmentation) classifies the variant.
4. **Error correction:** block code over Chinese Remainder residues, n=5 letters, k=3.
   Paper reports 1.77 bits per English character on average (about 73 letters for a
   128-bit hash) and uses it for document signatures, metadata, optical codes and
   encrypted message embedding.

What we can and cannot reproduce
* The font manifold model (Campbell & Kautz) is not something we can retrain cheaply and no
  code release is linked from the project page. Proposed substitute: build the codebook from
  small, controlled outline perturbations of an open-license font (variable-font axes such
  as weight/width, or bounded control-point jitter), render with FreeType, and keep only
  variants a classifier separates at ≥95% accuracy under synthetic print/camera
  augmentation (the paper's own acceptance bar).
* Expect lower capacity and lower robustness than the paper. Print+photo round trip is the
  hard case; vector (PDF) and screenshot round trips come first.
* Done already: the CRT ECC (`reference/typo_ref/crt_code.py`). Tests show it recovers a
  block when one of five glyphs is misread. Capacity per block is floor(log2) of the product
  of the three smallest moduli.

Build order: (1) codebook builder script (Python, offline; `tools/build_codebook.py`, done) →
(2) recognizer for the isolated, known-text raster case (Python, offline; `tools/glyphcode_codec.py`,
first version done, section 4 below) → (3) vector-PDF decoder (still open: needs real font
shaping and must find each glyph's position itself, unlike (2)'s fixed per-glyph grid) →
(4) raster classifier trained offline, exported to TFLite, and tested against actual camera
photos (still open: (2)'s classifier is the same template-matching proxy the builder uses to
gate variants, not a trained CNN, and has only been run against synthetic blur/noise, not a
photo) → (5) on-device decode in the Scan screen → (6) encoder UI (type payload, pick font,
export PDF/PNG).

Open design questions
* Which open fonts (license permitting redistribution of modified glyphs)?
* Is a keyed codebook permutation worth it, so the mapping isn't recoverable without a key?
  Without one, GlyphCode is watermarking/obfuscation, not secrecy; say so in the UI.
* Detection of GlyphCode-style documents is a defensive feature candidate (statistical
  glyph-shape anomaly scan).

## 4. Codebook builder: first measurements

`tools/build_codebook.py` perturbs outline control points (`--mode jitter`: clipped gaussian noise per point;
`--mode smooth`: one smooth warp field; max displacement `eps` as a fraction of the em), renders at 64x64, and greedily keeps a
variant only if a template-matching classifier separates it from every kept variant at
>= 95% under blur, shift, scale and noise. Run on five letters (`a e o t n`) of DejaVu Sans,
cap of 16 variants per letter, 60 candidates, 30 augmentations:

| eps (fraction of em) | mean variants kept per letter |
|---|---|
| 0.012 | 1.4 (capacity about zero: one original plus occasionally one more) |
| 0.020 | 3.8 (range 1 to 7) |
| 0.040 | 16.0 (hit the cap, so true count is higher) |
| 0.080 | 16.0 (hit the cap) |

Visual check (rendered original vs variants for `a e g`, looked at by eye)
* **Independent per-point jitter fails the visibility requirement.** At 2% the `e` and `g`
  variants already show kinks and broken strokes; at 4% they are plainly mangled. The 16
  variants/letter at 4% above are therefore not usable.
* **Smooth warp is much better** (`--mode smooth`, the new default): one continuous
  low-frequency displacement field applied to all control points, so strokes stay clean.

| eps | smooth warp, mean variants/letter (same 5 letters) | how it looks |
|---|---|---|
| 0.012 | 1.0 (no capacity) | n/a |
| 0.020 | 2.0 (range 1 to 3) | variants read as ordinary letterforms; differences subtle |
| 0.040 | 11.0 (range 9 to 14) | most clean, but some `a` variants visibly blobbed/slanted |

So the honest operating point today is about 2% (roughly 1 bit per letter at best, before
error-correction overhead), well short of the paper's average. Closing the gap needs
perturbations that are both smooth and *distinctive to a classifier*: e.g. targeted
stroke-weight / x-height / counter-size changes or variable-font axes, a trained CNN in
place of the template-matching gate, and a perceptual metric instead of eyeballing.

What this does and does not tell us
* The classifier is a weak proxy (64x64 template matching, no real camera model). A trained
  CNN would separate more variants at a given eps, and a real print+photo path would
  separate fewer. Capacity figures here are not comparable to the paper's 1.77 bits/char.
* Only three letters were inspected visually, and by one person; this is not a perceptual study.
* Perturbations are not checked for outline validity (self-intersections, hinting).
* DejaVu Sans is the test font only; confirm its license terms before shipping modified
  glyphs, or choose an OFL font.

## 5. Recognizer: encode/decode round trip and what it actually measures

`tools/glyphcode_codec.py` is the first working encode -> render -> recognize -> CRT-decode
round trip (`encode`/`decode`/`demo` subcommands), built against a full a-z codebook from
`build_codebook.py` at eps=0.026 (the smooth-warp, still-legible operating point from
section 4; capacities ranged 1-9 per letter, mean 3.8, `i l p r v` stuck at 1).

**A real bug this surfaced, not caught by `crt_code.py`'s own tests:** the paper's n=5, k=3
block size assumes moduli with enough headroom to be pairwise coprime (the module's own
tests use hand-picked 30/28/26/25/23). This codebook's actual capacities are small integers,
mostly 2-9, and **there is no set of 5 pairwise-coprime integers below 10 at all** (at most
4 exist that low, e.g. 5, 7, 8, 9) -- so n=5 blocks can never form against this codebook, in
any cover text, no matter how block assembly is ordered. `glyphcode_codec.py` therefore
defaults to n=3, k=2 (any 2 of 3 residues recover the block, so it still corrects exactly one
misread) and takes `--block-n`/`--block-k` so a future higher-capacity codebook can use larger
blocks. `Codec.blocks()` also had to stop treating `coprime_moduli`'s `ValueError` as fatal:
a candidate combination of carrier letters with colliding capacities is skipped and another
one tried (see block assembly below) rather than crashing.

**Block assembly** (`Codec.blocks()`): a first version used a strict oldest-first window of
`block_n` carrier positions and gave up on the whole window the moment that exact combination
failed the coprime check -- wasteful, since some *other* combination from the same positions
often does work even when the oldest-first one doesn't. It now buffers up to `self.lookahead`
pending positions (default scales with `block_n`, exposed as `--lookahead`) and searches
`itertools.combinations` for the first workable one; the search is still biased toward the
oldest pending positions (`combinations()` enumerates holding earlier elements fixed longest),
it just isn't limited to a single window. Only when no combination at all works and the buffer
is full does the oldest position get dropped, carrying no data.

Measured, against a 190-character pangram-style cover text (125 of 190 characters are
carrier letters):

| block assembly | carrier letters used | blocks formed | bit budget |
|---|---|---|---|
| oldest-first window only (first version) | 78 of 125 (62%) | 26 | 79 bits |
| lookahead search (current) | 105 of 125 (84%) | 35 | 97 bits |

| synthetic degrade (blur sigma x1.2px, noise sigma x8%) | glyph misclassification rate | payload recovered exactly |
|---|---|---|
| 0 (clean render) | 0% | yes |
| 0.1 - 1.1 | 0% | yes |
| 1.2 - 1.4 | roughly 0-1% per block, varies by seed | sometimes (CRT correction saves some trials, not all) |
| 1.5 | 21%+ | no |
| 2.0 | 50%+ | no |
| 3.0 | 85%+ | no |

(These per-degrade misclassification/correction figures were measured against the earlier,
78-carrier-letter block assembly; the breakdown point did not move with the lookahead change,
since both still use n=3,k=2 blocks -- only the fraction of carrier letters packed into blocks
improved.)

A hand-constructed test (`tools/glyphcode_selftest.py`, `test_single_misread_is_corrected`)
confirms the mechanism directly: forcing exactly one real glyph in a block to classify as a
different valid variant (not a synthetic integer flip) still recovers the exact payload via
the block's CRT correction.

What this does and does not show: the classifier is the same 64x64 template-matching proxy
from section 4, degraded only with synthetic Gaussian blur/noise, never an actual camera
photo or a real print-scan round trip. Treat 0% up to degrade~1.1 and a sharp falloff past
~1.2 as a bound on the easy, controlled, known-layout case, not a photo-decode error rate.
The remaining 16% of carrier letters still lost to collisions at the current lookahead default
is specific to this codebook's capacity distribution (many repeated small values); a codebook
with a wider, more distinct capacity spread would recover more of it, as would a larger
`--lookahead` (at the cost of more combinations checked per block).
