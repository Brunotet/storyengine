"""Proof 2: a natural voice (Chatterbox, MIT licence) reading the first line of the story on CPU."""
import time

import torchaudio
from chatterbox.tts import ChatterboxTTS

t = time.time()
model = ChatterboxTTS.from_pretrained(device="cpu")
print("load %.0fs" % (time.time() - t), flush=True)
text = "Dschahan was once on his way to his lord, to present him with a chicken. But some robbers snatched it right out of his hand, and fled!"
t = time.time()
wav = model.generate(text, exaggeration=0.65, cfg_weight=0.35)
torchaudio.save("/tmp/proof/voice.wav", wav, model.sr)
print("generated %.1fs of speech in %.0fs" % (wav.shape[-1] / model.sr, time.time() - t), flush=True)
