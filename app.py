"""Small localhost Flask app for salon hair screening."""
import json
import os
import shutil
import tempfile
import threading
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import HTTPException
from PIL import Image, UnidentifiedImageError

import analyzer

load_dotenv()
ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
SCANS_FILE = DATA_DIR / "scans.json"
LOCK = threading.Lock()
MAX_BYTES = 8 * 1024 * 1024
CLASSES = ["Healthy", "Damaged", "Chemically Treated"]
RECOMMENDATIONS = {
    "Healthy": "Hair looks healthy. Most services are suitable.",
    "Damaged": "Signs of damage. Suggest a treatment first, and use caution with rebond or bleach.",
    "Chemically Treated": "Looks previously treated. Do a strand test before any new chemical service.",
}
NOT_HAIR = "This doesn't look like hair. Please upload or capture a clear, close-up photo of the hair (mid-length and ends, good light, no faces or other objects)."
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_BYTES


def _configured():
    key, model = os.getenv("GEMINI_API_KEY", ""), os.getenv("GEMINI_MODEL", "")
    return bool(key and model and "PASTE" not in key.upper() and "PASTE" not in model.upper())


def _ensure_store():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not SCANS_FILE.exists():
        SCANS_FILE.write_text("[]", encoding="utf-8")


_ensure_store()


def _read_scans():
    _ensure_store()
    try:
        data = json.loads(SCANS_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError("Scan log must be a list")
        return data
    except (json.JSONDecodeError, ValueError):
        backup = DATA_DIR / "scans.corrupt.json"
        shutil.copy2(SCANS_FILE, backup)
        _atomic_write([])
        return []


def _atomic_write(records):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix="scans-", suffix=".tmp", dir=DATA_DIR)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(records, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, SCANS_FILE)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


@app.errorhandler(413)
def too_large(_error):
    return jsonify(error="File is too large. Choose an image under 8 MB."), 413


@app.errorhandler(Exception)
def unexpected_error(error):
    if isinstance(error, HTTPException):
        return jsonify(error=error.description), error.code
    app.logger.error("Request failed: %s", type(error).__name__)
    return jsonify(error="The server could not complete that request. Please try again."), 500


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/api/health")
def health():
    ready = _configured()
    return jsonify(ok=ready, model=os.getenv("GEMINI_MODEL", ""),
                   message="AI is ready." if ready else "Set GEMINI_API_KEY and GEMINI_MODEL in .env to enable analysis.",
                   fewshot_examples=analyzer.get_fewshot_count())


@app.post("/api/analyze")
def analyze():
    if not _configured():
        return jsonify(error="Set GEMINI_API_KEY and GEMINI_MODEL in .env to enable analysis."), 503
    photo = request.files.get("photo")
    if photo is None:
        return jsonify(error="Choose a photo first."), 400
    raw = photo.read()
    if not raw:
        return jsonify(error="The selected file is empty."), 400
    if len(raw) > MAX_BYTES:
        return jsonify(error="File is too large. Choose an image under 8 MB."), 413
    try:
        with Image.open(__import__("io").BytesIO(raw)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP"}:
                return jsonify(error="Unsupported file. Choose a JPEG, PNG, or WebP image."), 415
            image.verify()
    except (UnidentifiedImageError, OSError, ValueError):
        return jsonify(error="The selected file is not a valid JPEG, PNG, or WebP image."), 400
    try:
        result = analyzer.analyze_image_bytes(raw)
    except Exception as error:
        return jsonify(error=str(error)), 503
    if not result.get("hair_visible"):
        return jsonify(error=NOT_HAIR), 422
    return jsonify(result)


@app.post("/api/scans")
def save_scan():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Request body must be JSON."), 400
    label = body.get("client_label", "")
    source, role = body.get("source"), body.get("role")
    ai, final = body.get("ai"), body.get("final_condition")
    reason = body.get("override_reason")
    if not isinstance(label, str) or len(label) > 40:
        return jsonify(error="Client label must be 40 characters or fewer."), 400
    if source not in {"upload", "camera"} or role not in {"Salon Owner", "Hairdresser"}:
        return jsonify(error="Choose a valid source and role."), 400
    if body.get("consent") is not True:
        return jsonify(error="Client consent is required before saving."), 400
    if not isinstance(ai, dict) or ai.get("condition") not in CLASSES:
        return jsonify(error="The AI result is invalid."), 400
    try:
        confidence = int(ai.get("confidence"))
    except (TypeError, ValueError):
        return jsonify(error="The AI confidence is invalid."), 400
    if not 0 <= confidence <= 100 or final not in CLASSES:
        return jsonify(error="Choose a valid final condition and confidence."), 400
    overridden = final != ai["condition"]
    if overridden and (not isinstance(reason, str) or len(reason.strip()) < 3):
        return jsonify(error="Give a reason of at least 3 characters for the override."), 400
    with LOCK:
        records = _read_scans()
        record = {
            "id": f"SC-{(max([int(r['id'][3:]) for r in records if isinstance(r, dict) and isinstance(r.get('id'), str) and r['id'].startswith('SC-') and r['id'][3:].isdigit()] or [0]) + 1):04d}",
            "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
            "client_label": label.strip(), "source": source, "role": role,
            "ai": {"condition": ai["condition"], "confidence": confidence,
                   "recommendation": str(ai.get("recommendation", "")), "notes": str(ai.get("notes", ""))},
            "final_condition": final, "overridden": overridden,
            "override_reason": reason.strip() if overridden else None,
            "final_recommendation": RECOMMENDATIONS[final],
        }
        records = (records + [record])[-500:]
        _atomic_write(records)
    return jsonify(record), 201


@app.get("/api/scans")
def list_scans():
    try:
        limit = min(500, max(1, int(request.args.get("limit", "5"))))
    except ValueError:
        return jsonify(error="Limit must be a number."), 400
    with LOCK:
        records = _read_scans()
    return jsonify(list(reversed(records[-limit:])))


@app.delete("/api/scans")
def clear_scans():
    with LOCK:
        _read_scans()
        _atomic_write([])
    return jsonify(message="Scan log cleared.")


if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "5000")), debug=False)
