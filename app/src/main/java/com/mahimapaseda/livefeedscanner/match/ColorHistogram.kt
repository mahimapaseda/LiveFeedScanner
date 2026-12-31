package com.mahimapaseda.livefeedscanner.match

/** 12 hues x 2 saturation levels, plus 4 brightness levels for pixels with no real colour. */
object ColorHistogram {
    const val SIZE = 28

    fun of(argb: IntArray): FloatArray {
        val bins = FloatArray(SIZE)
        for (pixel in argb) bins[binOf(pixel)] += 1f
        if (argb.isNotEmpty()) for (i in bins.indices) bins[i] /= argb.size
        return bins
    }

    private fun binOf(pixel: Int): Int {
        val r = (pixel shr 16 and 0xFF) / 255f
        val g = (pixel shr 8 and 0xFF) / 255f
        val b = (pixel and 0xFF) / 255f
        val max = maxOf(r, g, b)
        val delta = max - minOf(r, g, b)
        val saturation = if (max == 0f) 0f else delta / max
        if (saturation < 0.2f || max < 0.15f) return 24 + (max * 4).toInt().coerceAtMost(3)
        val sector = when (max) {
            r -> ((g - b) / delta + 6f) % 6f
            g -> (b - r) / delta + 2f
            else -> (r - g) / delta + 4f
        }
        val hue = (sector * 2).toInt().coerceIn(0, 11)
        return hue * 2 + if (saturation > 0.6f) 1 else 0
    }
}
