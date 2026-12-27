import org.jetbrains.kotlin.gradle.dsl.JvmTarget

// La app del reloj (Wear OS): lleva música de la computadora y la toca sin el teléfono. Con vistas de Android: un reloj no tiene WebView.
plugins {
    alias(libs.plugins.android.app)
}

// El número de versión vive en un solo lugar: surco.py.
val release = Regex("(?m)^VERSION = \"(\\d+)\\.(\\d+)\\.(\\d+)\"").find(rootDir.parentFile.resolve("surco.py").readText())!!.groupValues.drop(1).map { it.toInt() }

android {
    namespace = "surco.reloj"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.aaron2711_lol.surco.reloj" // con la del teléfono, abrir ahí este archivo por error reemplazaría su app
        minSdk = 30
        targetSdk = 35 // con 36, Wear OS 6 la deja siempre a la vista con la pantalla atenuada, y eso gasta batería
        versionCode = release[0] * 10_000 + release[1] * 100 + release[2]
        versionName = release.joinToString(".")
    }

    sourceSets["main"].res.directories += "../icono"

    buildTypes {
        debug {
            applicationIdSuffix = ".prueba"
            versionNameSuffix = "-prueba"
        }
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
        }
        create("prueba") { // la publicada, pero convive con ella y se firma con la llave de depuración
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

// Los textos en inglés son los de la página. Las licencias piden ir con lo que traen: las bibliotecas y las letras.
abstract class Texts : DefaultTask() {
    @get:InputFiles @get:PathSensitive(PathSensitivity.NAME_ONLY) abstract val from: ConfigurableFileCollection
    @get:OutputDirectory abstract val to: DirectoryProperty
    @TaskAction fun copy() = from.forEach { it.copyTo(to.get().file(it.name).asFile, overwrite = true) }
}
val texts = tasks.register<Texts>("textos") {
    from.from(listOf("en.json", "licencias.txt", "fonts/OFL-Archivo.txt", "fonts/OFL-CourierPrime.txt").map { rootDir.parentFile.resolve("web/$it") })
}
androidComponents.onVariants { it.sources.assets?.addGeneratedSourceDirectory(texts, Texts::to) }

dependencies {
    implementation(project(":core"))
    implementation(libs.media3.exoplayer)
    implementation(libs.media3.session)
    implementation(libs.media3.ui) // pedir los audífonos como lo hace Wear OS
}
