"""Gemini image analysis and cached few-shot reference loading."""
import io
import os
from pathlib import Path

from dotenv import load_dotenv
from PIL import Image, ImageOps
from google import genai
from google.genai import types

load_dotenv()

CLASSES = ["Healthy", "Damaged", "Chemically Treated"]
RECOMMENDATIONS = {
    "Healthy": "Hair looks healthy. Most services are suitable.",
    "Damaged": "Signs of damage. Suggest a treatment first, and use caution with rebond or bleach.",
    "Chemically Treated": "Looks previously treated. Do a strand test before any new chemical service.",
}
SYSTEM_PROMPT = """You are a visual hair-condition screening assistant for a salon. You receive ONE close-up photo of hair to analyze (it may be preceded by labeled reference examples). Classify the VISIBLE condition of the new photo into exactly one class:
- Healthy: smooth, even or shiny surface, little frizz or breakage, no visible split ends, no clear signs of chemical processing.
- Damaged: dry, rough, frizzy or dull; visible split ends, breakage or uneven texture, where chemical processing is not the clearest feature.
- Chemically Treated: clear visible signs of bleach, color or rebond/straightening, such as unnatural or uniform color, a color break or regrowth line, or very uniform chemical-looking straightness. If hair is both treated and damaged, answer Chemically Treated only when the processing evidence is clear; otherwise answer Damaged.
Rules: Judge only what is visible. Do not guess the person's gender, age, ethnicity, or identity. Hair length and style (short cuts, fades, long hair, curls, coils) must not change your standard: judge condition, not style. Be careful with dark hair where color treatment is hard to see, with wet hair or gel, wax or oil that can look rough or shiny, and with filters, blur, or strong lighting; when you cannot judge reliably, give a lower confidence and say why in notes. confidence is an integer from 0 to 100 for how sure you are; use values above 90 only when the evidence is unmistakable. If the new photo does not clearly show hair (for example a face, hand, object, screenshot, or only scalp), set hair_visible to false, condition to null, and confidence to 0. recommendation: one short sentence for the hairdresser naming suitable services and any caution (for example conditioning treatment or trim for damaged hair, strand test before any chemical service). notes: one short sentence on what you saw and any caveat. Respond only with the JSON object."""
REFERENCE_NOTE = "Reference examples labeled by a hairdresser. They show what each class can look like. They do not limit the classes, and you must not copy them: judge only the visible condition of the NEW photo."
FEWSHOT_DIR = Path(__file__).resolve().parent / "fewshot"

_examples = None


def _jpeg_bytes(image_bytes, longest_side):
    with Image.open(io.BytesIO(image_bytes)) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        image.thumbnail((longest_side, longest_side))
        output = io.BytesIO()
        image.save(output, format="JPEG", quality=85)
        return output.getvalue()


def _load_examples():
    global _examples
    if _examples is None:
        _examples = []
        if FEWSHOT_DIR.is_dir():
            for label in CLASSES:
                folder = FEWSHOT_DIR / label
                if not folder.is_dir():
                    continue
                files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"})
                for path in files[:2]:
                    try:
                        _examples.append((label, _jpeg_bytes(path.read_bytes(), 512)))
                    except Exception:
                        continue
    return _examples


def get_fewshot_count():
    enabled = os.getenv("USE_FEWSHOT", "1").strip().lower() not in {"0", "false", "no", "off"}
    return len(_load_examples()) if enabled else 0


def _friendly_error(error):
    status = getattr(error, "status_code", None) or getattr(error, "code", None)
    message = str(error).lower()
    if status == 429 or "429" in message or "quota" in message or "rate limit" in message:
        return "The AI service is busy or the free quota is used up. Wait a minute and try again."
    return "AI service unavailable. Check your internet connection and API key."


def analyze_image_bytes(image_bytes, use_fewshot=None):
    key = os.getenv("GEMINI_API_KEY", "")
    model = os.getenv("GEMINI_MODEL", "")
    if not key or not model or "PASTE" in key.upper() or "PASTE" in model.upper():
        raise RuntimeError("Set GEMINI_API_KEY and GEMINI_MODEL in .env to use hair analysis.")
    enabled = (os.getenv("USE_FEWSHOT", "1").strip().lower() not in {"0", "false", "no", "off"}) if use_fewshot is None else use_fewshot
    photo = _jpeg_bytes(image_bytes, 1024)
    contents = []
    examples = _load_examples() if enabled else []
    if examples:
        contents.append(REFERENCE_NOTE)
        for label, example in examples:
            contents.extend([f"Example of {label} hair:", types.Part.from_bytes(data=example, mime_type="image/jpeg")])
        contents.append("Now analyze this NEW photo:")
    contents.append(types.Part.from_bytes(data=photo, mime_type="image/jpeg"))
    schema = {
        "type": "OBJECT",
        "properties": {
            "hair_visible": {"type": "BOOLEAN"},
            "condition": {"type": "STRING", "enum": CLASSES, "nullable": True},
            "confidence": {"type": "INTEGER", "minimum": 0, "maximum": 100},
            "recommendation": {"type": "STRING"},
            "notes": {"type": "STRING"},
        },
        "required": ["hair_visible", "condition", "confidence", "recommendation", "notes"],
    }
    client = genai.Client(api_key=key)
    config = types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT, temperature=0, response_mime_type="application/json", response_schema=schema)
    for attempt in range(2):
        try:
            response = client.models.generate_content(model=model, contents=contents, config=config)
            result = response.parsed
            if result is None:
                import json
                result = json.loads(response.text)
            if hasattr(result, "model_dump"):
                result = result.model_dump()
            if not isinstance(result, dict):
                raise ValueError("Invalid response")
            visible = bool(result["hair_visible"])
            condition = result.get("condition")
            if visible and condition not in CLASSES:
                raise ValueError("Invalid condition")
            if not visible:
                condition = None
            confidence = max(0, min(100, int(result["confidence"])))
            recommendation = str(result.get("recommendation", "")).strip() or RECOMMENDATIONS.get(condition, "")
            return {"hair_visible": visible, "condition": condition, "confidence": confidence,
                    "recommendation": recommendation, "notes": str(result["notes"])}
        except (ValueError, KeyError, TypeError):
            if attempt == 1:
                raise RuntimeError("The AI returned an unreadable result. Please try again.")
        except Exception as error:
            raise RuntimeError(_friendly_error(error)) from None
