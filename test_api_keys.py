"""
Unified API Key Checker for Google Gemini & ElevenLabs.
"""

import os
from dotenv import load_dotenv

load_dotenv()

gemini_key = os.getenv("GEMINI_API_KEY")
elevenlabs_key = os.getenv("ELEVENLABS_API_KEY")

print("=" * 60)
print("🔑 API KEY & SERVICE VERIFICATION")
print("=" * 60)

# 1. Test Google Gemini (Free AI Study Companion & Diagram Vision)
print("\n[1/2] Testing Google Gemini API...")
if not gemini_key or "your_gemini_api_key_here" in gemini_key:
    print("⚠️  GEMINI_API_KEY is not set.")
    print("👉 Get a free key at: https://aistudio.google.com/ and paste it into .env")
else:
    try:
        from google import genai
        client = genai.Client(api_key=gemini_key)
        # Test using the recommended flash-lite model
        model_name = "gemini-3.5-flash-lite"
        try:
            res = client.models.generate_content(
                model=model_name,
                contents="Say 'Gemini OK' only."
            )
        except Exception:
            model_name = "gemini-3.8-flash"
            res = client.models.generate_content(
                model=model_name,
                contents="Say 'Gemini OK' only."
            )
        print("✅ Google Gemini is connected and ready!")
        print(f"🤖 Response: {res.text.strip()}")
    except Exception as e:
        print(f"❌ Gemini validation failed: {e}")

# 2. Test ElevenLabs (Ultra-Realistic Voices)
print("\n[2/2] Testing ElevenLabs API...")
if not elevenlabs_key or "your_elevenlabs_api_key_here" in elevenlabs_key:
    print("⚠️  ELEVENLABS_API_KEY is not set.")
    print("👉 Get a free key (10,000 free chars/mo) at: https://elevenlabs.io/ and paste it into .env")
    print("   (The app will automatically use Google TTS as free fallback voice)")
else:
    try:
        from elevenlabs.client import ElevenLabs
        client = ElevenLabs(api_key=elevenlabs_key)
        voices = client.voices.get_all()
        voice_count = len(voices.voices) if hasattr(voices, 'voices') else 0
        print(f"✅ ElevenLabs is connected! Found {voice_count} voices.")
    except Exception as e:
        print(f"❌ ElevenLabs validation failed: {e}")

print("\n" + "=" * 60)

