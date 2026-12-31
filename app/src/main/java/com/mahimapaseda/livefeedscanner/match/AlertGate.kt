package com.mahimapaseda.livefeedscanner.match

/**
 * Turns noisy per-frame verdicts into a steady state. The state changes only after
 * [framesNeeded] identical verdicts in a row, and a lasting mismatch repeats the alert
 * every [repeatMs].
 */
class AlertGate(private val framesNeeded: Int = 3, private val repeatMs: Long = 3_000) {
    data class Output(val state: Verdict?, val alert: Boolean)

    private var state: Verdict? = null
    private var candidate: Verdict? = null
    private var count = 0
    private var lastAlertAt = 0L

    fun update(verdict: Verdict, nowMs: Long): Output {
        if (verdict == candidate) count++ else { candidate = verdict; count = 1 }
        val entered = count >= framesNeeded && state != verdict
        if (entered) state = verdict
        // A repeat needs the current frame to be a mismatch too, not just the held state.
        val alert = state == Verdict.MISMATCH && verdict == Verdict.MISMATCH &&
            (entered || nowMs - lastAlertAt >= repeatMs)
        if (alert) lastAlertAt = nowMs
        return Output(state, alert)
    }

    fun reset() {
        state = null
        candidate = null
        count = 0
    }
}
