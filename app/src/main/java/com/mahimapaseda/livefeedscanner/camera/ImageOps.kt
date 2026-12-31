package com.mahimapaseda.livefeedscanner.camera

import android.content.ContentResolver
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.RectF
import android.net.Uri
import androidx.exifinterface.media.ExifInterface
import java.io.IOException
import kotlin.math.min
import kotlin.math.roundToInt

object ImageOps {
    const val MODEL_SIZE = 224
    /** Side of the scan box as a fraction of the frame's shorter side. */
    const val BOX_FRACTION = 0.8f
    private const val PART_FRACTION = 0.7f
    private const val MAX_DECODE_SIDE = 1600

    /** Cuts the centred scan box out of a camera frame and turns it upright. */
    fun cropScanBox(frame: Bitmap, rotationDegrees: Int): Bitmap {
        val side = (min(frame.width, frame.height) * BOX_FRACTION).roundToInt()
        val matrix = Matrix().apply { postRotate(rotationDegrees.toFloat()) }
        return Bitmap.createBitmap(
            frame, (frame.width - side) / 2, (frame.height - side) / 2, side, side, matrix, true,
        )
    }

    /** The whole image first, then its centre and four corners at 70% size. */
    fun boxParts(box: Bitmap): Sequence<Bitmap> {
        val side = (box.width * PART_FRACTION).roundToInt()
        val end = box.width - side
        val corners = sequenceOf(end / 2 to end / 2, 0 to 0, end to 0, 0 to end, end to end)
        return sequenceOf(box) + corners.map { (x, y) -> Bitmap.createBitmap(box, x, y, side, side) }
    }

    /** Halves step by step before the final resize, which avoids aliasing on large photos. */
    fun toModelInput(square: Bitmap): Bitmap {
        var current = square
        while (current.width >= MODEL_SIZE * 2 && current.height >= MODEL_SIZE * 2) {
            current = Bitmap.createScaledBitmap(current, current.width / 2, current.height / 2, true)
        }
        val scaled = Bitmap.createScaledBitmap(current, MODEL_SIZE, MODEL_SIZE, true)
        return if (scaled.config == Bitmap.Config.ARGB_8888) scaled else scaled.copy(Bitmap.Config.ARGB_8888, false)
    }

    /** [left], [top] and [side] are in source pixels. Areas outside the photo become grey. */
    fun cropSquare(source: Bitmap, left: Float, top: Float, side: Float, outputSide: Int = 640): Bitmap {
        val output = Bitmap.createBitmap(outputSide, outputSide, Bitmap.Config.ARGB_8888)
        val scale = outputSide / side
        Canvas(output).apply {
            drawColor(Color.GRAY)
            drawBitmap(
                source, null,
                RectF(-left * scale, -top * scale, (source.width - left) * scale, (source.height - top) * scale),
                Paint(Paint.FILTER_BITMAP_FLAG),
            )
        }
        return output
    }

    /** Decodes a picked photo upright and small enough to work with. */
    @Throws(IOException::class)
    fun load(resolver: ContentResolver, uri: Uri): Bitmap {
        fun open() = resolver.openInputStream(uri) ?: throw IOException("Cannot open image")
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        open().use { BitmapFactory.decodeStream(it, null, bounds) }
        if (bounds.outWidth <= 0) throw IOException("Not a supported image")
        var sample = 1
        while (maxOf(bounds.outWidth, bounds.outHeight) / sample > MAX_DECODE_SIDE) sample *= 2
        val bitmap = open().use {
            BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = sample })
        } ?: throw IOException("Not a supported image")
        val exif = open().use { ExifInterface(it) }
        if (exif.rotationDegrees == 0 && !exif.isFlipped) return bitmap
        val matrix = Matrix().apply {
            if (exif.isFlipped) postScale(-1f, 1f)
            postRotate(exif.rotationDegrees.toFloat())
        }
        return Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, matrix, true)
    }
}
