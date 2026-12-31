package com.mahimapaseda.livefeedscanner.data

import android.content.Context
import android.graphics.Bitmap
import android.util.AtomicFile
import android.util.Base64
import com.mahimapaseda.livefeedscanner.match.Matcher
import com.mahimapaseda.livefeedscanner.match.Reference
import com.mahimapaseda.livefeedscanner.match.Signature
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.nio.ByteBuffer
import java.util.UUID
import androidx.core.content.edit

class Photo(val file: File, val signature: Signature)

data class Item(val id: String, val name: String, val photos: List<Photo>)

data class Library(val items: List<Item> = emptyList(), val empty: Signature? = null) {
    val references: List<Reference> = items.flatMap { item ->
        item.photos.map { Reference(item.id, item.name, it.signature) }
    }
}

data class Settings(
    val threshold: Float = Matcher.DEFAULT_THRESHOLD,
    val sound: Boolean = true,
    val vibrate: Boolean = true,
)

/** Everything is kept in app-private storage. Calls do file I/O, so keep them off the main thread. */
class ReferenceStore(context: Context, folder: String = "references") {
    private val dir = File(context.filesDir, folder).apply { mkdirs() }
    private val index = AtomicFile(File(dir, "index.json"))
    private val prefs = context.getSharedPreferences("settings", Context.MODE_PRIVATE)

    @Synchronized
    fun load(): Library {
        if (!index.baseFile.exists()) return Library()
        val root = JSONObject(index.readFully().decodeToString())
        val items = root.getJSONArray("items").objects().map { item ->
            Item(
                item.getString("id"),
                item.getString("name"),
                item.getJSONArray("photos").objects().map {
                    Photo(File(dir, it.getString("file")), it.getJSONObject("signature").toSignature())
                },
            )
        }
        return Library(items, root.optJSONObject("empty")?.toSignature())
    }

    @Synchronized
    fun save(library: Library) {
        val root = JSONObject().put("items", JSONArray(library.items.map { item ->
            JSONObject().put("id", item.id).put("name", item.name)
                .put("photos", JSONArray(item.photos.map {
                    JSONObject().put("file", it.file.name).put("signature", it.signature.toJson())
                }))
        }))
        library.empty?.let { root.put("empty", it.toJson()) }
        val stream = index.startWrite()
        try {
            stream.write(root.toString().encodeToByteArray())
            index.finishWrite(stream)
        } catch (e: Exception) {
            index.failWrite(stream)
            throw e
        }
    }

    fun savePhoto(bitmap: Bitmap, signature: Signature): Photo {
        val file = File(dir, "${UUID.randomUUID()}.jpg")
        file.outputStream().use { bitmap.compress(Bitmap.CompressFormat.JPEG, 90, it) }
        return Photo(file, signature)
    }

    fun loadSettings() = Settings(
        prefs.getFloat("threshold", Matcher.DEFAULT_THRESHOLD),
        prefs.getBoolean("sound", true),
        prefs.getBoolean("vibrate", true),
    )

    fun saveSettings(settings: Settings) = prefs.edit {
        putFloat("threshold", settings.threshold)
        putBoolean("sound", settings.sound)
        putBoolean("vibrate", settings.vibrate)
    }

    private fun JSONArray.objects() = (0 until length()).map(::getJSONObject)

    private fun Signature.toJson() =
        JSONObject().put("embedding", embedding.encode()).put("colors", colors.encode())

    private fun JSONObject.toSignature() =
        Signature(getString("embedding").decodeFloats(), getString("colors").decodeFloats())

    private fun FloatArray.encode(): String {
        val buffer = ByteBuffer.allocate(size * 4)
        buffer.asFloatBuffer().put(this)
        return Base64.encodeToString(buffer.array(), Base64.NO_WRAP)
    }

    private fun String.decodeFloats(): FloatArray {
        val floats = ByteBuffer.wrap(Base64.decode(this, Base64.NO_WRAP)).asFloatBuffer()
        return FloatArray(floats.remaining()).also { floats.get(it) }
    }
}
