package com.mahimapaseda.livefeedscanner.match

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class MatcherTest {
    private fun signature(axis: Int, color: Int = axis) =
        Signature(FloatArray(8).also { it[axis] = 1f }, FloatArray(8).also { it[color] = 1f })

    private val empty = signature(7)
    private val soap = Reference("1", "Soap", signature(0))
    private val tea = Reference("2", "Tea", signature(1))

    private fun check(live: Signature, vararg refs: Reference) = Matcher.evaluate(sequenceOf(live), refs.toList(), empty, 0.62f)

    @Test fun `known item matches`() {
        val result = check(signature(1), soap, tea)
        assertEquals(Verdict.MATCH, result.verdict)
        assertEquals("Tea", result.itemName)
        assertEquals(1f, result.score, 1e-6f)
    }

    @Test fun `unknown item mismatches`() = assertEquals(Verdict.MISMATCH, check(signature(3), soap, tea).verdict)

    @Test fun `empty place is not a mismatch`() = assertEquals(Verdict.EMPTY, check(empty, soap, tea).verdict)

    @Test fun `any photo of an item is enough`() =
        assertEquals(Verdict.MATCH, check(signature(2), soap, Reference("1", "Soap", signature(2))).verdict)

    @Test fun `item found in one part of the box matches`() {
        val result = Matcher.evaluate(sequenceOf(signature(3), signature(4), signature(0)), listOf(soap), empty, 0.62f)
        assertEquals(Verdict.MATCH, result.verdict)
    }

    @Test fun `only the whole box can count as empty`() {
        val result = Matcher.evaluate(sequenceOf(signature(3), empty), listOf(soap), empty, 0.62f)
        assertEquals(Verdict.MISMATCH, result.verdict)
    }

    @Test fun `different colour lowers the score`() =
        assertEquals(0.7f, Matcher.similarity(signature(0, 0), signature(0, 1)), 1e-6f)

    @Test fun `histogram separates colours and sums to one`() {
        val red = ColorHistogram.of(IntArray(100) { 0xFFFF0000.toInt() })
        val blue = ColorHistogram.of(IntArray(100) { 0xFF0000FF.toInt() })
        val white = ColorHistogram.of(IntArray(100) { -1 })
        assertEquals(1f, red.sum(), 1e-6f)
        assertEquals(1f, red[1], 1e-6f)
        assertEquals(1f, blue[17], 1e-6f)
        assertEquals(1f, white[27], 1e-6f)
        assertTrue(red.indices.none { red[it] > 0 && blue[it] > 0 })
    }
}
