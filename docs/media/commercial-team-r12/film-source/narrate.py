from pathlib import Path
import os, json, soundfile as sf, sherpa_onnx as sherpa

here = Path(__file__).resolve().parent
model = Path(os.environ["KOKORO_MODEL"])
folder = here / "audio"
folder.mkdir(exist_ok=True)
lex = ",".join(str(model / x) for x in ["lexicon-zh.txt", "lexicon-us-en.txt"])
k = sherpa.OfflineTtsKokoroModelConfig(
    model=str(model / "model.onnx"),
    lexicon=lex,
    voices=str(model / "voices.bin"),
    tokens=str(model / "tokens.txt"),
    data_dir=str(model / "espeak-ng-data"),
    lang="zh",
)
cfg = sherpa.OfflineTtsConfig(
    model=sherpa.OfflineTtsModelConfig(
        kokoro=k, num_threads=4, debug=False, provider="cpu"
    ),
    rule_fsts=",".join(str(model / x) for x in ["date-zh.fst", "phone-zh.fst"]),
    max_num_sentences=1,
)
tts = sherpa.OfflineTts(cfg)
import numpy as np

bounds = []
for i, line in enumerate(json.loads((here / "lines.json").read_text())):
    parts = []
    rate = 24000
    for clause in line:
        speech = tts.generate(clause, sid=4, speed=0.97)
        rate = speech.sample_rate
        samples = np.asarray(speech.samples)
        nz = np.flatnonzero(np.abs(samples) > 0.006)
        parts.append(
            samples[
                max(0, nz[0] - int(0.10 * rate)) : min(
                    len(samples), nz[-1] + int(0.13 * rate)
                )
            ]
        )
    gap = int(rate * 0.20)
    bounds.append(round((len(parts[0]) + gap / 2) / rate, 4))
    sf.write(
        folder / f"{i:02d}.flac",
        np.concatenate([parts[0], np.zeros(gap), parts[1]]),
        rate,
        subtype="PCM_16",
    )
    print(i, bounds[-1], flush=True)
(here / "cue-breaks.json").write_text(json.dumps(bounds, indent=2))
