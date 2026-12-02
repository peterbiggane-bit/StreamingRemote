
package com.unorthodox.streamingremote

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.util.Log
import android.graphics.PixelFormat
import android.provider.Settings
import android.view.Gravity
import android.view.View
import android.view.WindowManager

class RemoteService : Service() {

    companion object {
        private const val TAG = "RemoteService"
        private const val CHANNEL_ID = "remote_receiver"
        private const val NOTIFICATION_ID = 1001
    }

    private lateinit var remoteServer: RemoteServer
    private var overlayView: View? = null
    private var overlayManager: WindowManager? = null

    private fun createDiagnosticOverlay() {
        if (!Settings.canDrawOverlays(this)) {
            Log.w(TAG, "Overlay permission unavailable")
            return
        }

        if (overlayView != null) return

        try {
            val manager = getSystemService(WINDOW_SERVICE) as WindowManager
            val view = View(this).apply {
                setBackgroundColor(android.graphics.Color.argb(64, 0, 160, 255))
            }

            val params = WindowManager.LayoutParams(
                4,
                4,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                    WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
                    WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT
            ).apply {
                gravity = Gravity.TOP or Gravity.START
            }

            manager.addView(view, params)
            overlayManager = manager
            overlayView = view

            Log.i(TAG, "Diagnostic overlay created")
        } catch (e: Exception) {
            Log.e(TAG, "Diagnostic overlay failed", e)
        }
    }

    private fun removeDiagnosticOverlay() {
        val view = overlayView ?: return
        try {
            overlayManager?.removeView(view)
        } catch (e: Exception) {
            Log.e(TAG, "Overlay removal failed", e)
        }
        overlayView = null
        overlayManager = null
    }

    override fun onCreate() {
        super.onCreate()

        createNotificationChannel()
        remoteServer = RemoteServer(applicationContext)

        Log.i(TAG, "Remote service created")
    }

    override fun onStartCommand(
        intent: Intent?,
        flags: Int,
        startId: Int
    ): Int {
        Log.i(TAG, "Remote service starting")

        val notification = Notification.Builder(this, CHANNEL_ID)
            .setContentTitle("Streaming Remote")
            .setContentText("Wi-Fi remote receiver is running")
            .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
            .setOngoing(true)
            .build()

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(
                NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE
            )
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }

        // Experimental overlay for Android background-launch testing
        createDiagnosticOverlay()
        remoteServer.start()

        Log.i(TAG, "Foreground service and Wi-Fi receiver started")

        return START_STICKY
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                "Streaming Remote Receiver",
                NotificationManager.IMPORTANCE_LOW
            )

            val manager = getSystemService(
                NotificationManager::class.java
            )

            manager.createNotificationChannel(channel)
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        removeDiagnosticOverlay()
        if (::remoteServer.isInitialized) {
            remoteServer.stop()
        }

        Log.i(TAG, "Remote service destroyed")
        super.onDestroy()
    }
}


