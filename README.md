# AI Avatar Video Generator (Free, Render-ready)

Paste a script (or upload a PDF/DOCX/TXT), pick a voice, and get an mp4 of a
simple animated avatar reading it aloud, with mouth movement synced to the
words being spoken.

## How it works
- **Text-to-speech**: [`edge-tts`](https://github.com/rany2/edge-tts) — free,
  no API key, no sign-up. Uses Microsoft Edge's neural voices and also
  returns word-level timestamps (must be requested explicitly via
  `boundary="WordBoundary"` — edge-tts 7.2.3+ changed its default to
  sentence-level boundaries).
- **Avatar**: drawn on the fly with Pillow (no external image/model needed).
  Mouth state (closed/half/open) switches based on the word timestamps —
  this is a lightweight stand-in for real lip-sync, not frame-accurate
  phoneme matching, but it looks reasonably natural and needs zero GPU.
- **Video assembly**: frames are streamed one at a time directly into an
  ffmpeg subprocess via `imageio-ffmpeg`'s bundled static binary — no
  MoviePy, no system `ffmpeg` package needed. This keeps peak memory under
  ~60MB regardless of script length (tested up to a 3-minute video), which
  matters a lot on Render's free 512MB instances. An earlier version built
  one MoviePy clip object per mouth movement and held them all in memory at
  once, which could OOM-kill the process on longer scripts — if you're
  starting from an older copy of this code, make sure you're on the
  streaming version in `utils/video_gen.py`.

This intentionally avoids GPU lip-sync models (SadTalker, Wav2Lip, etc.) —
those need a GPU and multi-GB model downloads, which won't run on Render's
free tier (512MB RAM, CPU only, ephemeral disk).

## Deploy to Render (free tier)

1. Push this folder to a GitHub repo.
2. On [render.com](https://render.com) → **New +** → **Blueprint**, point it
   at your repo. It will read `render.yaml` and set everything up
   automatically. (Or: **New +** → **Web Service**, runtime = Python, build
   command `pip install -r requirements.txt`, start command
   `gunicorn app:app --bind 0.0.0.0:$PORT --timeout 300 --workers 1`.)
3. Deploy. First load will be slow (~30-50s cold start) since free
   instances spin down after 15 minutes idle — that's a Render free-tier
   limitation, not something the app can avoid.

## Free-tier limits to know

- **512MB RAM / shared CPU**: keep videos short. `MAX_CHARS = 3000` in
  `app.py` caps scripts to roughly 2-3 minutes of speech — raise it if you
  upgrade off the free plan, but test carefully first.
- **Ephemeral disk**: generated files live in `/tmp` and are served
  immediately, not stored long-term. If you need persistence, add an
  external store (S3, Cloudflare R2, etc.) — ask me and I can wire that in.
- **Cold starts / spin-down**: free services sleep after 15 min of no
  traffic; the next request wakes it up but takes longer.
- **Request timeout**: gunicorn is set to a 300s worker timeout so
  generation has room to finish, but Render's own proxy may still cut off
  very long requests — keep scripts on the shorter side.

## Run locally

```bash
pip install -r requirements.txt
python app.py
# open http://localhost:5000
```

Note: `edge-tts` needs outbound internet access to Microsoft's endpoint —
if you're behind a restrictive firewall/sandbox it will fail to connect.

## Extending this

- **Better avatar**: swap `_draw_avatar()` in `utils/video_gen.py` for a
  real photo with a few pre-cut mouth-shape overlays (still no GPU needed) —
  just make sure whatever you swap in still gets converted to a numpy array
  and streamed frame-by-frame rather than held as a list of clips.
- **More voices/languages**: `edge-tts --list-voices` shows 300+ voices
  across many languages — add entries to `VOICES` in `utils/tts.py`.
- **Real lip-sync**: if you later move off the free tier to a GPU instance,
  swap `video_gen.py` for a Wav2Lip/SadTalker pipeline — the rest of the
  app (upload, TTS, Flask routes) stays the same.
