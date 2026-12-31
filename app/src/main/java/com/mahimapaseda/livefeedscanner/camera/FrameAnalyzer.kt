package com.mahimapaseda.livefeedscanner.camera

import android.graphics.Bitmap
import android.os.SystemClock
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy

/** Hands over the upright scan-box image, at most once every [intervalMs]. */
class FrameAnalyzer(
    private val intervalMs: Long = 200,
    private val onBox: (Bitmap) -> Unit,
) : ImageAnalysis.Analyzer {
    private var lastFrameAt = 0L

    override fun analyze(image: ImageProxy) {
        image.use {
            val now = SystemClock.elapsedRealtime()
            if (now - lastFrameAt < intervalMs) return
            lastFrameAt = now
            onBox(ImageOps.cropScanBox(it.toBitmap(), it.imageInfo.rotationDegrees))
        }
    }
}
