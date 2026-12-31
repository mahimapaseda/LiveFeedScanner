package com.mahimapaseda.livefeedscanner.match

import com.mahimapaseda.livefeedscanner.match.Verdict.EMPTY
import com.mahimapaseda.livefeedscanner.match.Verdict.MATCH
import com.mahimapaseda.livefeedscanner.match.Verdict.MISMATCH
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class AlertGateTest {
    private val gate = AlertGate()
    private var now = 0L

    /** Feeds frames 200 ms apart and returns how many alerts they caused. */
    private fun feed(vararg verdicts: Verdict) =
        verdicts.count { now += 200; gate.update(it, now).alert }

    @Test fun `match and empty stay silent`() =
        assertEquals(0, feed(*Array(30) { MATCH }, *Array(30) { EMPTY }))

    @Test fun `mismatch alerts on the third frame`() {
        assertEquals(0, feed(MISMATCH, MISMATCH))
        assertEquals(1, feed(MISMATCH))
    }

    @Test fun `short flicker does not alert or change the state`() {
        feed(MATCH, MATCH, MATCH)
        assertEquals(0, feed(MISMATCH, MISMATCH, MATCH, MISMATCH, MISMATCH))
        assertEquals(MATCH, gate.update(EMPTY, now).state)
    }

    @Test fun `lasting mismatch repeats every three seconds`() {
        assertEquals(1, feed(*Array(17) { MISMATCH }))
        assertEquals(1, feed(MISMATCH))
    }

    @Test fun `no repeat while the current frame matches`() {
        feed(MISMATCH, MISMATCH, MISMATCH)
        assertFalse(gate.update(MATCH, now + 10_000).alert)
    }

    @Test fun `next wrong item alerts again at once`() {
        feed(MISMATCH, MISMATCH, MISMATCH, EMPTY, EMPTY, EMPTY)
        assertEquals(1, feed(MISMATCH, MISMATCH, MISMATCH))
    }

    @Test fun `reset starts over`() {
        feed(MISMATCH, MISMATCH, MISMATCH)
        gate.reset()
        assertNull(gate.update(MISMATCH, now).state)
        assertTrue(feed(MISMATCH, MISMATCH) == 1)
    }
}
