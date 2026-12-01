import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    alias(libs.plugins.kotlin.jvm)
    alias(libs.plugins.kotlin.serialization)
}

// Compiled by the installed JDK 21 to Java 17 bytecode (Android's desugared level); no
// toolchain block, so Gradle never downloads another JDK.
java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

kotlin {
    compilerOptions { jvmTarget.set(JvmTarget.JVM_17) }
}

dependencies {
    api(libs.ktor.server.core)
    api(libs.ktor.server.cio)
    implementation(libs.ktor.server.status.pages)
    implementation(libs.okhttp)
    implementation(libs.okhttp.coroutines)
    api(libs.kotlinx.serialization.json)
    api(libs.kotlinx.coroutines.core)
    // api: Backend.open can throw SQLiteException to the host.
    api(libs.androidx.sqlite.bundled)
    implementation(libs.slf4j.nop)

    testImplementation(libs.ktor.server.test.host)
    testImplementation(libs.kotlinx.coroutines.test)
    testImplementation(libs.androidx.sqlite.bundled.jvm)
    testImplementation(libs.kotlin.test.junit5)
    testImplementation(libs.junit.jupiter)
    testRuntimeOnly(libs.junit.platform.launcher)
}

tasks.test {
    useJUnitPlatform()
    // Tests read the repo's shared/ directly (prompts, data, conformance fixtures).
    systemProperty("defs.sharedDir", rootProject.file("../shared").absolutePath)
    systemProperty("defs.repoRoot", rootProject.file("..").absolutePath)
    // Files the tests read besides the classpath; without these a changed fixture, route list or
    // scanned source would leave the task up to date (or restore a cached pass).
    inputs.dir(rootProject.file("../shared")).withPropertyName("shared").withPathSensitivity(PathSensitivity.RELATIVE)
    inputs.file(rootProject.file("route-status.json")).withPropertyName("routeStatus").withPathSensitivity(PathSensitivity.RELATIVE)
    inputs.dir(rootProject.file("core/src/main")).withPropertyName("coreSources").withPathSensitivity(PathSensitivity.RELATIVE)
    inputs.dir(rootProject.file("app/src/main")).withPropertyName("appSources").withPathSensitivity(PathSensitivity.RELATIVE)
}
