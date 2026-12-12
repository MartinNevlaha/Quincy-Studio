plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

android {
    namespace = "sk.quincy.mobile"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = "27.1.12297006"

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        // TODO: Specify your own unique Application ID (https://developer.android.com/studio/build/application-id.html).
        applicationId = "sk.quincy.mobile"
        // You can update the following values to match your application needs.
        // For more information, see: https://flutter.dev/to/review-gradle-config.
        minSdk = 26
        targetSdk = flutter.targetSdkVersion
        // Uses the version code from pubspec.yaml. When using split APKs, 1000 * ABI_VERSION
        // is added automatically by Flutter. (https://developer.android.com/studio/build/configure-apk-splits#configure-APK-versions)
        // You can force using the value of versionCode by specifying the `-P force-version-code-ignoring-abi=true`
        // flag during build.
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    buildTypes {
        release {
            // TODO: Add your own signing config for the release build.
            // Signing with the debug keys for now, so `flutter run --release` works.
            signingConfig = signingConfigs.getByName("debug")
            proguardFiles("proguard-rules.pro")
        }
    }

    packaging {
        jniLibs.excludes += setOf(
            "lib/armeabi-v7a/**",
            "lib/x86/**",
            "**/libsherpa-onnx-c-api.so",
            "**/libsherpa-onnx-cxx-api.so",
            "**/libLiteRtClGlAccelerator.so",
        )
    }

    androidResources {
        noCompress += "tflite"
        ignoreAssetsPattern = "piper-sk-lili-a00dfbca"
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter {
    source = "../.."
}

dependencies {
    implementation(files("libs/sherpa-onnx-1.13.8.aar"))
    implementation(files("libs/litert-2.1.4.aar"))
    implementation("org.jetbrains.kotlin:kotlin-stdlib:2.4.20")
}

val verifySpeechAssets by tasks.registering {
    val whisperAssets = listOf(
        "src/main/assets/models/whisper-tiny-sk-q5_1.bin",
        "src/main/jniLibs/arm64-v8a/libquincy_whisper.so",
        "src/main/jniLibs/x86_64/libquincy_whisper.so",
    ).map(project::file)
    val voiceDir = "src/main/assets/voices/piper-sk-lili-0ca208af"
    val piperAssets = listOf(
        "libs/sherpa-onnx-1.13.8.aar",
        "$voiceDir/sk_SK-lili-medium.onnx",
        "$voiceDir/tokens.txt",
        "$voiceDir/espeak-ng-data/sk_dict",
    ).map(project::file)
    val visionAssets = listOf(
        "libs/litert-2.1.4.aar",
        "src/main/assets/vision/model.tflite",
        "src/main/assets/vision/calibration.json",
    ).map(project::file)
    doLast {
        val missingWhisper = whisperAssets.filterNot { it.isFile && it.length() > 0 }
        check(missingWhisper.isEmpty()) {
            "Run mobile/native_whisper/prepare_android.sh before building. Missing: ${missingWhisper.joinToString()}"
        }
        val missingPiper = piperAssets.filterNot { it.isFile && it.length() > 0 }
        check(missingPiper.isEmpty()) {
            "Run mobile/prepare_piper_android.sh before building. Missing: ${missingPiper.joinToString()}"
        }
        val missingVision = visionAssets.filterNot { it.isFile && it.length() > 0 }
        check(missingVision.isEmpty()) {
            "Run python3 mobile/prepare_vision_android.py before building. Missing: ${missingVision.joinToString()}"
        }
    }
}

tasks.matching { it.name == "preBuild" }.configureEach { dependsOn(verifySpeechAssets) }
