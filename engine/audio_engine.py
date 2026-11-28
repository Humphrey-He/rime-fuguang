"""
Low-latency polyphonic warm acoustic audio engine for Weasel skins.
Uses sounddevice OutputStream + NumPy real-time pitch resampling (+-3%) & mixing.
Supports hot-swapping per-theme sound packs (WAV files) and instant mute toggles.
"""

import random
import threading
import time
from pathlib import Path

import numpy as np
from scipy.io import wavfile

try:
    import sounddevice as sd
except Exception:
    sd = None

SR = 44100


class _Voice:
    __slots__ = ("data", "pos", "step", "gain")

    def __init__(self, data: np.ndarray, step: float, gain: float):
        self.data = data
        self.pos = 0.0
        self.step = step
        self.gain = gain


class AudioEngine:
    def __init__(self, base_dir: Path):
        self.base_dir = base_dir
        self.enabled = True
        self.easter_egg_enabled = True
        self.master_volume = 0.65

        self.samples: dict[str, np.ndarray] = {}
        self._voices: list[_Voice] = []
        self._lock = threading.Lock()
        self._stream = None
        self._loaded_dir: Path | None = None
        self._stream_retry_at = 0.0
        self._stream_retry_delay = 1.0
        self._next_health_check = 0.0

        # C-major pentatonic neighbor walker state (0..4)
        self._penta_idx = 0
        self._stage3_shimmer_counter = 0
        self._last_easter_egg_ts = 0.0

    def load_pack(self, sound_dir_rel: str | None):
        if not sound_dir_rel:
            self.samples.clear()
            self._loaded_dir = None
            self.close()
            return
        sdir = Path(sound_dir_rel)
        if not sdir.is_absolute():
            sdir = self.base_dir / sdir
        if sdir == self._loaded_dir and self.samples:
            self._ensure_stream()
            return
        if not sdir.is_dir():
            self.samples.clear()
            self._loaded_dir = None
            self.close()
            return

        loaded = {}
        for wav_path in sdir.glob("*.wav"):
            try:
                sr, data = wavfile.read(wav_path)
                if data.ndim > 1:
                    data = data.mean(axis=1)
                if data.dtype == np.int16:
                    arr = data.astype(np.float32) / 32768.0
                elif data.dtype == np.int32:
                    arr = data.astype(np.float32) / 2147483648.0
                else:
                    arr = data.astype(np.float32)
                if sr != SR and len(arr) > 4:
                    new_len = int(round(len(arr) * SR / sr))
                    x_old = np.linspace(0.0, 1.0, len(arr), dtype=np.float32)
                    x_new = np.linspace(0.0, 1.0, new_len, dtype=np.float32)
                    arr = np.interp(x_new, x_old, arr).astype(np.float32)
                loaded[wav_path.stem] = np.ascontiguousarray(arr, dtype=np.float32)
            except Exception:
                pass
        with self._lock:
            self.samples = loaded
            self._loaded_dir = sdir
        self._ensure_stream()

    def _ensure_stream(self):
        if sd is None or self._stream is not None or not self.samples:
            return
        now = time.monotonic()
        if now < self._stream_retry_at:
            return
        stream = None
        try:
            stream = sd.OutputStream(
                samplerate=SR,
                channels=1,
                dtype="float32",
                blocksize=256,
                latency="low",
                callback=self._audio_callback,
            )
            stream.start()
            self._stream = stream
            self._stream_retry_at = 0.0
            self._stream_retry_delay = 1.0
        except Exception:
            self._stream = None
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass
            self._stream_retry_at = now + self._stream_retry_delay
            self._stream_retry_delay = min(30.0, self._stream_retry_delay * 2.0)

    def close(self):
        stream = self._stream
        self._stream = None
        with self._lock:
            self._voices.clear()
        if stream is not None:
            try:
                stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        self._stream_retry_at = 0.0

    def resume(self):
        self._stream_retry_at = 0.0
        self._stream_retry_delay = 1.0
        self._ensure_stream()

    def tick(self):
        now = time.monotonic()
        if self._stream is not None and now >= self._next_health_check:
            self._next_health_check = now + 1.0
            try:
                healthy = self._stream.active
            except Exception:
                healthy = False
            if not healthy:
                self.close()
        self._ensure_stream()

    def _audio_callback(self, outdata, frames, _time_info, _status):
        buf = np.zeros(frames, dtype=np.float32)
        with self._lock:
            if self._voices:
                alive = []
                idx_base = np.arange(frames, dtype=np.float32)
                for v in self._voices:
                    n_len = len(v.data)
                    positions = v.pos + idx_base * v.step
                    valid = positions < (n_len - 1)
                    if not np.any(valid):
                        continue
                    p_v = positions[valid]
                    i0 = p_v.astype(np.int32)
                    frac = p_v - i0
                    sampled = v.data[i0] * (1.0 - frac) + v.data[i0 + 1] * frac
                    buf[: len(sampled)] += sampled * v.gain
                    v.pos += frames * v.step
                    if v.pos < (n_len - 1):
                        alive.append(v)
                self._voices = alive

        # Soft warm limiter prevents harsh digital clipping during rapid bursts
        if self.master_volume > 0.0:
            buf *= self.master_volume
            np.tanh(buf, out=buf)
        else:
            buf.fill(0.0)
        outdata[:, 0] = buf

    def _trigger(self, name: str, gain: float = 1.0, pitch_jitter: float = 0.03, vol_jitter: float = 0.03):
        if not self.enabled or not self.samples or self._stream is None:
            return
        data = self.samples.get(name)
        if data is None:
            return
        step = 1.0 + random.uniform(-pitch_jitter, pitch_jitter)
        g = gain * (1.0 + random.uniform(-vol_jitter, vol_jitter))
        with self._lock:
            if len(self._voices) >= 24:
                self._voices.pop(0)
            self._voices.append(_Voice(data, step, g))

    def play_key(self, flow_stage: int = 1):
        keys = [k for k in ("key_soft_0", "key_soft_1", "key_soft_2") if k in self.samples]
        if keys:
            self._trigger(random.choice(keys), gain=0.85, pitch_jitter=0.03, vol_jitter=0.03)

        # Stage 2 & 3: blend gentle C-major pentatonic kalimba neighbor-walk
        if flow_stage >= 2:
            step = random.choice([-1, 1]) if random.random() < 0.82 else random.choice([-2, 2])
            self._penta_idx = max(0, min(4, self._penta_idx + step))
            penta_gain = 0.24 if flow_stage == 2 else 0.32
            self._trigger(f"penta_{self._penta_idx}", gain=penta_gain, pitch_jitter=0.006, vol_jitter=0.06)

        # Stage 3: ultra-subtle airy harp/windchime overtone every few keys
        if flow_stage >= 3:
            self._stage3_shimmer_counter += 1
            if self._stage3_shimmer_counter >= 5:
                self._stage3_shimmer_counter = 0
                self._trigger("flow_shimmer", gain=0.14, pitch_jitter=0.01, vol_jitter=0.05)

    def play_commit(self, is_long_sentence: bool = False):
        self._trigger("commit_celesta", gain=0.62, pitch_jitter=0.015, vol_jitter=0.03)
        if is_long_sentence:
            self._maybe_play_cat_easter_egg(prob=0.05)

    def play_backspace(self):
        self._trigger("backspace_eraser", gain=0.72, pitch_jitter=0.03, vol_jitter=0.04)

    def play_page(self):
        self._trigger("page_flip", gain=0.60, pitch_jitter=0.03, vol_jitter=0.04)

    def play_cooldown_chord(self):
        self._trigger("cooldown_chord", gain=0.38, pitch_jitter=0.004, vol_jitter=0.03)

    def maybe_play_wake_easter_egg(self):
        self._maybe_play_cat_easter_egg(prob=0.035)

    def _maybe_play_cat_easter_egg(self, prob: float):
        if not (self.enabled and self.easter_egg_enabled):
            return
        now = time.perf_counter()
        if now - self._last_easter_egg_ts < 14.0:
            return
        if random.random() < prob:
            self._last_easter_egg_ts = now
            choice = random.choice(["cat_meow", "cat_purr"])
            self._trigger(choice, gain=0.32, pitch_jitter=0.025, vol_jitter=0.05)
