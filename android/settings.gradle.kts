pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode = RepositoriesMode.FAIL_ON_PROJECT_REPOS
    repositories {
        google()
        mavenCentral()
    }
}
rootProject.name = "surco"
include(":core")
// Sin el SDK de Android todavía se puede trabajar en el núcleo.
if (System.getenv("ANDROID_HOME") != null || file("local.properties").exists()) include(":app", ":reloj", ":coche", ":inicio")
