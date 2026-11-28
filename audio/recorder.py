from collections import Counter
from threading import Event

import numpy as np
import sounddevice as sd
from PySide6.QtCore import QThread, Signal

MAX_SECONDS = 300


def inputs():
    hosts = sd.query_hostapis()
    duplicates = Counter()
    result = []
    for index, device in enumerate(sd.query_devices()):
        if not device["max_input_channels"]:
            continue
        backend = hosts[device["hostapi"]]["name"]
        name = device["name"]
        label = f"{name} · {backend}"
        duplicates[label] += 1
        if duplicates[label] > 1:
            label = f"{label} ({duplicates[label]})"
        result.append((label, index))
    return result


class Recorder(QThread):
    audio_ready = Signal(bytes, int)
    failed = Signal(str)

    def __init__(self, microphone=""):
        super().__init__()
        self.microphone = microphone
        self.stop_requested = Event()
        self.level = 0.0

    def run(self):
        chunks = []
        disconnected = Event()

        def callback(data, frames, timing, status):
            if self.stop_requested.is_set():
                raise sd.CallbackStop
            samples = data[:, 0]
            chunks.append(samples.astype("<i2", copy=True).tobytes())
            peak = np.abs(samples.astype(np.int32)).max(initial=0)
            self.level = min(1.0, float(peak) / 12000)
            if len(chunks) * frames >= MAX_SECONDS * rate:
                raise sd.CallbackStop

        try:
            device = dict(inputs()).get(self.microphone) if self.microphone else None
            if self.microphone and device is None:
                self.failed.emit(
                    "The selected microphone is unavailable. Check Dashboard → Dictation."
                )
                return
            rate = round(sd.query_devices(device=device, kind="input")["default_samplerate"])
            with sd.InputStream(
                device=device,
                samplerate=rate,
                channels=1,
                dtype="int16",
                blocksize=max(1, rate // 25),
                callback=callback,
                finished_callback=disconnected.set,
            ) as stream:
                while not self.stop_requested.wait(0.08):
                    if disconnected.is_set() or not stream.active:
                        if sum(map(len, chunks)) < (MAX_SECONDS - 0.2) * rate * 2:
                            self.failed.emit("Microphone disconnected during recording.")
                            return
                        break
        except (sd.PortAudioError, ValueError, OSError, TypeError, KeyError):
            self.failed.emit("Could not open or read the selected microphone.")
            return
        self.audio_ready.emit(b"".join(chunks), rate)
