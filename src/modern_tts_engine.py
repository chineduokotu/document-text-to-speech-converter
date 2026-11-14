"""
Modern Multi-Tier Text-to-Speech Engine with 2-Tier Resilient Fallback.

Fallback Hierarchy:
Tier 1: ElevenLabs API (Ultra-realistic, human-grade voice cloning)
Tier 2 (Fallback 1): Microsoft Edge Neural TTS (Natural human voices, completely free, unlimited quota)
Tier 3 (Fallback 2): Google TTS / pyttsx3 (System default voices)
"""

import asyncio
import os
from pathlib import Path
from typing import Any, Dict, List, Optional
import tempfile


class ModernTTSEngine:
    """Unified multi-tier TTS adapter with automatic fallback chain."""

    # Curated natural Microsoft Edge Neural voices (Free & Unlimited)
    EDGE_VOICES = [
        {"id": "en-US-GuyNeural", "name": "Guy - Natural & Conversational (Microsoft Neural)", "gender": "Male"},
        {"id": "en-US-JennyNeural", "name": "Jenny - Expressive & Friendly (Microsoft Neural)", "gender": "Female"},
        {"id": "en-US-AriaNeural", "name": "Aria - Professional & Warm (Microsoft Neural)", "gender": "Female"},
        {"id": "en-US-ChristopherNeural", "name": "Christopher - Authoritative Audiobook (Microsoft Neural)", "gender": "Male"},
        {"id": "en-GB-RyanNeural", "name": "Ryan - British Sophisticated (Microsoft Neural)", "gender": "Male"},
        {"id": "en-GB-SoniaNeural", "name": "Sonia - British Engaging (Microsoft Neural)", "gender": "Female"},
        {"id": "en-AU-WilliamNeural", "name": "William - Australian Natural (Microsoft Neural)", "gender": "Male"},
    ]

    def __init__(
        self,
        provider: str = "auto",
        openai_api_key: Optional[str] = None,
        elevenlabs_api_key: Optional[str] = None,
    ):
        self.openai_key = openai_api_key or os.getenv("OPENAI_API_KEY")
        self.elevenlabs_key = elevenlabs_api_key or os.getenv("ELEVENLABS_API_KEY")

        if provider == "auto":
            if self.elevenlabs_key:
                self.provider = "elevenlabs"
            else:
                self.provider = "edge"
        else:
            self.provider = provider.lower()

        self._init_clients()

    def _init_clients(self):
        self.openai_client = None
        self.elevenlabs_client = None

        if self.elevenlabs_key:
            try:
                from elevenlabs.client import ElevenLabs
                self.elevenlabs_client = ElevenLabs(api_key=self.elevenlabs_key)
            except Exception:
                pass

        if self.openai_key:
            try:
                from openai import OpenAI
                self.openai_client = OpenAI(api_key=self.openai_key)
            except Exception:
                pass

    def get_available_voices(self) -> List[Dict[str, str]]:
        """Returns standard voices across supported engines with ElevenLabs and Microsoft Edge."""
        voices_out: List[Dict[str, str]] = []

        # 1. ElevenLabs Voices (if key available)
        if self.elevenlabs_client:
            try:
                voices = self.elevenlabs_client.voices.get_all()
                premade_voices = [v for v in voices.voices if v.category == "premade"]
                voice_list = premade_voices if premade_voices else voices.voices
                for v in voice_list[:20]:
                    voices_out.append({
                        "id": v.voice_id,
                        "name": f"{v.name} (ElevenLabs)",
                        "provider": "elevenlabs"
                    })
            except Exception:
                pass

        # 2. Microsoft Edge Neural Voices (Always available, 100% Free & Unlimited)
        for ev in self.EDGE_VOICES:
            voices_out.append({
                "id": ev["id"],
                "name": ev["name"],
                "provider": "edge"
            })

        # 3. Default fallback option
        voices_out.append({
            "id": "en",
            "name": "Standard Default (Google TTS)",
            "provider": "gtts"
        })

        return voices_out

    def _synthesize_edge_sync(self, text: str, output_file: str | Path, voice: str, speed: float = 1.0):
        """Helper to run edge_tts asynchronous synthesis inside synchronous call."""
        import edge_tts

        # Map speed float to edge-tts rate format (e.g. "+10%", "-5%")
        rate_percent = int((speed - 1.0) * 100)
        rate_str = f"+{rate_percent}%" if rate_percent >= 0 else f"{rate_percent}%"

        async def _run():
            communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate_str)
            await communicate.save(str(output_file))

        try:
            # Handle event loop if already running or create new
            asyncio.run(_run())
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            loop.run_until_complete(_run())
            loop.close()

    def synthesize(
        self,
        text: str,
        output_file: str | Path,
        voice: Optional[str] = None,
        speed: float = 1.0,
    ) -> Path:
        """
        Synthesizes speech with a strict 2-tier fallback hierarchy:
        Tier 1: ElevenLabs
        Tier 2 (Fallback 1): Microsoft Edge Neural TTS
        Tier 3 (Fallback 2): Google TTS / pyttsx3
        """
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        if not text.strip():
            raise ValueError("Cannot synthesize empty text.")

        # ==============================================================
        # TIER 1: ElevenLabs API
        # ==============================================================
        # If user picked an elevenlabs voice or default provider is elevenlabs
        is_explicit_edge = voice and ("Neural" in voice or "edge" in voice.lower())
        if self.elevenlabs_client and not is_explicit_edge:
            try:
                voice_id = voice if voice and len(voice) > 10 else "nPczCjzI2devNBz1zQrb"
                audio_stream = self.elevenlabs_client.text_to_speech.convert(
                    text=text,
                    voice_id=voice_id,
                    model_id="eleven_multilingual_v2",
                )
                with open(output_path, "wb") as f:
                    for chunk in audio_stream:
                        f.write(chunk)
                print(f"[TTS] Successfully generated with ElevenLabs ({voice_id})")
                return output_path
            except Exception as e:
                print(f"⚠️ [TTS Tier 1] ElevenLabs failed ({e}).\n👉 Falling back to Tier 2: Microsoft Edge Neural TTS...")

        # ==============================================================
        # TIER 2 (Fallback 1): Microsoft Edge Neural TTS (Free, Unlimited)
        # ==============================================================
        try:
            # Pick requested edge voice or sensible default male/female
            edge_voice = voice if voice and "Neural" in voice else "en-US-GuyNeural"
            self._synthesize_edge_sync(text, output_path, voice=edge_voice, speed=speed)
            print(f"✅ [TTS Tier 2] Successfully generated with Microsoft Edge Neural ({edge_voice})")
            return output_path
        except Exception as e:
            print(f"⚠️ [TTS Tier 2] Microsoft Edge TTS failed ({e}).\n👉 Falling back to Tier 3: Standard Google TTS...")

        # ==============================================================
        # TIER 3 (Fallback 2): Google TTS (Free cloud standard)
        # ==============================================================
        try:
            from gtts import gTTS
            tts = gTTS(text=text, lang="en", slow=(speed < 0.9))
            tts.save(str(output_path))
            print("✅ [TTS Tier 3] Generated with Google TTS default voice")
            return output_path
        except Exception as e:
            print(f"⚠️ [TTS Tier 3] Google TTS failed ({e}). Falling back to pyttsx3 offline...")

        # Last resort: pyttsx3 offline system
        import pyttsx3
        engine = pyttsx3.init()
        engine.setProperty("rate", int(200 * speed))
        engine.save_to_file(text, str(output_path))
        engine.runAndWait()
        return output_path
