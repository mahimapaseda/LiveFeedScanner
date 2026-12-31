package com.mahimapaseda.livefeedscanner.match

import android.content.Context
import android.graphics.Bitmap
import com.google.mediapipe.framework.image.BitmapImageBuilder
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.imageembedder.ImageEmbedder
import com.mahimapaseda.livefeedscanner.camera.ImageOps

/** Swap this implementation to use a different model. Saved references must then be re-added. */
interface Embedder : AutoCloseable {
    fun embed(square: Bitmap): FloatArray
}

class MediaPipeEmbedder(context: Context) : Embedder {
    private val embedder = ImageEmbedder.createFromOptions(
        context,
        ImageEmbedder.ImageEmbedderOptions.builder()
            .setBaseOptions(BaseOptions.builder().setModelAssetPath("mobilenet_v3_large.tflite").build())
            .setRunningMode(RunningMode.IMAGE)
            .setL2Normalize(true)
            .build(),
    )

    @Synchronized
    override fun embed(square: Bitmap): FloatArray =
        embedder.embed(BitmapImageBuilder(square).build())
            .embeddingResult().embeddings().first().floatEmbedding()

    @Synchronized
    override fun close() = embedder.close()
}

/** The whole box plus overlapping parts, so an item that is small or off-centre is still found. */
fun Embedder.signaturesOf(box: Bitmap): Sequence<Signature> = ImageOps.boxParts(box).map(::signatureOf)

/** The only way signatures are made, so uploads and live frames are always comparable. */
fun Embedder.signatureOf(square: Bitmap): Signature {
    val input = ImageOps.toModelInput(square)
    val pixels = IntArray(input.width * input.height)
    input.getPixels(pixels, 0, input.width, 0, 0, input.width, input.height)
    return Signature(embed(input), ColorHistogram.of(pixels))
}
