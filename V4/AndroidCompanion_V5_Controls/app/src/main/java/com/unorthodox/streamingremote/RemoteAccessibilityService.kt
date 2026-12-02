
package com.unorthodox.streamingremote

import android.accessibilityservice.AccessibilityService
import android.content.Intent
import android.net.Uri
import android.util.Log
import android.view.accessibility.AccessibilityEvent

class RemoteAccessibilityService : AccessibilityService() {

    companion object {
        private const val TAG = "RemoteAccessibility"

        @Volatile
        private var instance: RemoteAccessibilityService? = null

        private var lastChannelId: String? = null
        private var lastTuneTimeMs: Long = 0L
        private const val DUPLICATE_WINDOW_MS = 30_000L

        @Synchronized
        fun tuneChannel(channelId: String): Boolean {
            val now = android.os.SystemClock.elapsedRealtime()

            if (
                channelId == lastChannelId &&
                now - lastTuneTimeMs < DUPLICATE_WINDOW_MS
            ) {
                Log.i(TAG, "Duplicate tune suppressed: $channelId")
                return true
            }

            val service = instance ?: run {
                Log.w(TAG, "Accessibility service is not connected")
                return false
            }

            return try {
                val intent = Intent(
                    Intent.ACTION_VIEW,
                    Uri.parse("https://tv.youtube.com/watch/$channelId")
                ).apply {
                    setPackage("com.google.android.youtube.tvunplugged")
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }

                service.startActivity(intent)
                lastChannelId = channelId
                lastTuneTimeMs = android.os.SystemClock.elapsedRealtime()
                Log.i(TAG, "Accessibility tuning requested: $channelId")
                true

            } catch (e: Exception) {
                Log.e(TAG, "Accessibility tuning failed", e)
                false
            }
        }
    }

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
        Log.i(TAG, "Accessibility service connected")
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        // No screen inspection or automated gestures.
    }

    override fun onInterrupt() {
        Log.i(TAG, "Accessibility service interrupted")
    }

    override fun onDestroy() {
        instance = null
        Log.i(TAG, "Accessibility service destroyed")
        super.onDestroy()
    }
}
