package com.mahimapaseda.livefeedscanner.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.mahimapaseda.livefeedscanner.AppViewModel
import com.mahimapaseda.livefeedscanner.PendingPhoto
import com.mahimapaseda.livefeedscanner.camera.ImageOps
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

@Composable
fun CropScreen(viewModel: AppViewModel, photo: PendingPhoto, remaining: Int) {
    val library by viewModel.library.collectAsStateWithLifecycle()
    val bitmap = photo.bitmap
    val image = remember(photo) { bitmap.asImageBitmap() }
    val longSide = max(bitmap.width, bitmap.height).toFloat()
    val shortSide = min(bitmap.width, bitmap.height).toFloat()

    // The crop square, in photo pixels. It can grow to the long side so tall items fit whole.
    var side by remember(photo) { mutableFloatStateOf(shortSide) }
    var center by remember(photo) { mutableStateOf(Offset(bitmap.width / 2f, bitmap.height / 2f)) }
    var itemId by remember(photo) { mutableStateOf(photo.itemId) }
    var name by remember(photo) { mutableStateOf("") }

    BackHandler { viewModel.skipPending() }
    Column(
        Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(16.dp),
        Arrangement.spacedBy(12.dp),
    ) {
        Text("Fit the item in the square", style = MaterialTheme.typography.titleLarge)
        Text(
            "Pinch to zoom and drag to move. Leave as little background as you can." +
                if (remaining > 1) " $remaining photos left." else "",
            style = MaterialTheme.typography.bodyMedium,
        )
        Canvas(
            Modifier.fillMaxWidth().aspectRatio(1f).clipToBounds()
                .semantics { contentDescription = "Photo to crop" }
                .pointerInput(photo) {
                    detectTransformGestures { _, pan, zoom, _ ->
                        side = (side / zoom).coerceIn(shortSide * 0.15f, longSide)
                        val moved = center - pan * (side / size.width)
                        center = Offset(
                            clampCenter(moved.x, side, bitmap.width.toFloat()),
                            clampCenter(moved.y, side, bitmap.height.toFloat()),
                        )
                    }
                },
        ) {
            val scale = size.width / side
            drawRect(Color.Gray)
            drawImage(
                image,
                dstOffset = IntOffset(
                    ((side / 2 - center.x) * scale).roundToInt(), ((side / 2 - center.y) * scale).roundToInt(),
                ),
                dstSize = IntSize((bitmap.width * scale).roundToInt(), (bitmap.height * scale).roundToInt()),
            )
        }
        if (library.items.isNotEmpty()) {
            Text("Save as", style = MaterialTheme.typography.titleSmall)
            Row(
                Modifier.horizontalScroll(rememberScrollState()),
                Arrangement.spacedBy(8.dp),
            ) {
                FilterChip(itemId == null, { itemId = null }, { Text("New item") })
                library.items.forEach { item ->
                    FilterChip(itemId == item.id, { itemId = item.id }, { Text(item.name) })
                }
            }
        }
        if (itemId == null) {
            OutlinedTextField(
                name, { name = it.take(60) }, Modifier.fillMaxWidth(),
                label = { Text("Item name") }, singleLine = true,
            )
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton({ viewModel.skipPending() }, Modifier.weight(1f)) { Text("Discard") }
            Button({
                val square = ImageOps.cropSquare(bitmap, center.x - side / 2, center.y - side / 2, side)
                viewModel.addPhoto(square, itemId, name)
            }, Modifier.weight(1f)) { Text("Save") }
        }
    }
}

/** Keeps the square inside the photo, or centred when it is larger than the photo. */
private fun clampCenter(value: Float, side: Float, length: Float) =
    if (side >= length) length / 2 else value.coerceIn(side / 2, length - side / 2)
