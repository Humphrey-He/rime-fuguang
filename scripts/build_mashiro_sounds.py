"""
Stage 2 Warm Acoustic Sound Pack Synthesizer for Mashiro Skin
Synthesizes high-craft, low-pass filtered, gentle 44.1kHz mono WAV samples:
  - key_soft_{0..2}.wav   : warm raindrop / felt-piano / soft-cork tap (32~42ms)
  - commit_celesta.wav    : airy glass windchime / celesta tone (~135ms gentle tail)
  - backspace_eraser.wav  : soft sketchbook eraser brush (~42ms)
  - page_flip.wav         : light crisp paper turn (~38ms)
  - penta_{0..4}.wav      : C-major pentatonic kalimba / music-box notes (C5,D5,E5,G5,A5)
  - flow_shimmer.wav      : ultra-soft Stage 3 airy harp/windchime overtone
  - cooldown_chord.wav    : warm music-box Cmaj9 resolution chord (~480ms)
  - cat_meow.wav          : ultra-gentle soft kitten "mew" easter egg
  - cat_purr.wav          : gentle cozy kitten purr easter egg

All WAV files are saved in themes/mashiro_light/sounds/ and can be replaced
anytime with custom recordings of the same filenames.
"""

from pathlib import Path
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, filtfilt

BASE_DIR = Path(__file__).resolve().parent.parent
SOUNDS_DIR = BASE_DIR / "themes" / "mashiro_light" / "sounds"
SR = 44100


def lowpass(sig: np.ndarray, cutoff_hz: float, order: int = 3) -> np.ndarray:
    nyq = 0.5 * SR
    b, a = butter(order, min(0.95, cutoff_hz / nyq), btype="low")
    return filtfilt(b, a, sig)


def bandpass(sig: np.ndarray, lo_hz: float, hi_hz: float, order: int = 3) -> np.ndarray:
    nyq = 0.5 * SR
    b, a = butter(order, [max(0.001, lo_hz / nyq), min(0.95, hi_hz / nyq)], btype="band")
    return filtfilt(b, a, sig)


