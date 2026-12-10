// Standalone, pure-JVM build (no Android SDK needed): `./gradlew test`
// Also consumed by :app as a composite build: implementation("com.wolfe.typo:typo-core").
plugins {
    kotlin("jvm") version "2.2.20"
}

// Coordinates used by the Android app's composite-build dependency substitution.
group = "com.wolfe.typo"
version = "0.1.0"

// Target JVM 17 bytecode with whatever JDK runs the build (no toolchain provisioning needed).
java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}
kotlin {
    compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) }
}

dependencies {
    testImplementation("junit:junit:4.13.2")
}

tasks.test {
    useJUnit()
    testLogging { events("passed", "failed", "skipped"); showStandardStreams = false }
}
