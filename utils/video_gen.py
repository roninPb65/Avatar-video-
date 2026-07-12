"""
Build a talking-avatar video from an audio file + word-boundary timings.

No GPU / ML lip-sync model needed: we procedurally draw a simple avatar
face with Pillow in 3 mouth states (closed / half / open) and switch
between them in sync with word timing data from the TTS engine.

IMPORTANT (memory): this streams frames one at a time straight into an
ffmpeg subprocess via imageio-ffmpeg, instead of building a MoviePy
clip-per-mouth-flap list. On a long script that list could hold thousands
of tiny clip objects at once, which is enough to OOM-kill a 512MB Render
free instance. Streaming keeps memory flat regardless of script length.
"""
import os
import subprocess
import numpy as np
from PIL import Image, ImageDraw
import imageio_ffmpeg
from mutagen.mp3 import MP3

WIDTH, HEIGHT = 480, 352  # multiples of 16 avoid ffmpeg macro-block resizing; small = low memory/CPU
FPS = 10


def _draw_avatar(mouth_state: str, skin=(240, 200, 170), bg=(30, 34, 45)) -> Image.Image:
    """mouth_state: 'closed' | 'half' | 'open'"""
    img = Image.new("RGB", (WIDTH, HEIGHT), bg)
    draw = ImageDraw.Draw(img)

    cx, cy = WIDTH // 2, HEIGHT // 2 - 15

    draw.ellipse([cx - 85, cy - 100, cx + 85, cy + 100], fill=skin)
    draw.ellipse([cx - 96, cy - 15, cx - 78, cy + 15], fill=skin)
    draw.ellipse([cx + 78, cy - 15, cx + 96, cy + 15], fill=skin)
    draw.pieslice([cx - 88, cy - 108, cx + 88, cy + 45], 180, 360, fill=(60, 45, 40))
    draw.ellipse([cx - 42, cy - 15, cx - 19, cy + 4], fill=(255, 255, 255))
    draw.ellipse([cx + 19, cy - 15, cx + 42, cy + 4], fill=(255, 255, 255))
    draw.ellipse([cx - 34, cy - 9, cx - 25, cy], fill=(40, 30, 25))
    draw.ellipse([cx + 25, cy - 9, cx + 34, cy], fill=(40, 30, 25))
    draw.line([cx - 44, cy - 21, cx - 17, cy - 24], fill=(60, 45, 40), width=3)
    draw.line([cx + 17, cy - 24, cx + 44, cy - 21], fill=(60, 45, 40), width=3)
    draw.line([cx, cy - 4, cx - 6, cy + 19], fill=(200, 160, 130), width=3)

    if mouth_state == "closed":
        draw.line([cx - 21, cy + 42, cx + 21, cy + 42], fill=(150, 60, 60), width=4)
    elif mouth_state == "half":
        draw.ellipse([cx - 20, cy + 34, cx + 20, cy + 52], fill=(120, 40, 45))
        draw.ellipse([cx - 14, cy + 38, cx + 14, cy + 47], fill=(90, 20, 30))
    else:  # open
        draw.ellipse([cx - 24, cy + 32, cx + 24, cy + 62], fill=(110, 30, 35))
        draw.ellipse([cx - 15, cy + 38, cx + 15, cy + 55], fill=(60, 10, 15))
        draw.ellipse([cx - 18, cy + 32, cx + 18, cy + 38], fill=(250, 250, 250))

    return img


def _mouth_schedule(word_boundaries, total_duration):
    """Returns a list of (mouth_state, start, end) covering the whole clip."""
    schedule = []
    cursor = 0.0

    for wb in word_boundaries:
        start, dur = wb["start"], wb["duration"]
        if start > cursor:
            schedule.append(("closed", cursor, start))
        n_flaps = max(1, int(dur * FPS / 3))
        flap_dur = dur / n_flaps
        t = start
        for j in range(n_flaps):
            state = "open" if j % 2 == 0 else "half"
            schedule.append((state, t, t + flap_dur))
            t += flap_dur
        cursor = start + dur

    if total_duration > cursor:
        schedule.append(("closed", cursor, total_duration))

    return schedule


def _state_at(schedule, t):
    # Linear scan is fine here: schedule entries are short, called once per frame.
    for state, start, end in schedule:
        if start <= t < end:
            return state
    return "closed"


def build_video(audio_path: str, word_boundaries: list, out_path: str):
    duration = MP3(audio_path).info.length
    schedule = _mouth_schedule(word_boundaries, duration)

    # Pre-render the 3 possible frames once as numpy arrays -- reused for
    # every frame of the video instead of re-drawing or re-reading from disk.
    frame_arrays = {
        state: np.array(_draw_avatar(state)) for state in ("closed", "half", "open")
    }

    silent_video_path = out_path + ".noaudio.mp4"
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    writer = imageio_ffmpeg.write_frames(
        silent_video_path,
        (WIDTH, HEIGHT),
        fps=FPS,
        codec="libx264",
        quality=None,
        macro_block_size=None,
        ffmpeg_log_level="error",
        output_params=["-preset", "ultrafast", "-pix_fmt", "yuv420p"],
    )
    writer.send(None)  # prime the generator

    n_frames = max(1, int(duration * FPS))
    try:
        for i in range(n_frames):
            t = i / FPS
            state = _state_at(schedule, t)
            writer.send(frame_arrays[state])
    finally:
        writer.close()

    # Mux the original audio onto the silent video without re-encoding audio.
    cmd = [
        ffmpeg_exe, "-y",
        "-i", silent_video_path,
        "-i", audio_path,
        "-c:v", "copy",
        "-c:a", "aac",
        "-shortest",
        "-loglevel", "error",
        out_path,
    ]
    subprocess.run(cmd, check=True)
    os.remove(silent_video_path)

    return out_path