def save_wav(path: Path, sig: np.ndarray, peak: float = 0.65):
    sig = sig.astype(np.float64)
    sig -= np.mean(sig)
    mx = np.max(np.abs(sig))
    if mx > 1e-9:
        sig = sig / mx * peak
    # Micro 2ms fade-in/out to eliminate any click
    n_fade = min(len(sig) // 4, int(0.002 * SR))
    if n_fade > 1:
        sig[:n_fade] *= np.linspace(0.0, 1.0, n_fade)
        sig[-n_fade:] *= np.linspace(1.0, 0.0, n_fade)
    pcm = np.clip(sig * 32767.0, -32767, 32767).astype(np.int16)
    wavfile.write(path, SR, pcm)


def synth_soft_key(seed: int, base_f: float, dur_ms: float) -> np.ndarray:
    """Warm damped soft-cork / mahjong keycap / raindrop-on-leaf tap (32~42ms)."""
    rng = np.random.default_rng(seed)
    n = int(SR * dur_ms / 1000.0)
    t = np.arange(n) / SR

    # Pitch-drop warm body thump (like soft wood/cork resonance)
    f_env = base_f * (1.0 + 0.55 * np.exp(-t / 0.0045))
    phase = 2.0 * np.pi * np.cumsum(f_env) / SR
    body = np.sin(phase) * np.exp(-t / 0.0085)

    # Secondary mellow felt-wood overtone
    over = 0.35 * np.sin(2.0 * np.pi * (base_f * 2.15) * t) * np.exp(-t / 0.005)

    # Tiny muted velvet tactile transient (heavily low-passed)
    noise = rng.normal(0.0, 1.0, n)
    noise = lowpass(noise, 1800.0, order=3) * np.exp(-t / 0.0032) * 0.28

    sig = body + over + noise
    return lowpass(sig, 2400.0, order=3)


def synth_celesta(freq: float, dur_ms: float = 150.0) -> np.ndarray:
    """Delicate glass windchime / celesta tone with silky 120~140ms tail."""
    n = int(SR * dur_ms / 1000.0)
    t = np.arange(n) / SR
    attack = 1.0 - np.exp(-t / 0.0025)
    sig = (
        1.00 * np.sin(2.0 * np.pi * freq * t) * np.exp(-t / 0.055)
        + 0.32 * np.sin(2.0 * np.pi * (freq * 2.0) * t) * np.exp(-t / 0.035)
        + 0.14 * np.sin(2.0 * np.pi * (freq * 3.005) * t) * np.exp(-t / 0.020)
        + 0.06 * np.sin(2.0 * np.pi * (freq * 4.01) * t) * np.exp(-t / 0.012)
    ) * attack
    return lowpass(sig, 4800.0, order=2)


def synth_kalimba(freq: float, dur_ms: float = 190.0) -> np.ndarray:
    """Warm wooden kalimba / music-box note for C-major pentatonic flow."""
    n = int(SR * dur_ms / 1000.0)
    t = np.arange(n) / SR
    attack = 1.0 - np.exp(-t / 0.002)
    sig = (
        1.00 * np.sin(2.0 * np.pi * freq * t) * np.exp(-t / 0.068)
        + 0.26 * np.sin(2.0 * np.pi * (freq * 2.0) * t) * np.exp(-t / 0.032)
        + 0.09 * np.sin(2.0 * np.pi * (freq * 2.98) * t) * np.exp(-t / 0.015)
        + 0.15 * np.sin(2.0 * np.pi * (freq * 0.5) * t) * np.exp(-t / 0.020)
    ) * attack
    return lowpass(sig, 3600.0, order=3)


def synth_eraser(dur_ms: float = 44.0) -> np.ndarray:
    """Soft rubber eraser brushing across thick sketch paper."""
    rng = np.random.default_rng(42)
    n = int(SR * dur_ms / 1000.0)
    t = np.arange(n) / SR
    # Smooth pink-ish filtered noise with rounded bell envelope
    raw = rng.normal(0.0, 1.0, n)
    env = np.sin(np.pi * (t / (dur_ms / 1000.0))) ** 1.3
    brush = bandpass(raw, 320.0, 1450.0, order=3) * env
    # Subtle soft low thud
    thud = 0.25 * np.sin(2.0 * np.pi * 190.0 * t) * np.exp(-t / 0.012)
    return lowpass(brush + thud, 1700.0, order=3)


def synth_page_flip(dur_ms: float = 38.0) -> np.ndarray:
    """Light, airy paper page turn sound."""
    rng = np.random.default_rng(77)
    n = int(SR * dur_ms / 1000.0)
    t = np.arange(n) / SR
    raw = rng.normal(0.0, 1.0, n)
    env = (t / (dur_ms / 1000.0)) ** 0.7 * np.exp(-t / 0.011)
    sig = bandpass(raw, 850.0, 2900.0, order=3) * env
    return lowpass(sig, 3200.0, order=2)


def synth_flow_shimmer(dur_ms: float = 320.0) -> np.ndarray:
    """Ultra-delicate airy harp/windchime overtone for Stage 3."""
    n = int(SR * dur_ms / 1000.0)
    t = np.arange(n) / SR
    attack = 1.0 - np.exp(-t / 0.018)
    # Soft fifth + ninth airy shimmer (G5 + D6 + E6)
    sig = (
        0.55 * np.sin(2.0 * np.pi * 783.99 * t) * np.exp(-t / 0.13)
        + 0.40 * np.sin(2.0 * np.pi * 1174.66 * t) * np.exp(-t / 0.11)
        + 0.25 * np.sin(2.0 * np.pi * 1318.51 * t) * np.exp(-t / 0.09)
    ) * attack
    return lowpass(sig, 3800.0, order=2)


def synth_cooldown_chord(dur_ms: float = 540.0) -> np.ndarray:
    """Warm music-box Cmaj9 resolution arpeggio on flow cooldown."""
    n = int(SR * dur_ms / 1000.0)
    out = np.zeros(n, dtype=np.float64)
    # C5, E5, G5, D6 gently rolled 38ms apart
    notes = [(523.25, 0.000, 0.75), (659.25, 0.038, 0.65), (783.99, 0.076, 0.60), (1174.66, 0.118, 0.45)]
    for freq, delay_s, amp in notes:
        start = int(delay_s * SR)
        rem = n - start
        if rem <= 0:
            continue
        t = np.arange(rem) / SR
        att = 1.0 - np.exp(-t / 0.004)
        tone = (
            np.sin(2.0 * np.pi * freq * t) * np.exp(-t / 0.145)
            + 0.22 * np.sin(2.0 * np.pi * freq * 2.0 * t) * np.exp(-t / 0.075)
        ) * att * amp
        out[start:] += tone
    return lowpass(out, 3600.0, order=2)


def synth_cat_meow(dur_ms: float = 280.0) -> np.ndarray:
    """Soft, tiny, gentle synthesized kitten 'mew' easter egg (low volume, warm)."""
    n = int(SR * dur_ms / 1000.0)
    t = np.arange(n) / SR
    u = t / (dur_ms / 1000.0)
    # Cute pitch contour: 660Hz -> rises softly to 920Hz -> drops gently to 600Hz
    f0 = 640.0 + 270.0 * np.sin(np.pi * np.clip(u * 1.15, 0.0, 1.0)) ** 1.4 - 70.0 * u
    phase = 2.0 * np.pi * np.cumsum(f0) / SR
    # Soft vocal harmonics (rounded, non-harsh)
    vox = (
        0.75 * np.sin(phase)
        + 0.35 * np.sin(2.0 * phase)
        + 0.14 * np.sin(3.0 * phase)
    )
    env = (np.sin(np.pi * u) ** 1.15) * (1.0 - 0.25 * u)
    sig = bandpass(vox * env, 480.0, 2400.0, order=2)
    return lowpass(sig, 2200.0, order=3)


def synth_cat_purr(dur_ms: float = 380.0) -> np.ndarray:
    """Cozy gentle low-frequency kitten purr easter egg."""
    rng = np.random.default_rng(108)
    n = int(SR * dur_ms / 1000.0)
    t = np.arange(n) / SR
    u = t / (dur_ms / 1000.0)
    # 26 Hz soft motor modulation over warm low-band filtered texture
    mod = 0.55 + 0.45 * np.sin(2.0 * np.pi * 26.0 * t)
    noise = bandpass(rng.normal(0.0, 1.0, n), 75.0, 320.0, order=3)
    hum = 0.45 * np.sin(2.0 * np.pi * 110.0 * t) + 0.25 * np.sin(2.0 * np.pi * 220.0 * t)
    env = np.sin(np.pi * u) ** 1.3
    return lowpass((noise * 1.4 + hum * 0.4) * mod * env, 420.0, order=3)


def main():
    SOUNDS_DIR.mkdir(parents=True, exist_ok=True)

    # 3 subtle variations of soft raindrop/cork key taps (32~42ms)
    save_wav(SOUNDS_DIR / "key_soft_0.wav", synth_soft_key(11, 315.0, 34.0), peak=0.58)
    save_wav(SOUNDS_DIR / "key_soft_1.wav", synth_soft_key(22, 345.0, 37.0), peak=0.58)
    save_wav(SOUNDS_DIR / "key_soft_2.wav", synth_soft_key(33, 295.0, 40.0), peak=0.58)

    # Commit celesta / windchime (C6 = 1046.5Hz)
    save_wav(SOUNDS_DIR / "commit_celesta.wav", synth_celesta(1046.50, 155.0), peak=0.50)

    # Backspace soft eraser & page flip
    save_wav(SOUNDS_DIR / "backspace_eraser.wav", synth_eraser(44.0), peak=0.45)
    save_wav(SOUNDS_DIR / "page_flip.wav", synth_page_flip(38.0), peak=0.42)

    # C-major pentatonic kalimba notes: C5, D5, E5, G5, A5
    for idx, freq in enumerate([523.25, 587.33, 659.25, 783.99, 880.00]):
        save_wav(SOUNDS_DIR / f"penta_{idx}.wav", synth_kalimba(freq, 185.0), peak=0.46)

    # Stage 3 shimmer, Cooldown chord, and Cat easter eggs
    save_wav(SOUNDS_DIR / "flow_shimmer.wav", synth_flow_shimmer(320.0), peak=0.35)
    save_wav(SOUNDS_DIR / "cooldown_chord.wav", synth_cooldown_chord(540.0), peak=0.42)
    save_wav(SOUNDS_DIR / "cat_meow.wav", synth_cat_meow(270.0), peak=0.38)
    save_wav(SOUNDS_DIR / "cat_purr.wav", synth_cat_purr(380.0), peak=0.40)

    print(f"[OK] Synthesized {len(list(SOUNDS_DIR.glob('*.wav')))} warm sound samples in {SOUNDS_DIR}")


if __name__ == "__main__":
    main()
