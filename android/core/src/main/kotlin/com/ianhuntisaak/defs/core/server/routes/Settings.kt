package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.server.ClientError
import com.ianhuntisaak.defs.core.server.receiveJson
import com.ianhuntisaak.defs.core.server.respondError
import com.ianhuntisaak.defs.core.server.respondJson
import com.ianhuntisaak.defs.core.settings.Settings
import com.ianhuntisaak.defs.core.settings.SettingsFields
import com.ianhuntisaak.defs.core.shared.DataFile
import io.ktor.http.HttpStatusCode
import io.ktor.server.routing.Route
import io.ktor.server.routing.get
import io.ktor.server.routing.put
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder
import kotlinx.serialization.json.JsonEncoder
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.encodeToJsonElement
import kotlinx.serialization.json.jsonObject
import java.io.IOException

/** What TTS will do for one language (`TtsEffective` in `shared/types.ts`). */
@Serializable
private data class TtsEffective(
    val provider: String?,
    val providerName: String?,
    val voiceCount: Int,
    val reason: String?,
    val locale: String,
    val sample: String?,
)

/**
 * The read-only fields `GET`/`PUT /api/settings` add to the settings. The Keystore is always
 * there, so keys never need a plain-text consent. TTS routing is not ported yet: `_ttsEffective`
 * is empty and the client falls back to the browser voice.
 */
@Serializable
private data class SettingsMeta(
    @SerialName("_keyringAvailable") val keyringAvailable: Boolean = true,
    @SerialName("_insecureStorageConsent") val insecureStorageConsent: Boolean = false,
    @SerialName("_ttsEffective") val ttsEffective: Map<String, TtsEffective> = emptyMap(),
)

/** The settings a client sees, flat, with the server-owned fields left out, plus [SettingsMeta]. */
@Serializable(with = SettingsViewSerializer::class)
private class SettingsView(val masked: Settings, val serverOwned: List<String>)

private object SettingsViewSerializer : KSerializer<SettingsView> {
    override val descriptor: SerialDescriptor = SettingsMeta.serializer().descriptor

    override fun serialize(encoder: Encoder, value: SettingsView) {
        val json = (encoder as? JsonEncoder ?: throw SerializationException("settings encode as JSON only")).json
        val settings = json.encodeToJsonElement(Settings.serializer(), value.masked).jsonObject
        val meta = json.encodeToJsonElement(SettingsMeta.serializer(), SettingsMeta()).jsonObject
        encoder.encodeJsonElement(JsonObject(settings.filterKeys { it !in value.serverOwned } + meta))
    }

    override fun deserialize(decoder: Decoder): SettingsView = throw SerializationException("settings view is write-only")
}

/**
 * `GET`/`PUT /api/settings`: API keys masked, the API token never in or out, a `null` in an
 * update meaning unchanged. Matches `routes/settings.py` (that module's TTS routes are Phase 2).
 */
fun Route.settingsRoutes(backend: Backend) {
    val fields = SettingsFields.parse(backend.shared.data(DataFile.SettingsFields))
    val store = backend.settings

    fun view(settings: Settings) = SettingsView(fields.masked(settings), fields.serverOwnedFields)

    get("/api/settings") {
        call.respondJson(view(withContext(Dispatchers.IO) { store.settings() }))
    }

    put("/api/settings") {
        val body = call.receiveJson<JsonObject>()
        val update = try {
            fields.parseUpdate(body)
        } catch (e: SerializationException) {
            throw ClientError(400, "Invalid settings: ${e.message}")
        }
        try {
            call.respondJson(view(withContext(Dispatchers.IO) { store.save(update) }))
        } catch (e: IOException) {
            call.respondError(HttpStatusCode.InternalServerError, e.message ?: "Could not save the settings")
        }
    }
}
