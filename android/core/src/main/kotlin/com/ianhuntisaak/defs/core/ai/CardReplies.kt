package com.ianhuntisaak.defs.core.ai

import com.ianhuntisaak.defs.core.cards.CardValidation
import com.ianhuntisaak.defs.core.cards.ModelJson
import com.ianhuntisaak.defs.core.cards.parseModelJsonHealing
import com.ianhuntisaak.defs.core.cards.validateCardResponses
import com.ianhuntisaak.defs.core.cost.Plan
import com.ianhuntisaak.defs.core.cost.Usage

/** Cards read from a model reply: the [result], and the [healUsage] of the repair call when one was made. */
class CardReply(val result: CardValidation, val healUsage: Usage?)

/**
 * Reads [raw], a model's card reply, as validated cards. A malformed reply costs one more call, the
 * repair, which carries [plan] when the job has one; a reply that is still malformed, or whose cards
 * are unusable, is [CardValidation.Rejected] with the reason. Matches
 * `_helpers.parse_cards_with_healing`, which raises where this returns [CardValidation.Rejected].
 *
 * A failed repair call throws like any call ([AiRequestException]); nothing here retries it.
 */
suspend fun Ai.cardsFromReply(raw: String, plan: Plan? = null): CardReply {
    val healed = parseModelJsonHealing(raw) { healJson(it, plan) }
    val result = when (val parsed = healed.parsed) {
        is ModelJson.Valid -> validateCardResponses(parsed.value)
        is ModelJson.Malformed -> CardValidation.Rejected(parsed.reason)
    }
    return CardReply(result, healed.healUsage)
}
