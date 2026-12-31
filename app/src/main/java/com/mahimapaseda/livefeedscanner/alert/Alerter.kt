package com.mahimapaseda.livefeedscanner.alert

import android.content.Context
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.util.Log

/** Uses the alarm volume, so the beep is still heard when the phone is on silent. */
class Alerter(context: Context) : AutoCloseable {
    private val vibrator: Vibrator = if (Build.VERSION.SDK_INT >= 31) {
        context.getSystemService(VibratorManager::class.java).defaultVibrator
    } else {
        @Suppress("DEPRECATION")
        context.getSystemService(Vibrator::class.java)
    }
    private var tone: ToneGenerator? = null

    /** Returns false if sound was wanted but the phone could not play it. */
    @Synchronized
    fun alert(sound: Boolean, vibrate: Boolean): Boolean {
        if (vibrate) vibrator.vibrate(VibrationEffect.createOneShot(400, VibrationEffect.DEFAULT_AMPLITUDE))
        if (!sound) return true
        return try {
            val generator = tone ?: ToneGenerator(AudioManager.STREAM_ALARM, ToneGenerator.MAX_VOLUME).also { tone = it }
            generator.startTone(ToneGenerator.TONE_PROP_BEEP2, 500)
        } catch (e: RuntimeException) {
            Log.e("Alerter", "Cannot play the beep", e)
            false
        }
    }

    @Synchronized
    override fun close() {
        tone?.release()
        tone = null
    }
}
