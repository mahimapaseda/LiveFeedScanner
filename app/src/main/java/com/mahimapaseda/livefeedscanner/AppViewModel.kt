package com.mahimapaseda.livefeedscanner

import android.app.Application
import android.graphics.Bitmap
import android.net.Uri
import android.os.SystemClock
import android.util.Log
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.mahimapaseda.livefeedscanner.alert.Alerter
import com.mahimapaseda.livefeedscanner.camera.ImageOps
import com.mahimapaseda.livefeedscanner.data.Item
import com.mahimapaseda.livefeedscanner.data.Library
import com.mahimapaseda.livefeedscanner.data.ReferenceStore
import com.mahimapaseda.livefeedscanner.data.Settings
import com.mahimapaseda.livefeedscanner.match.AlertGate
import com.mahimapaseda.livefeedscanner.match.Embedder
import com.mahimapaseda.livefeedscanner.match.MatchResult
import com.mahimapaseda.livefeedscanner.match.Matcher
import com.mahimapaseda.livefeedscanner.match.MediaPipeEmbedder
import com.mahimapaseda.livefeedscanner.match.Verdict
import com.mahimapaseda.livefeedscanner.match.signatureOf
import com.mahimapaseda.livefeedscanner.match.signaturesOf
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.util.UUID

/** [state] is the steady state after debouncing; [result] is the latest single frame. */
data class ScanState(val running: Boolean = false, val state: Verdict? = null, val result: MatchResult? = null)

/** A photo waiting to be cropped. With [itemId] set it is added to that item. */
class PendingPhoto(val bitmap: Bitmap, val itemId: String?)

class AppViewModel(application: Application) : AndroidViewModel(application) {
    private val store = ReferenceStore(application)
    private val alerter = Alerter(application)
    private val gate = AlertGate()
    private val writeLock = Mutex()

    @Volatile private var embedder: Embedder? = null
    @Volatile private var latestBox: Bitmap? = null

    private val _library = MutableStateFlow(Library())
    val library = _library.asStateFlow()
    private val _settings = MutableStateFlow(store.loadSettings())
    val settings = _settings.asStateFlow()
    private val _scan = MutableStateFlow(ScanState())
    val scan = _scan.asStateFlow()
    private val _pending = MutableStateFlow<List<PendingPhoto>>(emptyList())
    val pending = _pending.asStateFlow()
    private val _message = MutableStateFlow<String?>(null)
    val message = _message.asStateFlow()
    private val _ready = MutableStateFlow(false)
    val ready = _ready.asStateFlow()

    init {
        background("Could not start the app") {
            _library.value = store.load()
            embedder = MediaPipeEmbedder(application)
            _ready.value = true
        }
    }

    /** Called on the camera thread for each scan-box image. */
    fun onBox(box: Bitmap) {
        latestBox = box
        val model = embedder ?: return
        val library = _library.value
        val empty = library.empty ?: return
        if (!_scan.value.running || library.references.isEmpty()) return
        try {
            val settings = _settings.value
            val result = Matcher.evaluate(model.signaturesOf(box), library.references, empty, settings.threshold)
            val output = synchronized(gate) {
                // Stop may have been pressed while this frame was being processed.
                if (!_scan.value.running) return
                gate.update(result.verdict, SystemClock.elapsedRealtime()).also { output ->
                    _scan.update { it.copy(state = output.state, result = result) }
                }
            }
            if (output.alert && !alerter.alert(settings.sound, settings.vibrate)) {
                _message.value = "The phone could not play the beep"
            }
        } catch (e: Exception) {
            Log.e(TAG, "Frame failed", e)
            stopScan()
            _message.value = "Scanning stopped: could not process the camera image"
        }
    }

    fun startScan() = synchronized(gate) {
        gate.reset()
        _scan.value = ScanState(running = true)
    }

    fun stopScan() = synchronized(gate) {
        gate.reset()
        _scan.value = ScanState()
    }

    fun cameraStopped() {
        stopScan()
        latestBox = null
    }

    fun setEmptyView() {
        val box = latestBox ?: return say("The camera is not ready yet")
        val model = embedder ?: return say("The app is still loading")
        background("Could not save the empty view") {
            val signature = model.signatureOf(box)
            change { it.copy(empty = signature) }
            say("Empty view saved")
        }
    }

    fun captureItem() {
        val box = latestBox ?: return say("The camera is not ready yet")
        stopScan()
        _pending.update { it + PendingPhoto(box, null) }
    }

    fun importPhotos(uris: List<Uri>, itemId: String?) = background("Could not open the images") {
        var failed = 0
        for (uri in uris) {
            try {
                val bitmap = ImageOps.load(getApplication<Application>().contentResolver, uri)
                _pending.update { it + PendingPhoto(bitmap, itemId) }
            } catch (e: Exception) {
                Log.w(TAG, "Import failed", e)
                failed++
            }
        }
        if (failed > 0) say("$failed image(s) could not be opened")
    }

    fun skipPending() = _pending.update { it.drop(1) }

    /** Saves the cropped photo, to an existing item when [itemId] is set, else to a new one called [name]. */
    fun addPhoto(square: Bitmap, itemId: String?, name: String) {
        val model = embedder ?: return say("The app is still loading")
        skipPending()
        background("Could not save the photo") {
            val photo = store.savePhoto(square, model.signatureOf(square))
            change { library ->
                if (library.items.any { it.id == itemId }) {
                    library.copy(items = library.items.map {
                        if (it.id == itemId) it.copy(photos = it.photos + photo) else it
                    })
                } else {
                    val title = name.trim().ifEmpty { "Item ${library.items.size + 1}" }
                    library.copy(items = library.items + Item(UUID.randomUUID().toString(), title, listOf(photo)))
                }
            }
        }
    }

    fun deleteItem(item: Item) = background("Could not delete the item") {
        change { library -> library.copy(items = library.items.filter { it.id != item.id }) }
        item.photos.forEach { it.file.delete() }
        if (_library.value.items.isEmpty()) stopScan()
    }

    fun changeSettings(settings: Settings) {
        _settings.value = settings
        store.saveSettings(settings)
    }

    fun testAlert() {
        val settings = _settings.value
        if (!alerter.alert(settings.sound, settings.vibrate)) say("The phone could not play the beep")
    }

    fun messageShown() { _message.value = null }

    private fun say(text: String) { _message.value = text }

    /** The change is shown only once it is safely on disk. */
    private suspend fun change(transform: (Library) -> Library) = writeLock.withLock {
        val next = transform(_library.value)
        store.save(next)
        _library.value = next
    }

    private fun background(failure: String, block: suspend () -> Unit) {
        viewModelScope.launch {
            try {
                withContext(Dispatchers.IO) { block() }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Log.e(TAG, failure, e)
                say(failure)
            }
        }
    }

    override fun onCleared() {
        stopScan()
        alerter.close()
        embedder?.close()
        embedder = null
    }

    private companion object { const val TAG = "LiveFeedScanner" }
}
