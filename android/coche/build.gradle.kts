import org.jetbrains.kotlin.gradle.dsl.JvmTarget

// Un coche de mentiras para tests/celular.py: le habla a la app igual que Android Auto. No va dentro de ella.
plugins {
    alias(libs.plugins.android.app)
}

android {
    namespace = "surco.coche"
    compileSdk = 36

    defaultConfig {
        minSdk = 30
        targetSdk = 36
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

kotlin {
    compilerOptions {
        jvmTarget = JvmTarget.JVM_17
        allWarningsAsErrors = true
    }
}

dependencies {
    implementation(libs.media)
}
