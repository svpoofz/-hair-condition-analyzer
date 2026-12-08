import io
import os
import sys
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types
from PIL import Image, ImageOps

load_dotenv()
path = sys.argv[1] if len(sys.argv) > 1 else "test.jpg"
model = os.environ.get("GEMINI_MODEL", "")
print("1. Model:", model)
print("2. Photo:", path, "| exists:", os.path.exists(path))

# Shrink the photo first (big phone photos can be slow to send)
img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
img.thumbnail((1024, 1024))
buf = io.BytesIO()
img.save(buf, "JPEG", quality=85)
print("3. Photo prepared:", img.size, round(len(buf.getvalue()) / 1024), "KB")

client = genai.Client(
    api_key=os.environ["GEMINI_API_KEY"],
    http_options=types.HttpOptions(timeout=60000),  # give up after 60 seconds
)
print("4. Sending to Gemini... (waits up to 60 seconds)")
start = time.time()
try:
    r = client.models.generate_content(
        model=model,
        contents=[
            types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg"),
            "Describe the visible condition of the hair in this photo in two sentences.",
        ],
    )
    print(f"5. Reply received in {time.time() - start:.1f} seconds")
    print("RESULT:", r.text)
    if not r.text:
        print("The reply was empty. Details:", r.prompt_feedback)
except Exception as e:
    print(f"5. FAILED after {time.time() - start:.1f} seconds:", type(e).__name__, e)