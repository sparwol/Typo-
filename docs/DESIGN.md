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

Build order: (1) codebook builder script (Python, offline; `tools/build_codebook.py`, first version done) → (2) vector-PDF decoder →
(3) raster classifier trained offline, exported to TFLite → (4) on-device decode in the
Scan screen → (5) encoder UI (type payload, pick font, export PDF/PNG).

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
