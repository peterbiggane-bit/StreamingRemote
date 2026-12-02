
package com.unorthodox.streamingremote

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.util.Log
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketException
import java.net.SocketTimeoutException
import java.util.concurrent.Executors

class RemoteServer(private val context: Context) {

    companion object {
        private const val TAG = "RemoteServer"
        private const val PORT = 8769

        private val CHANNEL_ID_PATTERN = Regex("^[A-Za-z0-9_-]{11}$")
    }

    private val mainHandler = Handler(Looper.getMainLooper())
    private val workers = Executors.newFixedThreadPool(4)

    @Volatile
    private var running = false

    @Volatile
    private var serverSocket: ServerSocket? = null

    @Synchronized
    fun start() {
        if (running) return

        running = true

        Thread({
            try {
                ServerSocket(PORT).use { server ->
                    serverSocket = server
                    server.soTimeout = 1000

                    Log.i(TAG, "Listening on port $PORT")

                    while (running) {
                        try {
                            val client = server.accept()

                            workers.execute {
                                try {
                                    client.use { handleClient(it) }
                                } catch (e: Exception) {
                                    Log.e(TAG, "Client error", e)
                                }
                            }

                        } catch (_: SocketTimeoutException) {
                        } catch (e: SocketException) {
                            if (running) {
                                Log.e(TAG, "Socket error", e)
                            }
                        } catch (e: Exception) {
                            Log.e(TAG, "Accept error", e)
                        }
                    }
                }

            } catch (e: Exception) {
                Log.e(TAG, "Server failed", e)
            } finally {
                running = false
                serverSocket = null
                Log.i(TAG, "Server stopped")
            }

        }, "RemoteServer").start()
    }

    private fun handleClient(client: Socket) {
        client.soTimeout = 3000

        val reader = client.getInputStream().bufferedReader()
        val request = reader.readLine() ?: return

        Log.i(TAG, "Received: $request")

        val path = request
            .split(" ")
            .getOrNull(1)

        if (request.startsWith("GET ") && path == "/status") {
            val body = PlaybackStatus.toJson().toByteArray(Charsets.UTF_8)

            client.getOutputStream().apply {
                write(
                    (
                        "HTTP/1.1 200 OK\r\n" +
                        "Content-Type: application/json; charset=utf-8\r\n" +
                        "Content-Length: ${body.size}\r\n" +
                        "Cache-Control: no-store\r\n" +
                        "Connection: close\r\n\r\n"
                    ).toByteArray(Charsets.UTF_8)
                )
                write(body)
                flush()
            }
            return
        }
        // Experimental allowlisted application launcher.
        // Only explicit application names are accepted.
        val launchPackage = if (request.startsWith("GET ")) {
            when (path) {
                "/launch-app/youtubetv" ->
                    "com.google.android.youtube.tvunplugged"
                "/launch-app/youtube" ->
                    "com.google.android.youtube.tv"
                "/launch-app/netflix" ->
                    "com.netflix.ninja"
                "/launch-app/disneyplus" ->
                    "com.disney.disneyplus"
                "/launch-app/primevideo" ->
                    "com.amazon.amazonvideo.livingroom"
                "/launch-app/hulu" ->
                    "com.hulu.livingroomplus"
                else -> null
            }
        } else null

        if (launchPackage != null) {
            mainHandler.post {
                try {
                    val launchIntent = context.packageManager
                        .getLeanbackLaunchIntentForPackage(launchPackage)
                        ?: context.packageManager
                            .getLaunchIntentForPackage(launchPackage)

                    if (launchIntent == null) {
                        Log.w(TAG, "No launchable activity for $launchPackage")
                    } else {
                        launchIntent.addFlags(
                            android.content.Intent.FLAG_ACTIVITY_NEW_TASK
                        )
                        context.startActivity(launchIntent)
                        Log.i(TAG, "App launch intent submitted: $launchPackage")
                    }
                } catch (e: Exception) {
                    Log.e(TAG, "App launch failed: $launchPackage", e)
                }
            }

            val body = "Launch request queued".toByteArray(Charsets.UTF_8)

            client.getOutputStream().apply {
                write(
                    (
                        "HTTP/1.1 202 Accepted\r\n" +
                        "Content-Type: text/plain; charset=utf-8\r\n" +
                        "Content-Length: ${body.size}\r\n" +
                        "Cache-Control: no-store\r\n" +
                        "Connection: close\r\n\r\n"
                    ).toByteArray(Charsets.UTF_8)
                )
                write(body)
                flush()
            }
            return
        }
        val directTune = request.startsWith("GET ") &&
            path?.startsWith("/tune-direct/") == true

        val requestedChannel = when {
            directTune -> path!!.removePrefix("/tune-direct/")
            request.startsWith("GET ") &&
                path?.startsWith("/tune/") == true ->
                path.removePrefix("/tune/")
            else -> null
        }

        val channelId = when (requestedChannel) {
            "fox" -> "eBE0vqliUpo"
            "pbs" -> "eLKVQ9QfHYo"
            else -> {
                if (
                    requestedChannel != null &&
                    CHANNEL_ID_PATTERN.matches(requestedChannel)
                ) {
                    requestedChannel
                } else {
                    null
                }
            }
        }

        val response: String
        val status: String

        if (channelId != null) {
            mainHandler.post {
                val accepted = if (directTune) {
                    try {
                        val intent = android.content.Intent(
                            android.content.Intent.ACTION_VIEW,
                            android.net.Uri.parse(
                                "https://tv.youtube.com/watch/$channelId"
                            )
                        ).apply {
                            setPackage("com.google.android.youtube.tvunplugged")
                            addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK)
                        }

                        context.startActivity(intent)
                        Log.i(TAG, "Direct tuning intent submitted: $channelId")
                        true
                    } catch (e: Exception) {
                        Log.e(TAG, "Direct tuning failed: $channelId", e)
                        false
                    }
                } else {
                    RemoteAccessibilityService.tuneChannel(channelId)
                }

                if (accepted) {
                    Log.i(
                        TAG,
                        "${if (directTune) "Direct" else "Accessibility"} tuning request submitted: $channelId"
                    )
                } else {
                    Log.w(
                        TAG,
                        "${if (directTune) "Direct" else "Accessibility"} tuning request unavailable: $channelId"
                    )
                }
            }

            response = "Command received"
            status = "202 Accepted"

        } else {
            response = "Unknown or invalid channel"
            status = "404 Not Found"
        }

        val body = response.toByteArray(Charsets.UTF_8)

        client.getOutputStream().apply {
            write(
                (
                        "HTTP/1.1 $status\r\n" +
                                "Content-Type: text/plain; charset=utf-8\r\n" +
                                "Content-Length: ${body.size}\r\n" +
                                "Connection: close\r\n\r\n"
                        ).toByteArray(Charsets.UTF_8)
            )

            write(body)
            flush()
        }
    }

    @Synchronized
    fun stop() {
        running = false
        serverSocket?.close()
        workers.shutdownNow()

        Log.i(TAG, "Stop requested")
    }
}

