"""Sound made on demand: voices (Kokoro) and effects synthesised from what happens in the shot."""
import os
import subprocess
import sys
import wave

import numpy as np

SR = 24000
rng = np.random.default_rng(7)


def save(path, x, rate=SR):
    w = wave.open(path, "wb")
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(rate)
    w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    w.close()


def load(path):
    w = wave.open(path, "rb")
    x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16) / 32768.0
    w.close()
    return x


def speak(text, voice):
    subprocess.run([os.environ.get("TTS_PY", sys.executable), "audio.py", voice, "/tmp/say.wav", text], check=True)
    return load("/tmp/say.wav")


def _t(d):
    return np.linspace(0, d, int(SR * d), endpoint=False)


def tone(f0, f1, d, decay=4.0):
    t = _t(d)
    return np.sin(2 * np.pi * np.cumsum(f0 + (f1 - f0) * t / d) / SR) * np.exp(-decay * t / d)


def noise(d, decay=5.0, smooth=1):
    t = _t(d)
    x = rng.uniform(-1, 1, len(t))
    if smooth > 1:
        x = np.convolve(x, np.ones(smooth) / smooth, "same") * smooth ** 0.5
    return x * np.exp(-decay * t / d)


def mix(*parts):
    out = np.zeros(max(len(p) for p in parts))
    for p in parts:
        out[:len(p)] += p
    return out


def effect(name):
    if name == "step":
        return noise(0.09, 6, 14) * 0.2
    if name == "slam":
        return mix(tone(95, 40, 0.6, 5) * 0.9, noise(0.4, 7, 5) * 0.4)
    if name == "kick":
        return mix(tone(160, 55, 0.3, 5) * 0.9, noise(0.15, 8, 2) * 0.4)
    if name == "thud":
        return mix(tone(80, 35, 0.4, 5) * 0.8, noise(0.25, 6, 25) * 0.3)
    if name == "slip":
        return tone(1150, 240, 0.6, 1.5) * 0.22
    if name == "cluck":
        gap = np.zeros(int(SR * 0.07))
        return np.concatenate([tone(720, 430, 0.07, 2), gap, tone(760, 420, 0.07, 2), gap, tone(980, 330, 0.22, 2)]) * 0.3
    if name == "swish":
        return noise(0.6, 0.5, 3) * np.sin(np.pi * _t(0.6) / 0.6) * 0.15
    if name == "creak":
        return tone(340, 210, 0.7, 1) * (0.5 + 0.5 * np.sin(2 * np.pi * 24 * _t(0.7))) * 0.18
    return tone(300, 900, 0.12, 3) * 0.25


def place(track, clip, at):
    i = max(0, int(at * SR))
    if i < len(track):
        track[i:i + len(clip)] += clip[:len(track) - i]


def bed(seconds, outdoor, start):
    """wind and birds (outdoors) and a soft plucked tune"""
    n = int(seconds * SR)
    x = np.convolve(rng.uniform(-1, 1, n), np.ones(60) / 60, "same") * (0.08 if outdoor else 0.015)
    if outdoor:
        for _ in range(int(seconds / 1.8) + 1):
            place(x, tone(rng.uniform(2800, 4200), rng.uniform(3200, 4800), 0.09, 2) * 0.025, rng.uniform(0, seconds))
    notes = (220.0, 261.6, 293.7, 329.6, 392.0, 329.6, 293.7, 261.6)
    for i in range(int(seconds / 0.5) + 1):
        f = notes[(int(start / 0.5) + i) % len(notes)]
        place(x, tone(f, f, 0.45, 4) * 0.035, i * 0.5)
    return x


def envelope(x, fps):
    n = int(SR / fps)
    vals = [float(np.sqrt(np.mean(x[i:i + n] ** 2))) for i in range(0, len(x), n)]
    top = max(vals + [1e-6])
    return [round(min(1.0, v / top * 1.4), 3) for v in vals]


if __name__ == "__main__":
    from kokoro_onnx import Kokoro
    voice, path, text = sys.argv[1:4]
    samples, rate = Kokoro("kokoro.onnx", "voices.bin").create(text, voice=voice, speed=1.0, lang="en-gb" if voice[0] == "b" else "en-us")
    save(path, samples, rate)
