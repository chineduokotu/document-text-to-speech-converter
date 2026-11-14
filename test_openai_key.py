"""
Quick test script to verify your OpenAI API key and quota status.
"""

import os
from dotenv import load_dotenv

# Load key from .env file
load_dotenv()

api_key = os.getenv("OPENAI_API_KEY")

if not api_key or "your_openai_api_key_here" in api_key:
    print("\n❌ No valid API key found.")
    print("👉 Please open the .env file and paste your key in: OPENAI_API_KEY=sk-...\n")
    exit(1)

print("\n🔍 Checking OpenAI API key...")

try:
    from openai import OpenAI
    client = OpenAI(api_key=api_key)

    # 1. Test basic connectivity & authentication
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": "Respond with the word 'OK' only."}],
        max_tokens=5
    )

    print("✅ Authentication successful! The key is valid and active.")
    print(f"🤖 Model Response: {response.choices[0].message.content.strip()}")

    # 2. Test TTS availability
    print("\n🔊 Testing OpenAI TTS endpoint...")
    tts_response = client.audio.speech.create(
        model="tts-1",
        voice="alloy",
        input="API key test successful."
    )
    print("✅ OpenAI Text-to-Speech is ready to use!\n")

except Exception as e:
    err_str = str(e)
    print(f"\n❌ Key validation failed:")
    if "Incorrect API key" in err_str or "invalid_api_key" in err_str:
        print("   Reason: The API key entered is incorrect or does not exist.")
    elif "insufficient_quota" in err_str or "quota" in err_str.lower():
        print("   Reason: You have exceeded your OpenAI account quota or need to add billing credits.")
    else:
        print(f"   Error details: {err_str}")
    print()

