import os
from dotenv import load_dotenv
from google import genai

load_dotenv()
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

print("Flash models available to your key:")
for m in client.models.list():
    name = m.name.replace("models/", "")
    if "flash" in name and "image" not in name and "tts" not in name:
        print(" -", name)

model = os.environ.get("GEMINI_MODEL", "")
if model and "PASTE" not in model:
    r = client.models.generate_content(model=model, contents="Reply with the single word: ready")
    print("Test reply from", model, "->", r.text)