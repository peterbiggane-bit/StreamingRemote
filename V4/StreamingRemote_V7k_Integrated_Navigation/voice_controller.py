import asyncio
import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
from androidtvremote2 import AndroidTVRemote


class VoiceController:
    def __init__(self, host, credentials_folder, status_callback=None):
        self.host = host
        self.credentials_folder = Path(credentials_folder)
        self.status_callback = status_callback or (lambda message: None)
        self.remote = None
        self.loop = None
        self.thread = None
        self.connected = False
        self.busy = False

    def status(self, message):
        self.status_callback(message)

    def start(self):
        if self.thread and self.thread.is_alive():
            return

        self.thread = threading.Thread(
            target=self._run_loop,
            daemon=True,
        )
        self.thread.start()

    def _run_loop(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.loop.create_task(self._connect_until_ready())
        self.loop.run_forever()

    async def _connect_until_ready(self):
        while not self.connected:
            await self._connect()

            if self.connected:
                return

            self.status("GOOGLE TV OFFLINE - RETRYING IN 5 SECONDS")
            await asyncio.sleep(5)

    async def _connect(self):
        try:
            self.status("CONNECTING TO GOOGLE TV")

            self.remote = AndroidTVRemote(
                client_name="StreamingRemote V7",
                certfile=str(self.credentials_folder / "client.crt"),
                keyfile=str(self.credentials_folder / "client.key"),
                host=self.host,
                enable_voice=True,
            )

            self.remote.add_is_available_updated_callback(
                self._availability_changed
            )

            await self.remote.async_connect()
            self.connected = True
            self.status("GOOGLE TV CONNECTED")

            self.remote.keep_reconnecting()

        except Exception as exc:
            self.connected = False
            self.status(
                "GOOGLE TV CONNECTION FAILED: {}".format(
                    str(exc)[:100]
                )
            )

    def _availability_changed(self, available):
        self.connected = bool(available)

        if available:
            self.status("GOOGLE TV RECONNECTED")
        else:
            self.status("GOOGLE TV DISCONNECTED - RECONNECTING")
    def activate_voice(self):
        if self.busy:
            self.status("MICROPHONE ALREADY ACTIVE")
            return

        if not self.connected or self.loop is None:
            self.status("GOOGLE TV NOT CONNECTED")
            return

        self.busy = True
        asyncio.run_coroutine_threadsafe(
            self._voice_session(), self.loop
        )

    async def _voice_session(self):
        try:
            self.status("STARTING MICROPHONE")

            async with await self.remote.start_voice(timeout=8) as voice:
                rate = 8000
                block_samples = 4096
                packet_bytes = 20480
                duration = 5

                buffer = bytearray()
                total_samples = 0
                loop = asyncio.get_running_loop()

                self.status("SPEAK NOW")

                with sd.InputStream(
                    device=1,
                    samplerate=rate,
                    channels=1,
                    dtype="int16",
                    blocksize=block_samples,
                ) as stream:

                    while total_samples < rate * duration:
                        data, overflowed = await loop.run_in_executor(
                            None, stream.read, block_samples
                        )

                        buffer.extend(data.tobytes())
                        total_samples += len(data)

                        while len(buffer) >= packet_bytes:
                            packet = bytes(buffer[:packet_bytes])
                            del buffer[:packet_bytes]

                            if not voice.send_chunk(packet):
                                raise RuntimeError(
                                    "Voice session closed"
                                )

                if buffer:
                    packet = bytes(buffer).ljust(
                        packet_bytes, b"\x00"
                    )
                    if not voice.send_chunk(packet):
                        raise RuntimeError(
                            "Voice session closed"
                        )

                self.status("PROCESSING VOICE COMMAND")
                await asyncio.sleep(3)

            self.status("VOICE SESSION COMPLETE")

        except Exception as exc:
            self.status(
                "VOICE ERROR: {}".format(str(exc)[:100])
            )
        finally:
            self.busy = False

    def send_remote_key(self, key):
        allowed = {
            "POWER",
            "VOLUME_UP",
            "VOLUME_DOWN",
            "VOLUME_MUTE",
            "HOME",
            "BACK",
            "DPAD_UP",
            "DPAD_DOWN",
            "DPAD_LEFT",
            "DPAD_RIGHT",
            "DPAD_CENTER",
            "CHANNEL_UP",
            "CHANNEL_DOWN",
        }

        if key not in allowed:
            self.status("UNSUPPORTED REMOTE KEY")
            return

        if not self.connected or self.loop is None:
            self.status("GOOGLE TV NOT CONNECTED")
            return

        async def send():
            try:
                self.remote.send_key_command(key)
                self.status("REMOTE COMMAND SENT: " + key)
            except Exception as exc:
                self.status(
                    "REMOTE COMMAND FAILED: {}".format(str(exc)[:100])
                )

        asyncio.run_coroutine_threadsafe(send(), self.loop)
    def stop(self):
        if self.remote:
            self.remote.disconnect()
        self.connected = False