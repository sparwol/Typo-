# Toolchain status

## `core/` (done, verified)
Standalone modern build: Gradle 9.1.0 wrapper, Kotlin 2.2.20, JVM 17 bytecode, JUnit 4.13.2.
No Android SDK needed.

```
cd core && ./gradlew test      # 12/12 pass (verified on JDK 25 / Gradle 9.1.0)
```

It is intentionally **not** included from the root `settings.gradle`, because the root
project is still the legacy build (below) and cannot load Kotlin 2.x.

## `app/` (migrated; builds, not yet run on a device)
Gradle 9.9.3 (wrapper, pinned by SHA-256), Android Gradle Plugin 9.5.3 (built-in Kotlin),
Kotlin DSL, compileSdk 37, targetSdk 35, minSdk 24, JVM 17, `namespace`/`applicationId`
`com.wolfe.typo`. `:app:assembleDebug` succeeds on Linux with JDK 25 and the SDK in
`~/Android/Sdk` (4 min on a warm cache; first build is much longer). `core/` is attached as
a composite build (`includeBuild("core")`) and `:app` depends on it as
`com.wolfe.typo:typo-core` (verified: its classes are in the APK).

What changed in the code
* `kotlinx.android.synthetic` -> ViewBinding in `MainFragment`.
* CameraX beta05 -> 1.7.0 (`viewFinder.surfaceProvider`); ML Kit text recognition 19
  (`TextRecognizerOptions.DEFAULT_OPTIONS`); language-id 17, translate 17.
* `lifecycle-extensions` -> `viewmodel-ktx` + `livedata-ktx`; `Transformations.switchMap`
  -> `LiveData.switchMap`; no-arg `Handler()` -> main-looper `Handler`.
* Manifest: `package` moved to Gradle `namespace`; activity marked `exported`.
* `SurfaceHolder.Callback` params are non-null; `lockCanvas()` result is null-checked.
* Three latent bugs fixed: `SmoothedMutableLiveData` never canceled its pending callback
  (it used a different `Handler` each time); an `ImageUtils` error message used `$(..)`
  instead of `${..}`; and `TextAnalyzer` never closed its ML Kit `TextRecognizer`, leaking
  the on-device model handle every time the camera was rebound (rotation, or leaving and
  re-entering the scan screen) — it's now closed via a `DefaultLifecycleObserver` tied to
  the fragment's view lifecycle.

**Not verified**
* Nothing has been run: no emulator (the VM has no KVM) and no device test. Camera
  preview, OCR and the translate flow are untested after the CameraX/ML Kit jump.
* Remaining deprecation warnings: `setTargetAspectRatio` (move to `ResolutionSelector`),
  `Display.getRealMetrics`, `requestPermissions` (use the Activity Result API).
* targetSdk 35 enforces edge-to-edge; the layout has not been given window-inset handling,
  so the camera view may sit under the status bar.
* The release build, ProGuard/R8 and signing are unconfigured.

## Scan screen (core wired in)
The translate flow is gone (and with it the `translate`/`language-id` dependencies). The
camera OCR text feeds `Scanner.scan(text, protectedDomains)` from `core`; findings are shown
below the preview. The protected list is edited in-app and kept in app-private
SharedPreferences (not yet encrypted). **Untested on a device**: the build passes, but the
camera/OCR/UI path has not been run.

## Building on Windows (Android Studio)
* Open the `repo` folder (`...\Share\Projects\Typo\repo`). Let Studio use its bundled JDK
  (17+ required) and the wrapper's Gradle 9.9.3.
* Install SDK Platform **37** (and build-tools) from Studio's SDK Manager if prompted.
* Studio writes its own `local.properties` (`sdk.dir=C:\...`). That file is gitignored but is
  still tracked in the repo and currently holds a stale path; do not commit it. On Linux
  use `ANDROID_HOME=$HOME/Android/Sdk` instead.
* Building directly on the shared folder (`vboxsf`) is slow. If it is painful, copy the
  folder to a local drive for building, or set `GRADLE_USER_HOME` to local storage.
* A prebuilt debug APK is at `Projects/Typo/artifacts/typo-debug-2026-12-04.apk` (outside
  the repo) for sideloading to a phone with `adb install`.
