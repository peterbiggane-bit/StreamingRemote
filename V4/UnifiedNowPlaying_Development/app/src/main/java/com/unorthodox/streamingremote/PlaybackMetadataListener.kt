package com.unorthodox.streamingremote

import android.content.ComponentName
import android.media.MediaMetadata
import android.media.session.MediaController
import android.media.session.MediaSessionManager
import android.media.session.PlaybackState
import android.os.Handler
import android.os.Looper
import android.service.notification.NotificationListenerService
import android.util.Log

object PlaybackStatus {
    @Volatile var appPackage: String? = null
    @Volatile var channel: String? = null
    @Volatile var program: String? = null
    @Volatile var playbackState: Int? = null
    @Volatile var updatedAt: Long = 0L

    @Synchronized
    fun update(packageName: String, metadata: MediaMetadata?, state: PlaybackState?) {
        appPackage = packageName
        program = metadata?.getString(MediaMetadata.METADATA_KEY_TITLE)
        channel = metadata?.getString(MediaMetadata.METADATA_KEY_ARTIST)
        playbackState = state?.state
        updatedAt = System.currentTimeMillis()
    }

    @Synchronized
    fun clear() {
        appPackage = null
        channel = null
        program = null
        playbackState = null
        updatedAt = 0L
    }

    @Synchronized
    fun toJson(): String {
        val age = if (updatedAt == 0L) -1L
                  else System.currentTimeMillis() - updatedAt

        return org.json.JSONObject().apply {
            put("appPackage", appPackage ?: org.json.JSONObject.NULL)
            put("channel", channel ?: org.json.JSONObject.NULL)
            put("program", program ?: org.json.JSONObject.NULL)
            put("playbackState", playbackState ?: org.json.JSONObject.NULL)
            put("ageMs", age)
        }.toString()
    }
}

class PlaybackMetadataListener : NotificationListenerService() {

    companion object {
        private const val TAG = "PlaybackMetadata"
        private const val YOUTUBE_TV = "com.google.android.youtube.tvunplugged"
    }

    private val handler = Handler(Looper.getMainLooper())

    private var sessionManager: MediaSessionManager? = null
    private var controller: MediaController? = null

    private val refreshRunnable = object : Runnable {
        override fun run() {
            try {
                refreshSessions()
            } finally {
                handler.postDelayed(this, 5000L)
            }
        }
    }

    private val callback = object : MediaController.Callback() {

        override fun onMetadataChanged(metadata: MediaMetadata?) {
            updateStatus()
        }

        override fun onPlaybackStateChanged(state: PlaybackState?) {
            updateStatus()
        }

        override fun onSessionDestroyed() {
            Log.i(TAG, "MEDIA_SESSION_DESTROYED")
            detachController()
            PlaybackStatus.clear()
            refreshSessions()
        }
    }

    private val sessionsChanged =
        MediaSessionManager.OnActiveSessionsChangedListener {
            refreshSessions()
        }

    override fun onListenerConnected() {
        super.onListenerConnected()

        Log.i(TAG, "MEDIA_LISTENER_CONNECTED")

        sessionManager =
            getSystemService(MEDIA_SESSION_SERVICE) as MediaSessionManager

        try {
            sessionManager?.addOnActiveSessionsChangedListener(
                sessionsChanged,
                ComponentName(this, PlaybackMetadataListener::class.java),
                handler
            )
        } catch (e: Exception) {
            Log.e(TAG, "SESSION_LISTENER_ERROR", e)
        }

        refreshSessions()
        handler.removeCallbacks(refreshRunnable)
        handler.postDelayed(refreshRunnable, 5000L)
    }

    override fun onListenerDisconnected() {
        Log.i(TAG, "MEDIA_LISTENER_DISCONNECTED")

        sessionManager?.removeOnActiveSessionsChangedListener(sessionsChanged)
        handler.removeCallbacks(refreshRunnable)
        detachController()
        PlaybackStatus.clear()

        super.onListenerDisconnected()
    }

    private fun refreshSessions() {
        try {
            val component =
                ComponentName(this, PlaybackMetadataListener::class.java)

            val sessions = sessionManager?.getActiveSessions(component)
                ?: emptyList()

            val selected = sessions.firstOrNull {
                it.playbackState?.state == PlaybackState.STATE_PLAYING
            } ?: sessions.firstOrNull {
                it.playbackState?.state == PlaybackState.STATE_PAUSED
            }

            if (selected == null) {
                detachController()
                PlaybackStatus.clear()
                Log.i(TAG, "YOUTUBE_TV_SESSION_NOT_FOUND")
                return
            }

            if (controller?.sessionToken != selected.sessionToken) {
                detachController()
                controller = selected
                selected.registerCallback(callback, handler)
                Log.i(TAG, "MEDIA_CONTROLLER_ATTACHED")
            }

            updateStatus()

        } catch (e: Exception) {
            Log.e(TAG, "MEDIA_REFRESH_ERROR", e)
        }
    }

    private fun updateStatus() {
        val current = controller ?: return

        PlaybackStatus.update(
            current.packageName,
            current.metadata,
            current.playbackState
        )

        // Experimental diagnostic: inspect all published media metadata.
        current.metadata?.let { metadata ->
            for (key in metadata.keySet()) {
                val value = when {
                    key == MediaMetadata.METADATA_KEY_ART -> "[artwork omitted]"
                    key == MediaMetadata.METADATA_KEY_ALBUM_ART -> "[artwork omitted]"
                    key == MediaMetadata.METADATA_KEY_DISPLAY_ICON -> "[artwork omitted]"
                    else -> try {
                        metadata.getText(key)?.toString()
                    } catch (e: Exception) {
                        try {
                            metadata.getLong(key).toString()
                        } catch (ignored: Exception) {
                            "[non-text metadata]"
                        }
                    }
                }
                Log.i(TAG, "METADATA_FIELD key=$key value=$value")
            }
        }

        Log.i(
            TAG,
            "MEDIA_UPDATED channel=${PlaybackStatus.channel} " +
            "program=${PlaybackStatus.program} " +
            "state=${PlaybackStatus.playbackState}"
        )
    }

    private fun detachController() {
        controller?.unregisterCallback(callback)
        controller = null
    }
}
