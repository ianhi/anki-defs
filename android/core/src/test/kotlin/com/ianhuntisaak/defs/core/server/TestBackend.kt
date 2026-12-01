package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.Platform
import com.ianhuntisaak.defs.core.anki.AnkiTransport
import com.ianhuntisaak.defs.core.anki.FakeTransport
import com.ianhuntisaak.defs.core.cost.Gateway
import com.ianhuntisaak.defs.core.cost.ScriptedProvider
import com.ianhuntisaak.defs.core.settings.InMemorySecretStore
import com.ianhuntisaak.defs.core.shared.AssetSource
import com.ianhuntisaak.defs.core.shared.DirectoryAssetSource
import kotlinx.coroutines.runBlocking
import java.io.File
import java.nio.file.Files
import java.nio.file.Path

/**
 * A [Backend] over [transport] built by the app's own composition root: the repo's `shared/`, a
 * temp data dir, in-memory secrets, and a [provider] that by default fails the test on any paid call.
 */
fun testBackend(
    transport: AnkiTransport = FakeTransport(),
    provider: ScriptedProvider = ScriptedProvider { error("unexpected paid call: ${it.user.take(40)}") },
    dataDir: Path = Files.createTempDirectory("backend"),
): Backend = runBlocking {
    val platform = Platform(
        assets = DirectoryAssetSource(File(System.getProperty("defs.repoRoot"))),
        dataDir = dataDir,
        secrets = InMemorySecretStore(),
        anki = transport,
    )
    Backend.open(platform) { parts ->
        with(parts) { Gateway(provider, config, models, prices, circuit, usageLog, limits, clock) }
    }
}

/** Server dependencies for a route test: [testBackend] plus the client files in [assets]. */
fun testDeps(
    transport: FakeTransport = FakeTransport(),
    assets: AssetSource = AssetSource { null },
    provider: ScriptedProvider? = null,
): ServerDeps {
    val backend = if (provider == null) testBackend(transport) else testBackend(transport, provider)
    return ServerDeps("android", assets, backend)
}
