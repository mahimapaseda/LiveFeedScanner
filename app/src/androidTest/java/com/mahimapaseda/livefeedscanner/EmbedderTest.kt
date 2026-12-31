package com.mahimapaseda.livefeedscanner

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.os.SystemClock
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.mahimapaseda.livefeedscanner.camera.ImageOps
import com.mahimapaseda.livefeedscanner.data.Item
import com.mahimapaseda.livefeedscanner.data.Library
import com.mahimapaseda.livefeedscanner.data.ReferenceStore
import com.mahimapaseda.livefeedscanner.match.Matcher
import com.mahimapaseda.livefeedscanner.match.MediaPipeEmbedder
import com.mahimapaseda.livefeedscanner.match.Reference
import com.mahimapaseda.livefeedscanner.match.Verdict
import com.mahimapaseda.livefeedscanner.match.signatureOf
import com.mahimapaseda.livefeedscanner.match.signaturesOf
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith

/** Runs the bundled model on drawn packets. Uses its own folder, so saved items are untouched. */
@RunWith(AndroidJUnit4::class)
class EmbedderTest {
    private val context = InstrumentationRegistry.getInstrumentation().targetContext
    private val table = Color.rgb(196, 180, 150)

    private fun scene(draw: Canvas.(Paint) -> Unit): Bitmap =
        Bitmap.createBitmap(480, 480, Bitmap.Config.ARGB_8888).also {
            Canvas(it).apply { drawColor(table); draw(Paint(Paint.ANTI_ALIAS_FLAG)) }
        }

    private fun packet(size: Float, x: Float, y: Float) = scene { paint ->
        paint.color = Color.rgb(200, 20, 30)
        drawRect(x, y, x + size, y + size, paint)
        paint.color = Color.WHITE
        drawCircle(x + size / 2, y + size / 2, size * 0.3f, paint)
        paint.color = Color.BLACK
        paint.textSize = size * 0.2f
        drawText("TEA", x + size * 0.3f, y + size * 0.57f, paint)
    }

    private fun bottle() = scene { paint ->
        paint.color = Color.rgb(20, 90, 200)
        drawRoundRect(170f, 120f, 310f, 460f, 40f, 40f, paint)
        paint.color = Color.rgb(20, 160, 80)
        drawRect(205f, 40f, 275f, 120f, paint)
    }

    @Test
    fun separatesItemsAndEmptyPlace() = MediaPipeEmbedder(context).use { model ->
        val references = listOf(Reference("1", "Tea", model.signatureOf(packet(440f, 20f, 20f))))
        val empty = model.signatureOf(scene { })
        fun verdict(box: Bitmap): Verdict {
            val start = SystemClock.elapsedRealtime()
            val result = Matcher.evaluate(model.signaturesOf(box), references, empty, Matcher.DEFAULT_THRESHOLD)
            Log.i("EmbedderTest", "$result in ${SystemClock.elapsedRealtime() - start} ms")
            return result.verdict
        }
        assertEquals(Verdict.MATCH, verdict(packet(420f, 40f, 30f)))
        assertEquals("small, in a corner", Verdict.MATCH, verdict(packet(290f, 15f, 15f)))
        assertEquals(Verdict.MISMATCH, verdict(bottle()))
        assertEquals(Verdict.EMPTY, verdict(scene { }))
    }

    @Test
    fun libraryIsRestoredFromDisk() = MediaPipeEmbedder(context).use { model ->
        val folder = "reference-test"
        try {
            val store = ReferenceStore(context, folder)
            val signature = model.signatureOf(bottle())
            store.save(Library(listOf(Item("a", "Bottle", listOf(store.savePhoto(bottle(), signature)))), signature))
            val loaded = ReferenceStore(context, folder).load()
            val photo = loaded.items.single().photos.single()
            assertEquals("Bottle", loaded.items.single().name)
            assertArrayEquals(signature.embedding, photo.signature.embedding, 0f)
            assertArrayEquals(signature.colors, loaded.empty!!.colors, 0f)
            assertEquals(480, android.graphics.BitmapFactory.decodeFile(photo.file.path).width)
        } finally {
            context.filesDir.resolve(folder).deleteRecursively()
        }
    }

    @Test
    fun scanBoxIsCentredAndUpright() {
        val frame = Bitmap.createBitmap(640, 480, Bitmap.Config.ARGB_8888)
        // Left edge of the sensor image becomes the top once rotated by 90 degrees.
        Canvas(frame).drawRect(0f, 0f, 200f, 480f, Paint().apply { color = Color.RED })
        val box = ImageOps.cropScanBox(frame, 90)
        assertEquals(384, box.width)
        assertEquals(Color.RED, box.getPixel(192, 5))
        assertEquals(0, box.getPixel(192, 378))
    }
}
