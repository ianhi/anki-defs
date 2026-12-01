package com.ianhuntisaak.defs.core.ai

import com.ianhuntisaak.defs.core.cards.JSON_HEAL_INSTRUCTION
import com.ianhuntisaak.defs.core.cost.Completion
import com.ianhuntisaak.defs.core.cost.Plan

/**
 * The one repair call for a reply whose JSON is malformed: [malformed] goes back to the model
 * with [JSON_HEAL_INSTRUCTION]. It goes through the gateway like any call (so the breaker meters
 * it and its usage is recorded) and uses the configured model, not a per-request override. The
 * caller makes it at most once, from `parseModelJsonHealing`. Matches the retry of
 * `_utils.parse_json_with_healing`.
 */
suspend fun Ai.healJson(malformed: String, plan: Plan? = null): Completion =
    jsonCompletion(JSON_HEAL_INSTRUCTION, malformed, plan = plan)
