"""One-second summaries from a mono 8 kHz stream. No waveform is retained."""

import numpy as np


def summarize(pcm):
    # 40 ms frames, 25 frames/s. Spectral shape and amplitude modulation.
    x = np.frombuffer(pcm, dtype="<i2")
    x = x[: len(x) // 8000 * 8000].astype(np.float32).reshape(-1, 25, 320) / 32768
    if not len(x):
        return []
    rms = np.sqrt((x * x).mean(-1))
    level = 20 * np.log10(1e-6 + rms)
    mag = np.abs(np.fft.rfft(x * np.hanning(320).astype(np.float32), axis=-1))[:, :, 1:] + 1e-7
    p = mag / mag.sum(-1, keepdims=True)
    flux = np.abs(np.diff(p, axis=1)).sum(-1)
    entropy = -(p * np.log(p)).sum(-1)
    zcr = ((x[:, :, 1:] * x[:, :, :-1]) < 0).mean(-1)
    bands = p.reshape(len(x), 25, 10, 16).sum(-1)
    peak = p.max(-1)
    periodic = np.fft.irfft(mag**2, axis=-1)
    voice = periodic[:, :, 20:110].max(-1) / (periodic[:, :, 0] + 1e-8)
    cols = [
        level.mean(1),
        level.std(1),
        (level < -55).mean(1),
        np.abs(np.diff(level, axis=1)).mean(1),
    ]
    for v in (flux, entropy, zcr, peak, voice):
        cols.extend((v.mean(1), v.std(1)))
    cols.extend(bands.mean(1).T)
    return np.stack(cols, axis=1).astype(float).round(5).tolist()


def aligned(times, start, summaries):
    """Match one-second summaries to the actual seek origin, including gaps."""
    x = np.asarray(summaries, dtype=float)
    if x.ndim != 2 or x.shape[1] != 24 or not np.isfinite(x).all():
        raise ValueError("Invalid audio features")
    result = []
    for t in times:
        k = int(t - start)
        if t < start or k >= len(x) + 1:
            raise ValueError("Missing audio coverage")
        k = min(k, len(x) - 1)
        here = x[max(0, k - 1) : k + 2].mean(0)
        left = x[max(0, k - 6) : k + 1].mean(0)
        right = x[k : k + 7].mean(0)
        # The same music may span a cut. Let the classifier compare timbre,
        # rhythmic change and level on both sides, rather than force a split.
        delta = np.abs(right - left)
        result.append([
            *here.tolist(),
            *delta[[0, 1, 2, 4, 6, 12]].tolist(),
            float(delta[14:].sum()),
            float(here[0] - x[max(0, k - 10) : k + 11, 0].mean()),
        ])
    return result
