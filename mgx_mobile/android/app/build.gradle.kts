plugins { id("com.android.application") }
android {
    namespace = "ir.molido.mgxlan"
    compileSdk = 35
    defaultConfig {
        applicationId = "ir.molido.mgxlan.preview"
        minSdk = 24
        targetSdk = 35
        versionCode = 1
        versionName = "0.1.0-preview"
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}
dependencies {
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
}
