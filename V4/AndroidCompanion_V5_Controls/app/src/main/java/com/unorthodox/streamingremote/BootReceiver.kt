
package com.unorthodox.streamingremote

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import android.util.Log

class BootReceiver : BroadcastReceiver() {

    override fun onReceive(
        context: Context,
        intent: Intent
    ) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED) {
            Log.i("BootReceiver", "Google TV boot completed")

            val serviceIntent = Intent(
                context,
                RemoteService::class.java
            )

            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    context.startForegroundService(serviceIntent)
                } else {
                    context.startService(serviceIntent)
                }

                Log.i("BootReceiver", "Requested remote service startup")
            } catch (e: Exception) {
                Log.e(
                    "BootReceiver",
                    "Unable to start remote service",
                    e
                )
            }
        }
    }
}
