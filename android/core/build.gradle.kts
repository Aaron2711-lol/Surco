import org.jetbrains.kotlin.gradle.dsl.JvmTarget

// El núcleo de Surco: etiquetas, biblioteca, letras y listas. No usa nada de Android, así que se prueba sin emulador.
plugins {
    alias(libs.plugins.kotlin.jvm)
}

kotlin {
    compilerOptions {
        jvmTarget = JvmTarget.JVM_17
        freeCompilerArgs.add("-Xjdk-release=17") // nada más nuevo: en un teléfono no existiría
        allWarningsAsErrors = true
    }
}

java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

dependencies {
    compileOnly(libs.json) // Android ya lo trae
    testImplementation(System.getenv("SURCO_JSON")?.let { files(it) } ?: libs.json) // SURCO_JSON: el org.json de un Android de verdad, que no es idéntico
    testImplementation(libs.sqlite)
    testImplementation(kotlin("test-junit"))
}

// Música inventada y lo que surco.py entiende de ella: la app debe entender exactamente lo mismo.
val contract = tasks.register<Exec>("contrato") {
    val repo = rootDir.parentFile
    val out = layout.buildDirectory.dir("contrato")
    inputs.files(repo.resolve("surco.py"), repo.resolve("tests/base.py"), repo.resolve("tests/contrato.py"), repo.resolve("tests/alac.py"), fileTree(repo.resolve("tests/alac")))
    outputs.dir(out)
    workingDir = repo
    commandLine("python3", "-m", "tests.contrato", out.get().asFile.path)
}

tasks.test {
    dependsOn(contract)
    systemProperty("surco.contrato", layout.buildDirectory.dir("contrato").get().asFile.path)
    inputs.dir(layout.buildDirectory.dir("contrato"))
    val english = rootDir.parentFile.resolve("web/en.json")
    inputs.file(english)
    inputs.file(english.resolveSibling("index.html")) // de ahí salen los colores de los discos sin portada
    systemProperty("surco.ingles", english.path)
    systemProperty("surco.programa", rootDir.parentFile.resolve("surco.py").path) // la sincronización se prueba contra el Surco de verdad
    maxHeapSize = "256m" // como la memoria de una app en un celular
    testLogging { exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL }
}
