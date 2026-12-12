package com.ianhuntisaak.defs.core.anki

import com.ianhuntisaak.defs.core.language.LanguageResolver
import com.ianhuntisaak.defs.core.settings.LanguageSettings
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.text.trimSpace
import kotlinx.serialization.Serializable

/** A note type that exists but lacks fields the app's version has (`MigrationInfo` of the 409 reply). */
@Serializable
data class PendingMigration(val modelName: String, val newFields: List<String>)

/** A template whose version is older than the app's (or has none), with what it would become. */
@Serializable
data class StaleTemplate(val name: String, val currentVersion: Int?, val current: CardTemplate, val proposed: CardTemplate)

/** One note type whose fields, templates or CSS differ from the app's (`NoteTypeIssue` in `shared/types.ts`). */
@Serializable
data class NoteTypeIssue(
    val modelName: String,
    val cardType: CardType,
    val latestVersion: Int,
    val missingFields: List<String>,
    val staleTemplates: List<StaleTemplate>,
    val cssOutdated: Boolean,
    /** Present only with [cssOutdated]. */
    val currentCss: String? = null,
    val proposedCss: String? = null,
)

/** A user-edited template replacing the rendered default; a side left null keeps the default. */
@Serializable
data class TemplateOverride(val front: String? = null, val back: String? = null)

/** The outcome of rewriting a note type's templates. */
sealed interface TemplateUpdate {
    data class Updated(val modelName: String, val version: Int) : TemplateUpdate

    /** The request named a language or note type that does not exist; [message] is for the client. */
    data class Refused(val message: String) : TemplateUpdate
}

/**
 * Creates, checks and migrates the note types of the languages studied, over a [store] that only
 * reads and writes; every decision is here. Matches `note_type_sync`.
 *
 * Migration rule: [ensure] only ever adds missing fields to an existing note type. Templates and
 * CSS are rewritten only by [updateTemplates], which the user triggers by approving a migration.
 *
 * Thread-safe: the note types already ensured are guarded by one lock, so two concurrent card adds
 * cannot both create the same missing note type.
 */
