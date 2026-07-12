"""Free neural text-to-speech via edge-tts, with word-boundary timestamps.

edge-tts talks to Microsoft's public Edge Read-Aloud endpoint. It's free,
requires no API key or sign-up, and (unlike gTTS) returns word-level timing
metadata, which we use to drive the avatar's mouth animation.
"""
import asyncio
import os
import edge_tts

# A few good default voices. Full list: `edge-tts --list-voices`
VOICES = {
    "female_us": "en-US-JennyNeural",
    "male_us": "en-US-GuyNeural",
    "female_uk": "en-GB-SoniaNeural",
    "male_uk": "en-GB-RyanNeural",
}


async def _generate(text: str, voice: str, rate: str, out_path: str):
    communicate = edge_tts.Communicate(text, voice=voice, rate=rate, boundary="WordBoundary")
    word_boundaries = []

    with open(out_path, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                word_boundaries.append({
                    "text": chunk["text"],
                    # edge-tts gives offsets in 100-nanosecond units
                    "start": chunk["offset"] / 10_000_000,
                    "duration": chunk["duration"] / 10_000_000,
                })
    return word_boundaries


def _estimate_word_boundaries(text: str, audio_duration: float):
    """
    Fallback used only if the TTS engine returns audio but no boundary
    events (e.g. a future upstream API change). Spreads words evenly across
    the known audio duration -- less accurate than real timestamps, but
    keeps the app working instead of hard-failing.
    """
    words = text.split()
    if not words:
        return []
    per_word = audio_duration / len(words)
    boundaries = []
    for i, w in enumerate(words):
        boundaries.append({"text": w, "start": i * per_word, "duration": per_word * 0.9})
    return boundaries


def generate_speech(text: str, out_path: str, voice_key: str = "female_us", rate: str = "+0%"):
    """
    Generates an mp3 file at out_path and returns a list of word-boundary
    dicts: [{"text": "Hello", "start": 0.0, "duration": 0.35}, ...]
    """
    voice = VOICES.get(voice_key, voice_key)  # allow raw edge-tts voice names too
    word_boundaries = asyncio.run(_generate(text, voice, rate, out_path))

    if not word_boundaries and os.path.exists(out_path) and os.path.getsize(out_path) > 0:
        # Audio came through fine but no timing events -- estimate instead
        # of failing outright.
        from mutagen.mp3 import MP3
        try:
            duration = MP3(out_path).info.length
        except Exception:
            duration = 0
        if duration > 0:
            word_boundaries = _estimate_word_boundaries(text, duration)

    return word_boundaries
