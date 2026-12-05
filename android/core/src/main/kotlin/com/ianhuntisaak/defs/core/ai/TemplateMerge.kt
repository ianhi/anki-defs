package com.ianhuntisaak.defs.core.ai

import com.ianhuntisaak.defs.core.prompts.PromptPair
import com.ianhuntisaak.defs.core.text.trimSpace

private const val FENCE = "```"
private const val HTML_FENCE_TAG = "html\n"

/**
 * One paid call merging a customized card template with the latest official one, with [prompt].
 * The reply is unwrapped by [stripCodeFence]. Never retried. Matches `ai.merge_templates`.
 */
suspend fun Ai.mergeTemplates(prompt: PromptPair): String = stripCodeFence(textCompletion(prompt.system, prompt.user).text)

/**
 * [text] trimmed, without one markdown code fence wrapped around all of it (with or without an
 * `html` tag on the opening line). Matches `ai.strip_code_fence`.
 */
internal fun stripCodeFence(text: String): String {
    val trimmed = text.trimSpace()
    if (!trimmed.startsWith(FENCE) || !trimmed.endsWith(FENCE)) return trimmed
    return trimmed.drop(FENCE.length).removePrefix(HTML_FENCE_TAG).dropLast(FENCE.length).trimSpace()
}
