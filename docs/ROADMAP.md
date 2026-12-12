# Roadmap

## 0. Housekeeping
- [x] Rename application ID away from `com.google.mlkit.codelab.translate` (now `com.wolfe.typo`)
- [x] `core/` on modern Gradle/Kotlin (standalone)
- [x] Migrate `app/` toolchain and code; `assembleDebug` succeeds (docs/TOOLCHAIN.md)
- [ ] Run `app/` on a real device and fix whatever the CameraX/ML Kit jump broke
- [ ] Replace deprecated `setTargetAspectRatio`, `getRealMetrics`, `requestPermissions`; edge-to-edge insets
- [x] Add `.gitignore`
- [x] `git rm -r --cached` the tracked `.gradle/`, `.idea/`, `local.properties`, and `app/build/`
      (the latter held stale `.dex` files from the old translate feature, long since removed
      from source, plus a `local.properties` leaking the original author's local Windows path)
- [x] Drop translation code
- [ ] Keep Apache-2.0 headers on files derived from the codelab; add LICENSE

## 1. Lookalike engine (core module)
- [x] Port `lookalike.py` to Kotlin, port `test_ref.py` cases to JUnit (standalone Gradle build, `./gradlew test` 12/12)
- [ ] Load UTS #39 `confusables.txt`; punycode/IDNA decode; strip zero-width/bidi controls
- [ ] Export test vectors from the Python reference so both stay in lockstep
- [x] Protected-list storage (app-private; [ ] encrypt at rest)

## 2. Scan UI
- [x] Extract domains/URLs/emails from OCR text (`Extractor`, with tests)
- [x] Findings panel: severity, technique, imitated domain (build verified, not run on a device)
- [ ] Screenshot and paste input paths (exact code points, no OCR loss)
- [ ] OCR-confidence heuristic for suspected homoglyphs in camera mode

## 3. Permutation lab
- [ ] Generator screen with scope acknowledgement
- [ ] Export watchlist (CSV/TXT) for external DNS monitoring

## 4. GlyphCode
- [x] Offline codebook builder, first version (PIL/fontTools; proxy separability gate). See DESIGN section 4
- [x] First visual check: random jitter is visibly bad; smooth warp usable at about 2% (DESIGN section 4)
- [x] Recognizer for the isolated, known-text raster case (`tools/glyphcode_codec.py`): encode,
      render, classify, CRT-decode round trip against a real a-z codebook. Found and fixed a
      real bug along the way: the paper's n=5,k=3 CRT block never forms against this
      codebook's actual (small, collision-prone) capacities, so this ships n=3,k=2 by default
      (configurable via `--block-n`/`--block-k` for a future higher-capacity codebook). See
      DESIGN section 5.
- [x] Measure real bits/char and photo-decode error rate; document honestly (DESIGN section 5)
      -- for the clean-render/synthetic-degrade case only; a real print-scan or camera-photo
      measurement is still open, see below.
- [x] Fix block-assembly throughput: a lookahead search over pending carrier positions
      (`Codec.blocks()`, `--lookahead`) replaced the first version's oldest-first window,
      raising carrier letters packed into valid blocks from 62% to 84% on the same test text
      (DESIGN section 5). Remaining loss is this codebook's own capacity distribution (many
      repeated small values), not the assembly strategy.
- [ ] Distinctive-but-smooth perturbations (stroke weight, variable-font axes); perceptual metric; CNN gate
- [ ] Vector-PDF decoder (must find each glyph's position itself, unlike the recognizer's fixed
      per-glyph grid); screenshot round-trip tests
- [ ] CNN training with print/camera augmentation → TFLite (current recognizer uses the same
      template-matching proxy the builder uses, not a trained classifier)
- [ ] On-device decode; encoder UI
- [ ] Re-measure bits/char and error rate against an actual print-scan or camera-photo round
      trip, not just synthetic blur/noise

## 5. Reporting
- [ ] Per-scan evidence record (timestamp, source, findings) in a format that drops into
      the engagement finding workflow
