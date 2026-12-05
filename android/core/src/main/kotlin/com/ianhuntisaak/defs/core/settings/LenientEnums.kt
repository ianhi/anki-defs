package com.ianhuntisaak.defs.core.settings

import com.ianhuntisaak.defs.core.anki.CardType
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonTransformingSerializer
import com.ianhuntisaak.defs.core.text.stringOrNull

/**
 * A list of [CardType]s that drops entries that are not one (an unknown name, a number), so a
 * value this build does not know never makes the stored settings unreadable.
 */
object LenientCardTypesSerializer :
    JsonTransformingSerializer<List<CardType>>(ListSerializer(CardType.serializer())) {
    override fun transformDeserialize(element: JsonElement): JsonElement {
        if (element !is JsonArray) return element
        return JsonArray(element.filter { entry -> entry.stringOrNull()?.let(CardType::fromWire) != null })
    }
}
