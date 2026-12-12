import javax.inject.Inject

plugins {
    alias(libs.plugins.android.application)
}

val repoRoot = rootProject.layout.projectDirectory.dir("..")

val gitVersionCode = providers.exec {
    workingDir = repoRoot.asFile
    commandLine("git", "rev-list", "--count", "HEAD")
    isIgnoreExitValue = true
}.standardOutput.asText.map { output ->
    output.trim().toIntOrNull() ?: run {
        logger.warn("Git revision count is unavailable; using versionCode 1.")
        1
    }
}

// "0.1.<commit count>-<short hash>": the count is the versionCode, the hash names the commit.
val gitVersionName = providers.exec {
    workingDir = repoRoot.asFile
    commandLine("git", "rev-parse", "--short", "HEAD")
    isIgnoreExitValue = true
}.standardOutput.asText.zip(gitVersionCode) { hash, code ->
    hash.trim().ifEmpty { null }?.let { "0.1.$code-$it" } ?: "0.1.$code"
}

fun releaseSetting(name: String, environmentName: String): Provider<String> =
    providers.gradleProperty("defs.release.$name")
        .orElse(providers.environmentVariable(environmentName))
        .filter { it.isNotEmpty() }

val releaseSigningSettings = mapOf(
    "storeFile" to releaseSetting("storeFile", "DEFS_RELEASE_STORE_FILE"),
    "storePassword" to releaseSetting("storePassword", "DEFS_RELEASE_STORE_PASSWORD"),
    "keyAlias" to releaseSetting("keyAlias", "DEFS_RELEASE_KEY_ALIAS"),
    "keyPassword" to releaseSetting("keyPassword", "DEFS_RELEASE_KEY_PASSWORD"),
)
val missingReleaseSigningSettings = releaseSigningSettings.filterNot { it.value.isPresent }.keys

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
        versionCode = gitVersionCode.get()
        versionName = gitVersionName.get()

        ndk {
            abiFilters += listOf("arm64-v8a", "x86_64")
        }
    }

    signingConfigs {
        if (missingReleaseSigningSettings.isEmpty()) {
            create("release") {
                storeFile = file(releaseSigningSettings.getValue("storeFile").get())
                storePassword = releaseSigningSettings.getValue("storePassword").get()
                keyAlias = releaseSigningSettings.getValue("keyAlias").get()
                keyPassword = releaseSigningSettings.getValue("keyPassword").get()
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            if (missingReleaseSigningSettings.isEmpty()) {
                signingConfig = signingConfigs.getByName("release")
            }
        }
        // The release build (R8, shrinking) with the debug key and its own id, so the minified app
        // installs next to the debug one on the emulator: `scripts/android-install.sh --release-check`.
        create("releaseCheck") {
            initWith(getByName("release"))
            signingConfig = signingConfigs.getByName("debug")
            applicationIdSuffix = ".check"
            versionNameSuffix = "-check"
            matchingFallbacks += listOf("release")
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

tasks.matching { it.name == "preReleaseBuild" }.configureEach {
    if (missingReleaseSigningSettings.isNotEmpty()) {
        logger.warn(
            "Building an unsigned release APK; missing ${missingReleaseSigningSettings.joinToString()}. " +
                "Set all four defs.release.* Gradle properties or DEFS_RELEASE_* environment variables to sign it.",
        )
    }
}

dependencies {
    implementation(project(":core"))
    implementation(libs.androidx.core)
    implementation(libs.androidx.webkit)
}
