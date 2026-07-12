import os
import uuid
import traceback
from flask import Flask, request, render_template, send_from_directory, jsonify

from utils.text_extract import extract_text
from utils.tts import generate_speech, VOICES
from utils.video_gen import build_video

app = Flask(__name__)

# Render's disk is ephemeral -- fine for this use case since we generate,
# serve, and don't need the file to persist across restarts.
UPLOAD_DIR = "/tmp/uploads"
OUTPUT_DIR = "/tmp/output"
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

MAX_CHARS = 3000  # keep free-tier CPU render times reasonable (~2-3 min of speech)


@app.route("/")
def index():
    return render_template("index.html", voices=VOICES)


@app.route("/extract-text", methods=["POST"])
def extract_text_route():
    """Used by the frontend to pull text out of an uploaded doc before generation."""
    if "document" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400

    file = request.files["document"]
    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in (".pdf", ".docx", ".txt"):
        return jsonify({"error": "Only .pdf, .docx, and .txt files are supported"}), 400

    job_id = uuid.uuid4().hex
    path = os.path.join(UPLOAD_DIR, f"{job_id}{ext}")
    file.save(path)

    try:
        text = extract_text(path)
        return jsonify({"text": text})
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        os.remove(path)


@app.route("/generate", methods=["POST"])
def generate():
    script = (request.form.get("script") or "").strip()
    voice_key = request.form.get("voice", "female_us")
    rate = request.form.get("rate", "+0%")

    if not script:
        return jsonify({"error": "Script text is empty"}), 400

    warning = None
    if len(script) > MAX_CHARS:
        original_len = len(script)
        script = script[:MAX_CHARS].rsplit(" ", 1)[0]  # trim at a word boundary
        warning = f"Script was {original_len} chars; trimmed to {len(script)} to keep render time reasonable on the free tier."

    job_id = uuid.uuid4().hex
    audio_path = os.path.join(OUTPUT_DIR, f"{job_id}.mp3")
    video_path = os.path.join(OUTPUT_DIR, f"{job_id}.mp4")

    try:
        word_boundaries = generate_speech(script, audio_path, voice_key=voice_key, rate=rate)
        if not word_boundaries:
            return jsonify({"error": "TTS produced no audio/timing data. Try again."}), 500

        build_video(audio_path, word_boundaries, video_path)

        response = {"video_url": f"/download/{job_id}.mp4"}
        if warning:
            response["warning"] = warning
        return jsonify(response)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500
    finally:
        if os.path.exists(audio_path):
            os.remove(audio_path)


@app.route("/download/<filename>")
def download(filename):
    return send_from_directory(OUTPUT_DIR, filename, as_attachment=False)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
