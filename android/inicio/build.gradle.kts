import org.jetbrains.kotlin.gradle.dsl.JvmTarget

// Una pantalla de inicio de mentiras para tests/celular.py: pone el widget del tamaño que se le pida. No va dentro de la app.
plugins {
    alias(libs.plugins.android.app)
}

android {
    namespace = "surco.inicio"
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
