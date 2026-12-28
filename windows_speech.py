"""Always-on, local Windows microphone dictation with Vosk."""
import json
import os
import queue
import tempfile
import threading
import zipfile
from pathlib import Path

import numpy as np
import requests
import sounddevice as sd


MODEL_NAME = "vosk-model-small-en-us-0.15"
MODEL_URL = "https://alphacephei.com/vosk/models/" + MODEL_NAME + ".zip"


def list_audio_devices():
    """Return (display label, PortAudio device id) pairs."""
    devices = [("Windows default", "")]
    try:
        host_apis = sd.query_hostapis()
        for device_id, item in enumerate(sd.query_devices()):
            if not item.get("max_input_channels", 0):
                continue
            host = host_apis[item["hostapi"]]["name"]
            if "MME" not in host and "WASAPI" not in host:
                continue
            devices.append((f"{item['name']} ({host})", str(device_id)))
    except Exception:
        pass
    return devices


def _load_model(model_dir, on_status):
    model_dir = Path(model_dir)
    model_dir.mkdir(parents=True, exist_ok=True)
    installed_model = model_dir / MODEL_NAME
    if not (installed_model / "am").is_dir():
        on_status("Downloading the free offline speech model (about 40 MB)…")
        archive = model_dir / (MODEL_NAME + ".zip")
        with requests.get(MODEL_URL, stream=True, timeout=(20, 180)) as response:
            response.raise_for_status()
            with archive.open("wb") as target:
                for chunk in response.iter_content(chunk_size=256 * 1024):
                    if chunk:
                        target.write(chunk)
        with tempfile.TemporaryDirectory(dir=model_dir) as temp_dir:
            temp_path = Path(temp_dir).resolve()
            with zipfile.ZipFile(archive) as bundle:
                for member in bundle.infolist():
                    dest = (temp_path / member.filename).resolve()
                    if temp_path not in dest.parents and dest != temp_path:
                        raise RuntimeError("The downloaded speech model archive contained an invalid path.")
                bundle.extractall(temp_path)
            extracted = temp_path / MODEL_NAME
            if not (extracted / "am").is_dir():
                raise RuntimeError("The speech model download did not contain the expected files.")
            if installed_model.exists():
                import shutil
                shutil.rmtree(installed_model)
            import shutil
            shutil.copytree(extracted, installed_model)
        archive.unlink(missing_ok=True)
    from vosk import Model, SetLogLevel
    SetLogLevel(-1)
    return Model(str(installed_model))


class WindowsSpeechListener:
    def __init__(self, device_id, model_dir, on_text, on_status, on_error):
        self.device_id = int(device_id) if str(device_id).strip() else None
        self.model_dir = model_dir
        self.on_text = on_text
        self.on_status = on_status
        self.on_error = on_error
        self.stopping = threading.Event()
        self.audio = queue.Queue(maxsize=16)
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stopping.set()

    def _run(self):
        try:
            from vosk import KaldiRecognizer
            model = _load_model(self.model_dir, self.on_status)
            if self.stopping.is_set():
                return
            device = sd.query_devices(self.device_id, "input")
            sample_rate = int(device["default_samplerate"])
            self.on_status("Voice input is on · listening continuously · offline recognition")

            def receive(indata, _frames, _time_info, status):
                if status or self.stopping.is_set():
                    return
                mono = indata[:, 0].copy()
                if sample_rate != 16000:
                    target_len = max(1, round(len(mono) * 16000 / sample_rate))
                    mono = np.interp(np.linspace(0, len(mono) - 1, target_len), np.arange(len(mono)), mono).astype(np.int16)
                try:
                    self.audio.put_nowait(mono.tobytes())
                except queue.Full:
                    pass

            recognizer = KaldiRecognizer(model, 16000)
            with sd.InputStream(device=self.device_id, channels=1, samplerate=sample_rate, dtype="int16", callback=receive):
                while not self.stopping.is_set():
                    try:
                        audio = self.audio.get(timeout=0.25)
                    except queue.Empty:
                        continue
                    if recognizer.AcceptWaveform(audio):
                        phrase = json.loads(recognizer.Result()).get("text", "").strip()
                        if phrase:
                            self.on_text(phrase)
        except Exception as exc:
            if not self.stopping.is_set():
                self.on_error(str(exc))

