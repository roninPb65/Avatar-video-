"""
Build a talking-avatar video from an audio file + word-boundary timings.

No GPU / ML lip-sync model needed: we procedurally draw a simple avatar
face with Pillow in 3 mouth states (closed / half / open) and switch
between them in sync with word timing data from the TTS engine. This is
lightweight enough to run on Render's free CPU-only tier.
"""
import os
from PIL import Image, ImageDraw
from moviepy import AudioFileClip, ImageClip, concatenate_videoclips

WIDTH, HEIGHT = 640, 480
FPS = 12  # low fps keeps encoding cheap on a free-tier CPU


def _draw_avatar(mouth_state: str, skin=(240, 200, 170), bg=(30, 34, 45)) -> Image.Image:
    """mouth_state: 'closed' | 'half' | 'open'"""
    img = Image.new("RGB", (WIDTH, HEIGHT), bg)
    draw = ImageDraw.Draw(img)

    cx, cy = WIDTH // 2, HEIGHT // 2 - 20

    # Head
    draw.ellipse([cx - 110, cy - 130, cx + 110, cy + 130], fill=skin)
    # Ears
    draw.ellipse([cx - 125, cy - 20, cx - 100, cy + 20], fill=skin)
    draw.ellipse([cx + 100, cy - 20, cx + 125, cy + 20], fill=skin)
    # Hair
    draw.pieslice([cx - 115, cy - 140, cx + 115, cy + 60], 180, 360, fill=(60, 45, 40))
    # Eyes
    draw.ellipse([cx - 55, cy - 20, cx - 25, cy + 5], fill=(255, 255, 255))
    draw.ellipse([cx + 25, cy - 20, cx + 55, cy + 5], fill=(255, 255, 255))
    draw.ellipse([cx - 45, cy - 12, cx - 33, cy + 0], fill=(40, 30, 25))
    draw.ellipse([cx + 33, cy - 12, cx + 45, cy + 0], fill=(40, 30, 25))
    # Eyebrows
    draw.line([cx - 58, cy - 28, cx - 22, cy - 32], fill=(60, 45, 40), width=4)
    draw.line([cx + 22, cy - 32, cx + 58, cy - 28], fill=(60, 45, 40), width=4)
    # Nose
    draw.line([cx, cy - 5, cx - 8, cy + 25], fill=(200, 160, 130), width=3)

    # Mouth (this is what animates)
    if mouth_state == "closed":
        draw.line([cx - 28, cy + 55, cx + 28, cy + 55], fill=(150, 60, 60), width=5)
    elif mouth_state == "half":
        draw.ellipse([cx - 26, cy + 45, cx + 26, cy + 68], fill=(120, 40, 45))
        draw.ellipse([cx - 18, cy + 50, cx + 18, cy + 62], fill=(90, 20, 30))
    else:  # open
        draw.ellipse([cx - 32, cy + 42, cx + 32, cy + 82], fill=(110, 30, 35))
        draw.ellipse([cx - 20, cy + 50, cx + 20, cy + 72], fill=(60, 10, 15))
        draw.ellipse([cx - 24, cy + 42, cx + 24, cy + 50], fill=(250, 250, 250))  # teeth

    return img


def _generate_frame_cache(cache_dir):
    os.makedirs(cache_dir, exist_ok=True)
    paths = {}
    for state in ("closed", "half", "open"):
        p = os.path.join(cache_dir, f"{state}.png")
        _draw_avatar(state).save(p)
        paths[state] = p
    return paths


def _mouth_schedule(word_boundaries, total_duration, fps=FPS):
    """
    Returns a list of (mouth_state, duration) tuples covering the whole clip,
    alternating open/closed roughly per word, with brief closures between words.
    """
    schedule = []
    cursor = 0.0

    for i, wb in enumerate(word_boundaries):
        start, dur = wb["start"], wb["duration"]
        # silence gap before this word
        if start > cursor:
            schedule.append(("closed", start - cursor))
        # talk during the word: alternate open/half quickly for a natural flicker
        n_flaps = max(1, int(dur * fps / 3))
        flap_dur = dur / n_flaps
        for j in range(n_flaps):
            state = "open" if j % 2 == 0 else "half"
            schedule.append((state, flap_dur))
        cursor = start + dur

    if total_duration > cursor:
        schedule.append(("closed", total_duration - cursor))

    return schedule


def build_video(audio_path: str, word_boundaries: list, out_path: str, cache_dir: str = "/tmp/avatar_frames"):
    audio = AudioFileClip(audio_path)
    total_duration = audio.duration

    frame_paths = _generate_frame_cache(cache_dir)
    schedule = _mouth_schedule(word_boundaries, total_duration)

    clips = []
    for state, dur in schedule:
        if dur <= 0:
            continue
        clips.append(ImageClip(frame_paths[state]).with_duration(dur))

    video = concatenate_videoclips(clips, method="chain")
    video = video.with_audio(audio)
    video.write_videofile(
        out_path,
        fps=FPS,
        codec="libx264",
        audio_codec="aac",
        preset="ultrafast",  # cheapest CPU encode, important for free-tier
        threads=2,
        logger=None,
    )

    audio.close()
    video.close()
    return out_path
