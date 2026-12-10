/*
 * Typo+ Android app. Originally derived from Google's ML Kit translate codelab (Apache-2.0).
 */
plugins {
    id("com.android.application")
    // Kotlin support is built into AGP 9 (no separate kotlin-android plugin).
}

android {
    namespace = "com.wolfe.typo"
    compileSdk = 37

    defaultConfig {
        applicationId = "com.wolfe.typo"
        minSdk = 24
        targetSdk = 35
        versionCode = 1
        versionName = "1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    buildFeatures {
        viewBinding = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    implementation("androidx.appcompat:appcompat:1.8.0")
    implementation("androidx.core:core-ktx:1.19.1")
    implementation("androidx.fragment:fragment-ktx:1.9.1")
    implementation("androidx.constraintlayout:constraintlayout:2.2.2")
    implementation("androidx.lifecycle:lifecycle-viewmodel-ktx:2.11.1")
    implementation("androidx.lifecycle:lifecycle-livedata-ktx:2.11.1")

    // CameraX
    val cameraxVersion = "1.7.0"
    implementation("androidx.camera:camera-core:$cameraxVersion")
    implementation("androidx.camera:camera-camera2:$cameraxVersion")
    implementation("androidx.camera:camera-lifecycle:$cameraxVersion")
    implementation("androidx.camera:camera-view:$cameraxVersion")

    // ML Kit on-device text recognition (translate and language-id were dropped with the translate UI)
    implementation("com.google.android.gms:play-services-mlkit-text-recognition:19.0.2")

    // Lookalike engine: composite build, see ../settings.gradle.kts and ../core
    implementation("com.wolfe.typo:typo-core")

    testImplementation("junit:junit:4.13.2")
}