class NoteTypeSync(
    private val store: NoteTypeStore,
    private val catalog: NoteTypeCatalog,
    private val languages: LanguageResolver,
) {
    private data class Ensured(val prefix: String, val languageCode: String, val type: CardType)

    private val lock = Any()
    private val ensured = mutableMapOf<Ensured, String>()

    /**
     * The note type name of each of [types] for [language], creating the missing ones and adding
     * missing fields to existing ones. Asks the store only about types not ensured since startup.
     * Matches `note_type_sync.ensure_language_models`.
     */
    fun ensure(
        language: LanguageDefinition,
        prefix: String,
        ttsLocale: String,
        types: List<CardType> = CardType.entries,
    ): Map<CardType, String> = synchronized(lock) {
        val missing = types.filter { Ensured(prefix, language.code, it) !in ensured }
        if (missing.isNotEmpty()) {
            val existing = store.modelNames().toSet()
            for (type in missing) {
                val rendered = catalog.render(type, language, prefix, ttsLocale)
                if (rendered.modelName in existing) addMissingFields(rendered) else store.create(rendered)
                ensured[Ensured(prefix, language.code, type)] = rendered.modelName
            }
        }
        types.associateWith { ensured.getValue(Ensured(prefix, language.code, it)) }
    }

    /**
     * Note types of [language] that exist but lack fields. Changes nothing; a note type that does
     * not exist yet will be created, not migrated, and one ensured since startup is skipped.
     * Matches `note_type_sync.check_pending_migrations`.
     */
    fun pendingMigrations(
        language: LanguageDefinition,
        prefix: String,
        ttsLocale: String,
        types: List<CardType> = CardType.entries,
    ): List<PendingMigration> {
        val unchecked = synchronized(lock) { types.filter { Ensured(prefix, language.code, it) !in ensured } }
        if (unchecked.isEmpty()) return emptyList()
        val existing = store.modelNames().toSet()
        return unchecked.mapNotNull { type ->
            val rendered = catalog.render(type, language, prefix, ttsLocale)
            if (rendered.modelName !in existing) return@mapNotNull null
            val newFields = rendered.fields.missingFrom(store.fieldNames(rendered.modelName))
            PendingMigration(rendered.modelName, newFields).takeIf { newFields.isNotEmpty() }
        }
    }

    /**
     * One issue per note type of the app (named `<prefix>-…`) with missing fields, stale templates
     * or CSS that differs. Changes nothing. Matches `note_type_sync.check_template_versions`.
     */
    fun templateIssues(settings: LanguageSettings, prefix: String): List<NoteTypeIssue> =
        store.modelNames().filter { it.startsWith("$prefix-") }.mapNotNull { modelName ->
            val parsed = parse(modelName, prefix)
            val language = languages.known(parsed.languageCode, settings) ?: return@mapNotNull null
            issueFor(modelName, catalog.render(parsed.type, language, prefix, settings.ttsLocale(language)), parsed.type)
        }

    private fun issueFor(modelName: String, rendered: RenderedNoteType, type: CardType): NoteTypeIssue? {
        val missingFields = rendered.fields.missingFrom(store.fieldNames(modelName))
        val live = store.readModel(modelName)
        val stale = rendered.templates.mapNotNull { (name, proposed) ->
            val current = live.templates[name] ?: CardTemplate("", "")
            val currentVersion = listOfNotNull(templateVersion(current.front), templateVersion(current.back)).minOrNull()
            StaleTemplate(name, currentVersion, current, proposed)
                .takeIf { currentVersion == null || currentVersion < rendered.version }
        }
        val cssOutdated = live.css.trimSpace() != rendered.css.trimSpace()
        if (missingFields.isEmpty() && stale.isEmpty() && !cssOutdated) return null
        return NoteTypeIssue(
            modelName = modelName,
            cardType = type,
            latestVersion = rendered.version,
            missingFields = missingFields,
            staleTemplates = stale,
            cssOutdated = cssOutdated,
            currentCss = live.css.takeIf { cssOutdated },
            proposedCss = rendered.css.takeIf { cssOutdated },
        )
    }

    /**
     * Rewrites a note type's templates and CSS (the user approved), adding missing fields first.
     * [overrides] (by template name) replace the rendered default of the templates they name;
     * [cssOverride] replaces the rendered CSS. Refuses a name that is not exactly the app's own note
     * type, so the user's note types are never written. Matches `note_type_sync.update_model_templates`.
     */
    fun updateTemplates(
        modelName: String,
        prefix: String,
        settings: LanguageSettings,
        overrides: Map<String, TemplateOverride> = emptyMap(),
        cssOverride: String? = null,
    ): TemplateUpdate {
        val parsed = parse(modelName, prefix)
        val language = languages.known(parsed.languageCode, settings)
            ?: return TemplateUpdate.Refused("Unknown language code: ${parsed.languageCode}")
        val rendered = catalog.render(parsed.type, language, prefix, settings.ttsLocale(language))
        if (modelName != rendered.modelName) return TemplateUpdate.Refused("Not a note type of this app: $modelName")
        if (modelName !in store.modelNames()) return TemplateUpdate.Refused("Model not found: $modelName")
        addMissingFields(rendered)
        val templates = rendered.templates.mapValues { (name, default) ->
            val override = overrides[name]
            CardTemplate(override?.front ?: default.front, override?.back ?: default.back)
        }
        store.writeTemplatesAndCss(modelName, templates, cssOverride ?: rendered.css)
        return TemplateUpdate.Updated(modelName, rendered.version)
    }

    private fun addMissingFields(rendered: RenderedNoteType) {
        val newFields = rendered.fields.missingFrom(store.fieldNames(rendered.modelName))
        if (newFields.isNotEmpty()) store.addFields(rendered.modelName, newFields)
    }

    private fun NoteTypeStore.create(rendered: RenderedNoteType) =
        createModel(rendered.modelName, rendered.fields, rendered.css, rendered.isCloze, rendered.templates)

    private fun List<String>.missingFrom(existing: List<String>): List<String> {
        val have = existing.toSet()
        return filter { it !in have }
    }

    /**
     * The card type and language code an app-created note type name encodes (`<prefix>-<code><suffix>`).
     * The longest matching suffix wins, so `…-mc-cloze` is a multiple-choice cloze and not a cloze of
     * the language `…-mc`; no suffix means vocab.
     */
    private fun parse(modelName: String, prefix: String): ParsedModelName {
        val remainder = modelName.removePrefix("$prefix-")
        val type = CardType.entries
            .filter { catalog[it].modelNameSuffix.isNotEmpty() && remainder.endsWith(catalog[it].modelNameSuffix) }
            .maxByOrNull { catalog[it].modelNameSuffix.length }
            ?: CardType.Vocab
        return ParsedModelName(type, remainder.removeSuffix(catalog[type].modelNameSuffix))
    }
}

private data class ParsedModelName(val type: CardType, val languageCode: String)
