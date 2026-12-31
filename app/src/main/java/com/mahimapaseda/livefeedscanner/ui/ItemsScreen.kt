package com.mahimapaseda.livefeedscanner.ui

import android.graphics.BitmapFactory
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia.ImageOnly
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.mahimapaseda.livefeedscanner.AppViewModel
import com.mahimapaseda.livefeedscanner.data.Item
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File

@Composable
fun ItemsScreen(viewModel: AppViewModel) {
    val library by viewModel.library.collectAsStateWithLifecycle()
    var target by rememberSaveable { mutableStateOf<String?>(null) }
    var deleting by remember { mutableStateOf<Item?>(null) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(10)) {
        if (it.isNotEmpty()) viewModel.importPhotos(it, target)
    }
    fun pick(itemId: String?) {
        target = itemId
        picker.launch(PickVisualMediaRequest(ImageOnly))
    }

    Column(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        Text("Allowed items", Modifier.padding(top = 16.dp), style = MaterialTheme.typography.headlineSmall)
        Text(
            "The app beeps for anything that is not in this list. Add 3 or 4 photos of each item from different sides.",
            Modifier.padding(vertical = 8.dp), style = MaterialTheme.typography.bodyMedium,
        )
        Button({ pick(null) }, Modifier.fillMaxWidth()) { Text("Upload images") }
        LazyColumn(
            Modifier.weight(1f).padding(top = 12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            items(library.items, key = { it.id }) { item ->
                Card {
                    Column(Modifier.fillMaxWidth().padding(12.dp), Arrangement.spacedBy(8.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(item.name, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
                            TextButton({ pick(item.id) }) { Text("Add photos") }
                            IconButton({ deleting = item }) {
                                Icon(Icons.Default.Delete, contentDescription = "Delete ${item.name}")
                            }
                        }
                        LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            items(item.photos, key = { it.file.name }) { Thumbnail(it.file) }
                        }
                    }
                }
            }
        }
    }

    deleting?.let { item ->
        AlertDialog(
            onDismissRequest = { deleting = null },
            title = { Text("Delete ${item.name}?") },
            text = { Text("Its photos are removed, and the app will beep for this item.") },
            confirmButton = {
                TextButton({ viewModel.deleteItem(item); deleting = null }) { Text("Delete") }
            },
            dismissButton = { TextButton({ deleting = null }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun Thumbnail(file: File) {
    val image by produceState<ImageBitmap?>(null, file) {
        value = withContext(Dispatchers.IO) {
            BitmapFactory.decodeFile(file.path, BitmapFactory.Options().apply { inSampleSize = 2 })?.asImageBitmap()
        }
    }
    Box(Modifier.size(80.dp).clip(RoundedCornerShape(8.dp)).background(MaterialTheme.colorScheme.surfaceVariant)) {
        image?.let { Image(it, contentDescription = null, Modifier.fillMaxSize()) }
    }
}
