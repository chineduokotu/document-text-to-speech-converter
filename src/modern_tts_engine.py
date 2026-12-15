"""Speech providers with explicit selection, chunking, and resilient fallbacks."""
import asyncio
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional


class ModernTTSEngine:
    EDGE_VOICES = [
        {"id": "en-US-GuyNeural", "name": "Guy - Natural & Conversational (Microsoft Neural)", "gender": "Male"},
        {"id": "en-US-JennyNeural", "name": "Jenny - Expressive & Friendly (Microsoft Neural)", "gender": "Female"},
        {"id": "en-US-AriaNeural", "name": "Aria - Professional & Warm (Microsoft Neural)", "gender": "Female"},
        {"id": "en-US-ChristopherNeural", "name": "Christopher - Authoritative Audiobook (Microsoft Neural)", "gender": "Male"},
        {"id": "en-GB-RyanNeural", "name": "Ryan - British Sophisticated (Microsoft Neural)", "gender": "Male"},
        {"id": "en-GB-SoniaNeural", "name": "Sonia - British Engaging (Microsoft Neural)", "gender": "Female"},
        {"id": "en-AU-WilliamNeural", "name": "William - Australian Natural (Microsoft Neural)", "gender": "Male"},
    ]

    PROVIDERS = {"auto", "elevenlabs", "edge", "gtts", "pyttsx3"}

    def __init__(self, provider="auto", openai_api_key=None, elevenlabs_api_key=None):
        provider = (provider or "auto").lower()
        if provider not in self.PROVIDERS:
            raise ValueError("Unsupported speech provider")
        self.requested_provider = provider
        self.elevenlabs_key = elevenlabs_api_key or os.getenv("ELEVENLABS_API_KEY")
        self.provider = ("elevenlabs" if self.elevenlabs_key else "edge") if provider == "auto" else provider
        self.elevenlabs_client = None
        self.last_provider = None
        self.last_voice = None
        if self.elevenlabs_key:
            try:
                from elevenlabs.client import ElevenLabs
                self.elevenlabs_client = ElevenLabs(api_key=self.elevenlabs_key, timeout=60)
            except Exception:
                pass

    def get_available_voices(self):
        voices = []
        if self.elevenlabs_client:
            try:
                result = self.elevenlabs_client.voices.get_all()
                for voice in result.voices[:20]:
                    voices.append({"id": voice.voice_id, "name": f"{voice.name} (ElevenLabs)", "provider": "elevenlabs"})
            except Exception:
                pass
        voices.extend({"id": v["id"], "name": v["name"], "provider": "edge"} for v in self.EDGE_VOICES)
        voices.append({"id": "en", "name": "Standard English (Google TTS)", "provider": "gtts"})
        voices.append({"id": "default", "name": "System Voice (Offline)", "provider": "pyttsx3"})
        return voices

    @staticmethod
    def split_text(text, limit=3000):
        chunks = []
        remaining = text.strip()
        while len(remaining) > limit:
            cut = max(remaining.rfind(". ", 0, limit) + 2, remaining.rfind("\n", 0, limit) + 1)
            if cut < limit // 2:
                cut = remaining.rfind(" ", 0, limit)
            if cut <= 0:
                cut = limit
            chunks.append(remaining[:cut].strip())
            remaining = remaining[cut:].strip()
        if remaining:
            chunks.append(remaining)
        return chunks

    def _synthesize_edge_sync(self, text, output_file, voice, speed=1.0):
        import edge_tts
        rate = f"{int((speed - 1) * 100):+d}%"
        async def run():
            await edge_tts.Communicate(text=text, voice=voice, rate=rate).save(str(output_file))
        asyncio.run(run())

    def _render_part(self, provider, text, path, voice, speed):
        if provider == "elevenlabs":
            if not self.elevenlabs_client:
                raise RuntimeError("ElevenLabs is not configured")
            selected = voice if voice and voice not in {"en", "default"} and "Neural" not in voice else "nPczCjzI2devNBz1zQrb"
            stream = self.elevenlabs_client.text_to_speech.convert(
                text=text, voice_id=selected, model_id="eleven_multilingual_v2",
                output_format="mp3_44100_128",
            )
            with path.open("wb") as output:
                for chunk in stream:
                    output.write(chunk)
            return path, selected
        if provider == "edge":
            selected = voice if voice and "Neural" in voice else "en-US-GuyNeural"
            self._synthesize_edge_sync(text, path, selected, speed)
            return path, selected
        if provider == "gtts":
            from gtts import gTTS
            gTTS(text=text, lang="en", timeout=60).save(str(path))
            return path, "English (Google TTS)"
        wav_path = path.with_suffix(".wav")
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("offline_speech.py")), str(wav_path), str(speed)],
            input=text.encode("utf-8"), capture_output=True, timeout=120,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        if result.returncode != 0:
            raise RuntimeError("The system speech driver failed")
        return wav_path, "System Voice"

    def synthesize(self, text, output_file, voice: Optional[str] = None, speed=1.0, progress_callback=None):
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Cannot synthesize empty text")
        speed = float(speed)
        if not math.isfinite(speed) or not 0.75 <= speed <= 2:
            raise ValueError("Speed must be between 0.75 and 2.0")
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        chunks = self.split_text(text)
        # Never route a Google/system selection through a paid provider.
        chain = ["elevenlabs", "edge", "gtts", "pyttsx3"]
        selected_provider = self.provider
        if self.requested_provider == "auto" and voice:
            if "Neural" in voice:
                selected_provider = "edge"
            elif voice == "en":
                selected_provider = "gtts"
            elif voice == "default":
                selected_provider = "pyttsx3"
        start = chain.index(selected_provider)
        errors = []
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        for provider in chain[start:]:
            try:
                with tempfile.TemporaryDirectory(prefix="audiodoc-") as folder:
                    parts = []
                    selected = None
                    for index, chunk in enumerate(chunks):
                        path, selected = self._render_part(provider, chunk, Path(folder) / f"part-{index}.mp3", voice, speed)
                        if not path.exists() or not path.stat().st_size:
                            raise RuntimeError("Provider returned no audio")
                        parts.append(path)
                        if progress_callback:
                            progress_callback(index + 1, len(chunks), provider)
                    if len(parts) == 1 and provider in {"edge", "elevenlabs", "gtts"} and (provider == "edge" or speed == 1):
                        output_path.write_bytes(parts[0].read_bytes())
                    else:
                        manifest = Path(folder) / "parts.txt"
                        manifest.write_text("\n".join(f"file '{part.as_posix()}'" for part in parts), encoding="utf-8")
                        args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(manifest)]
                        if provider in {"elevenlabs", "gtts"} and speed != 1:
                            args += ["-af", f"atempo={speed}"]
                        args += ["-codec:a", "libmp3lame", "-b:a", "128k", str(output_path)]
                        result = subprocess.run(args, capture_output=True, timeout=300)
                        if result.returncode:
                            raise RuntimeError("Audio conversion failed")
                    if not output_path.exists() or not output_path.stat().st_size:
                        raise RuntimeError("Audio conversion produced no output")
                    self.last_provider, self.last_voice = provider, selected
                    return output_path
            except Exception as exc:
                errors.append(f"{provider}: {type(exc).__name__}")
                output_path.unlink(missing_ok=True)
        raise RuntimeError("Speech generation failed. Check provider connectivity or system speech installation. " + "; ".join(errors))
