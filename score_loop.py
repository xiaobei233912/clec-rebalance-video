"""Extend the measured music edit by whole repetitions of its authored inner phrase."""


def extend_score(measured, repeat_count):
    if not isinstance(repeat_count, int) or repeat_count < 0:
        raise ValueError("repeat_count must be a non-negative integer")
    score = dict(measured, repeat_count=repeat_count)
    if not repeat_count:
        return score
    phrase = measured["repeat"]
    start, end = phrase["source_in_seconds"], phrase["source_out_seconds"]
    span = end - start
    if not 0 < start < end < measured["duration"]:
        raise ValueError("Music phrase is outside the measured edit")
    for key in ("beat_times", "section_times"):
        times = measured[key]
        repeated = [t for t in times if start <= t < end]
        score[key] = ([t for t in times if t < end] +
                      [round(t + i*span, 6) for i in range(1, repeat_count+1) for t in repeated] +
                      [t + repeat_count*span for t in times if t >= end])
    score["duration"] += repeat_count*span
    return score


def extend_pcm(audio, rate, phrase, repeat_count):
    """Insert the measured phrase at its existing cosine-crossfaded splice.

    The WAV already contains both halves of the 120 ms crossfade at 'end'.
    Copying its trailing half at each new entrance preserves that exact join.
    Neither time-stretching nor an extra fade changes the beat/sample clock.
    """
    if not repeat_count:
        return audio
    import numpy as np
    start = round(rate*phrase["source_in_seconds"])
    end = round(rate*phrase["source_out_seconds"])
    half = round(rate*phrase["crossfade_seconds"]/2)
    if not 0 < start+half < end < end+half <= len(audio):
        raise ValueError("Audio is too short for the authored crossfade")
    loop = np.concatenate((audio[end:end+half], audio[start+half:end]))
    return np.concatenate([audio[:end], *([loop]*repeat_count), audio[end:]])
