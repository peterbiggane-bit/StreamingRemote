
package com.unorthodox.streamingremote

import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import android.view.Gravity
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity

class MainActivity : FragmentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        // Start the independent Wi-Fi receiver service.
        val serviceIntent = Intent(this, RemoteService::class.java)
        ContextCompat.startForegroundService(this, serviceIntent)

        val layout = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(60, 40, 60, 40)
            setBackgroundColor(0xFF101827.toInt())
        }

        val title = TextView(this).apply {
            text = "STREAMING REMOTE COMPANION"
            textSize = 26f
            setTextColor(0xFFFFFFFF.toInt())
            gravity = Gravity.CENTER
        }

        layout.addView(title)

        fun addChannelButton(name: String, channelId: String) {
            val button = Button(this).apply {
                text = "Watch $name"
                textSize = 22f
                isFocusable = true

                setOnClickListener {
                    tuneChannel(channelId)
                }
            }

            val params = LinearLayout.LayoutParams(
                420,
                110
            ).apply {
                topMargin = 25
            }

            layout.addView(button, params)
        }

        addChannelButton("FOX", "eBE0vqliUpo")
        addChannelButton("PBS", "eLKVQ9QfHYo")

        setContentView(layout)
    }

    private fun tuneChannel(channelId: String) {
        val url = "https://tv.youtube.com/watch/$channelId"

        val intent = Intent(
            Intent.ACTION_VIEW,
            Uri.parse(url)
        ).apply {
            setPackage("com.google.android.youtube.tvunplugged")
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }

        try {
            startActivity(intent)
        } catch (e: ActivityNotFoundException) {
            android.widget.Toast.makeText(
                this,
                "YouTube TV could not be opened",
                android.widget.Toast.LENGTH_LONG
            ).show()
        }
    }
}
