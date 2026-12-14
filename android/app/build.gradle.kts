import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}
val mgxContractRegistry = groovy.json.JsonSlurper().parse(rootProject.file("../mgx/contracts/registry.json")) as Map<*, *>
val mgxContractVersion = mgxContractRegistry["contract_version"] as String
require(mgxContractVersion.isNotBlank()) { "Invalid shared MGX contract version" }

val mobileVersion = Properties().apply {
    rootProject.file("version.properties").inputStream().use { load(it) }
}
val mobileVersionName = mobileVersion.getProperty("versionName")
    ?: error("android/version.properties must define versionName")
val mobileVersionCode = mobileVersion.getProperty("versionCode")?.toIntOrNull()
    ?: error("android/version.properties must define integer versionCode")
val minimumVersionCode = mobileVersion.getProperty("minimumVersionCode")?.toIntOrNull()
    ?: error("android/version.properties must define integer minimumVersionCode")
require(Regex("^(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)$").matches(mobileVersionName)) {
    "MGX Mobile versionName must use MAJOR.MINOR.PATCH"
}
require(mobileVersionCode > 0) { "MGX Mobile versionCode must be positive" }
require(minimumVersionCode > 0 && minimumVersionCode <= mobileVersionCode) {
    "MGX Mobile minimumVersionCode must be positive and cannot exceed versionCode"
}

val releaseStorePath = providers.environmentVariable("ANDROID_KEYSTORE_PATH").orNull.orEmpty()
val releaseStorePassword = providers.environmentVariable("ANDROID_KEYSTORE_PASSWORD").orNull.orEmpty()
val releaseKeyAlias = providers.environmentVariable("ANDROID_KEY_ALIAS").orNull.orEmpty()
val releaseKeyPassword = providers.environmentVariable("ANDROID_KEY_PASSWORD").orNull.orEmpty()
val updatePublicKeyPem = providers.environmentVariable("MGX_UPDATE_PUBLIC_KEY_PEM").orElse("").get()
    .replace("\n", "\\n")

android {
    namespace = "com.molido.mgxmobile"
    compileSdk = 35
    defaultConfig {
        applicationId = "com.molido.mgxmobile"
        minSdk = 26
        targetSdk = 35
        versionCode = mobileVersionCode
        versionName = mobileVersionName
        buildConfigField("String", "MGX_CONTRACT_VERSION", "\"$mgxContractVersion\"")
        buildConfigField("String", "MGX_UPDATE_PUBLIC_KEY_PEM", "\"$updatePublicKeyPem\"")
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }
    signingConfigs {
        create("release") {
            storeFile = releaseStorePath.takeIf { it.isNotBlank() }?.let { file(it) }
            storePassword = releaseStorePassword
            keyAlias = releaseKeyAlias
            keyPassword = releaseKeyPassword
        }
    }
    buildTypes {
        debug { applicationIdSuffix = ".debug"; versionNameSuffix = "-debug" }
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("release")
        }
    }
    buildFeatures { compose = true; buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}
dependencies {
    implementation(platform("androidx.compose:compose-bom:2024.12.01"))
    implementation("androidx.activity:activity-compose:1.10.0")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    debugImplementation("androidx.compose.ui:ui-tooling")
    implementation("androidx.camera:camera-camera2:1.7.0")
    implementation("androidx.camera:camera-lifecycle:1.4.1")
    implementation("androidx.camera:camera-view:1.4.1")
    // Pure-Java QR decoder (no Google Play services dependency).
    implementation("com.google.zxing:core:3.5.3")
    testImplementation("junit:junit:4.13.2")
    // Real org.json for JVM unit tests (android.jar ships stubs only).
    testImplementation("org.json:json:20240303")
}

tasks.configureEach {
    if (name == "validateSigningRelease") {
        doFirst {
            check(releaseStorePath.isNotBlank() && file(releaseStorePath).isFile) {
                "Release signing keystore is missing; configure the protected mgx-production-release environment"
            }
            check(releaseStorePassword.isNotBlank() && releaseKeyAlias.isNotBlank() && releaseKeyPassword.isNotBlank()) {
                "Release signing credentials are incomplete"
            }
        }
    }
}
