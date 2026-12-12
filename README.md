# Typo+

An Android app for spotting **text that is lying to you**: lookalike domains, homoglyph
spoofs, bitsquats and transposed brand names, read straight off a camera frame, a screenshot,
or pasted text. A second module explores **glyph-perturbation text encoding**
(after [FontCode](https://www.cs.columbia.edu/cg/fontcode/), Xiao, Zhang & Zheng, SIGGRAPH 2018):
hiding and recovering data in the shapes of letters.

Built for offensive-security practitioners: phishing-resilience assessments, brand-exposure
work, physical/onsite tests where the "evidence" is a photo of a screen or a printed page.

> **Status:** early, but the Scan screen is wired end-to-end. Camera OCR (ML Kit, forked from
> Google's translate codelab, Apache-2.0) feeds the lookalike-detection engine in `core/`
> (Kotlin, with a Python reference under `reference/`) and renders findings below the preview.
> `:app:assembleDebug` succeeds; it has **not** been run on a physical device or emulator yet
> (no KVM in the dev environment — see `docs/TOOLCHAIN.md`), so the camera/OCR/findings path
> is unverified in practice even though the code path exists and `core`'s engine itself is
> fully tested (`cd core && ./gradlew test`, 19 cases, all passing).

## Modules

| Module | What it does | State |
|---|---|---|
| **Scan** | Camera/screenshot OCR → extract domains, emails, URLs → analyze | Wired up: OCR -> `Scanner` -> findings panel; builds, not yet run on a device |
| **Lookalike analysis** | Flags homoglyph, mixed-script, `rn`→`m` style ASCII confusion, bitsquat, transposition, omission, repetition, TLD swap against a protected-domain list | Python reference + Kotlin port, 12 tests each (`reference/`, `core/`) |
| **Permutation lab** | Generates the same permutation classes for a domain you are authorized to assess (watchlists, takedown sweeps) | Reference impl done |
| **GlyphCode** | FontCode-style encode/decode: payload → per-letter glyph variants with Chinese-Remainder error correction | CRT ECC done (Python + Kotlin); offline codebook builder in `tools/`; recognizer first version done for the isolated, known-text raster case (`tools/glyphcode_codec.py`), clean through synthetic degrade ~1.0, falls off past ~1.2-1.4 (DESIGN section 5); vector-PDF decoder and a trained/on-device classifier are still open |

## What the lookalike engine catches

| Technique | Example (protected: `paypal.com`) | How it is detected |
|---|---|---|
| Homoglyph | `pаypal.com` (Cyrillic `а`) | Visual-skeleton fold equals the protected skeleton and non-ASCII is present |
| Mixed script | Latin + Cyrillic in one label | Unicode script set of the label has more than one member |
| ASCII confusion | `rnicrosoft.com` for `microsoft.com` | `rn→m`, `vv→w`, `0→o`, `1→l` folding |
| Bitsquat | `pcypal.com` (`a` ^ 0x02 = `c`) | Candidate is in the one-bit-flip set of the protected label (only DNS-valid results kept) |
| Transposition | `paypla.com` | Candidate is in the adjacent-swap set |
| Omission / repetition | `paypl.com`, `paypaal.com` | Candidate is in the drop / double set |
| TLD swap | `paypal.co` | Same label, different TLD |

Each finding carries a severity 1 to 5; the report score is the max.

## Layout

```
app/          Android app (Kotlin, CameraX 1.7, ML Kit on-device OCR); builds, not yet run on a device
core/         Standalone pure-JVM Kotlin build (Gradle 9.1, Kotlin 2.2): lookalike engine + CRT code + JUnit tests
reference/    Python reference implementation + tests (spec and test vectors)
tools/        build_codebook.py: offline GlyphCode codebook builder
              glyphcode_codec.py: encode/decode CLI for the isolated, known-text raster case
              glyphcode_selftest.py: regression tests for the above
docs/         DESIGN.md (architecture, GlyphCode design), ROADMAP.md, TOOLCHAIN.md
```

## Run the tests

```
cd core && ./gradlew test                 # Kotlin engine (needs a JDK 17+; no Android SDK)
cd reference && python3 -I test_ref.py   # Python reference
```

`app/`: `./gradlew :app:assembleDebug` (needs `ANDROID_HOME`, SDK platform 37); see `docs/TOOLCHAIN.md` for status and Windows/Android Studio notes.

## Responsible use

Typo+ is for authorized work: assessing organizations that have engaged you, defending
your own brands, research, and education. Generating lookalike permutations and registering
or using them against third parties without permission is out of scope and likely illegal.
GlyphCode is a text-watermarking / covert-channel research tool; do not use it to move
data out of environments you are not authorized to test. Analysis runs on-device: the lookalike engine
makes no network calls. (The merged APK still declares `INTERNET` via ML Kit / Play services,
which can fetch the OCR model; this has not been audited.)

## Credits

* Google ML Kit codelab (Apache-2.0) for the camera + OCR scaffold.
* Xiao, Zhang, Zheng. *FontCode: Embedding Information in Text Documents using Glyph
  Perturbation.* ACM TOG / SIGGRAPH 2018. This project is an independent re-implementation
  of the ideas, not affiliated with the authors, and no code from them is used.
