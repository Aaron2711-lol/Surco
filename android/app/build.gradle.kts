import org.jetbrains.kotlin.gradle.dsl.JvmTarget

// La app: la página de siempre en un WebView, y en Kotlin lo que en Android tiene que ser nativo.
plugins {
    alias(libs.plugins.android.app)
}

// El número de versión vive en un solo lugar: surco.py.
val release = Regex("(?m)^VERSION = \"(\\d+)\\.(\\d+)\\.(\\d+)\"").find(rootDir.parentFile.resolve("surco.py").readText())!!.groupValues.drop(1).map { it.toInt() }

android {
    namespace = "surco.app"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.aaron2711_lol.surco"
        minSdk = 30
        targetSdk = 36
        versionCode = release[0] * 10_000 + release[1] * 100 + release[2]
        versionName = release.joinToString(".")
    }

    sourceSets["main"].assets.directories += "../../web" // la página misma, sin otra copia
    sourceSets["main"].res.directories += "../icono" // el mismo del reloj

    buildTypes {
        debug {
            applicationIdSuffix = ".prueba" // puede convivir con la versión publicada
            versionNameSuffix = "-prueba"
        }
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
        }
        create("prueba") { // la publicada, pero convive con ella, se firma con la llave de depuración y su página se puede revisar por adb
            initWith(getByName("release"))
            applicationIdSuffix = ".prueba"
            versionNameSuffix = "-prueba"
            signingConfig = signingConfigs.getByName("debug")
        }
    }

    packaging {
        resources.excludes += listOf("kotlin/**", "DebugProbesKt.bin") // solo sirven para depurar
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
    implementation(project(":core"))
    implementation(libs.media3.exoplayer)
    implementation(libs.media3.session)
    implementation(libs.webkit)
    implementation(libs.window) // por dónde se dobla el teléfono
}
