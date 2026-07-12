"""Free neural text-to-speech via edge-tts, with word-boundary timestamps.

edge-tts talks to Microsoft's public Edge Read-Aloud endpoint. It's free,
requires no API key or sign-up, and (unlike gTTS) returns word-level timing
metadata, which we use to drive the avatar's mouth animation.
"""
import asyncio
import edge_tts

# A few good default voices. Full list: `edge-tts --list-voices`
VOICES = {
    "female_us": "en-US-JennyNeural",
    "male_us": "en-US-GuyNeural",
    "female_uk": "en-GB-SoniaNeural",
    "male_uk": "en-GB-RyanNeural",
}


async def _generate(text: str, voice: str, rate: str, out_path: str):
    communicate = edge_tts.Communicate(text, voice=voice, rate=rate)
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


def generate_speech(text: str, out_path: str, voice_key: str = "female_us", rate: str = "+0%"):
    """
    Generates an mp3 file at out_path and returns a list of word-boundary
    dicts: [{"text": "Hello", "start": 0.0, "duration": 0.35}, ...]
    """
    voice = VOICES.get(voice_key, voice_key)  # allow raw edge-tts voice names too
    word_boundaries = asyncio.run(_generate(text, voice, rate, out_path))
    return word_boundaries
