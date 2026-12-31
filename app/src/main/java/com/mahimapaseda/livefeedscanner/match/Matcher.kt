package com.mahimapaseda.livefeedscanner.match

import kotlin.math.min

/** What a picture looks like: an L2-normalised embedding plus a colour histogram that sums to 1. */
class Signature(val embedding: FloatArray, val colors: FloatArray)

class Reference(val itemId: String, val name: String, val signature: Signature)

enum class Verdict { EMPTY, MATCH, MISMATCH }

data class MatchResult(val verdict: Verdict, val itemName: String?, val score: Float)

object Matcher {
    // Tuned on 50 COIL-100 products pasted onto varied backgrounds, seen from new angles, with
    // 4 photos per item: 1-4% of frames with a correct item rejected, 1.6% of wrong pairs accepted.
    const val DEFAULT_THRESHOLD = 0.55f
    private const val COLOR_WEIGHT = 0.3f
    private const val EMPTY_THRESHOLD = 0.75f

    fun similarity(a: Signature, b: Signature): Float {
        var dot = 0f
        for (i in a.embedding.indices) dot += a.embedding[i] * b.embedding[i]
        var overlap = 0f
        for (i in a.colors.indices) overlap += min(a.colors[i], b.colors[i])
        return (1 - COLOR_WEIGHT) * dot.coerceIn(0f, 1f) + COLOR_WEIGHT * overlap.coerceIn(0f, 1f)
    }

    /**
     * [live] gives the whole scan box first, then parts of it. Parts are only computed while
     * nothing has matched, because each one costs a model run.
     */
    fun evaluate(live: Sequence<Signature>, references: List<Reference>, empty: Signature, threshold: Float): MatchResult {
        var name: String? = null
        var best = 0f
        live.forEachIndexed { index, part ->
            for (reference in references) {
                val score = similarity(part, reference.signature)
                if (name == null || score > best) {
                    name = reference.name
                    best = score
                }
            }
            if (index == 0) {
                val emptyScore = similarity(part, empty)
                if (emptyScore >= EMPTY_THRESHOLD && emptyScore >= best) return MatchResult(Verdict.EMPTY, null, best)
            }
            if (name != null && best >= threshold) return MatchResult(Verdict.MATCH, name, best)
        }
        return MatchResult(Verdict.MISMATCH, name, best)
    }
}
