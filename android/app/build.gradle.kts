import javax.inject.Inject

plugins {
    alias(libs.plugins.android.application)
}

val repoRoot = rootProject.layout.projectDirectory.dir("..")

// Builds client/dist when any client source is newer (Gradle's up-to-date check on the declared
// inputs and outputs).
val buildClient = tasks.register<Exec>("buildClient") {
    workingDir = repoRoot.asFile
    commandLine("npm", "run", "build:client")
    inputs.dir(repoRoot.dir("client/src"))
    inputs.dir(repoRoot.dir("shared")).optional()
    inputs.files(repoRoot.files("client/index.html", "client/package.json", "client/vite.config.ts"))
    outputs.dir(repoRoot.dir("client/dist"))
}

/** Copies shared data and the built client into a generated assets directory. */
abstract class StageAssets : DefaultTask() {
    @get:InputFiles @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val shared: ConfigurableFileCollection

    @get:InputFiles @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val web: ConfigurableFileCollection

    @get:Internal abstract val sharedRoot: DirectoryProperty
    @get:Internal abstract val webRoot: DirectoryProperty

    @get:OutputDirectory abstract val outputDir: DirectoryProperty

    @get:Inject abstract val fs: FileSystemOperations

    @TaskAction
    fun stage() {
        fs.sync {
            into(outputDir)
            from(sharedRoot) {
                include(SHARED_DIRS.map { "$it/**" })
                into("shared")
            }
            from(webRoot) { into("web") }
        }
    }

    companion object {
        /** The shared/ directories the backend reads at runtime. */
        val SHARED_DIRS = listOf("prompts", "languages", "defaults", "data", "schema")
    }
}

val stageAssets = tasks.register<StageAssets>("stageAssets") {
    dependsOn(buildClient)
    val sharedDir = repoRoot.dir("shared")
    sharedRoot.set(sharedDir)
    webRoot.set(repoRoot.dir("client/dist"))
    shared.from(StageAssets.SHARED_DIRS.map { sharedDir.dir(it) })
    web.from(repoRoot.dir("client/dist"))
}

androidComponents {
    onVariants { variant ->
        variant.sources.assets?.addGeneratedSourceDirectory(stageAssets, StageAssets::outputDir)
    }
}

android {
    namespace = "com.ianhuntisaak.defs"
    compileSdk {
        version = release(36) { minorApiLevel = 1 }
    }

    defaultConfig {
        applicationId = "com.ianhuntisaak.defs"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"

        ndk {
            abiFilters += listOf("arm64-v8a", "x86_64")
        }
    }

    buildFeatures {
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    packaging {
        resources {
            excludes += listOf("META-INF/INDEX.LIST", "META-INF/io.netty.versions.properties", "META-INF/*.kotlin_module")
        }
    }
}

dependencies {
    implementation(project(":core"))
    implementation(libs.androidx.core)
}
