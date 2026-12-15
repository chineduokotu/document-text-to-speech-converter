import io
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.modern_tts_engine import ModernTTSEngine
from src.study_companion import StudyCompanion
from tests.test_reader import pdf_bytes


@pytest.mark.parametrize("payload", [[], {"text": ""}, {"text": 123}, {"text": "Hello", "speed": None},
    {"text": "Hello", "speed": "nan"}, {"text": "Hello", "speed": 4},
    {"text": "Hello", "provider": "unknown"}, {"text": "x" * 200001}])
def test_invalid_speech_requests(client, payload):
    response = client.post("/api/speak", json=payload)
    assert response.status_code == 400
    assert "error" in response.json


def test_speech_job_stream_download_and_isolation(client, web, monkeypatch):
    def synthesize(engine, text, output, voice=None, speed=1, progress_callback=None):
        if progress_callback:
            progress_callback(1, 2, "edge")
        Path(output).write_bytes(b"ID3-test-audio")
        engine.last_provider, engine.last_voice = "edge", "Jenny"
    monkeypatch.setattr(ModernTTSEngine, "synthesize", synthesize)
    response = client.post("/api/speak", json={"text": "Hello", "provider": "edge"})
    assert response.status_code == 200
    task = response.json["task_id"]
    status = client.get(f"/api/status/{task}")
    assert status.json["status"] == "completed"
    assert status.json["progress"] == 100
    assert status.json["message"] == "Audio is ready"
    assert status.json["provider"] == "edge"
    assert "file_path" not in status.json
    for route in ("stream", "download"):
        audio = client.get(f"/api/{route}/{task}")
        assert audio.data == b"ID3-test-audio"
        assert audio.mimetype == "audio/mpeg"
        audio.close()
        assert web.app.test_client().get(f"/api/{route}/{task}").status_code == 404
    assert web.app.test_client().get(f"/api/status/{task}").status_code == 404


def test_whole_pdf_speech_uses_complete_stored_text_and_small_request(client, web, monkeypatch):
    doc_id = client.post("/api/upload", data={"file": (io.BytesIO(pdf_bytes()), "whole.pdf")}).json["doc_id"]
    # Build a long PDF record using the owner already assigned by the upload.
    record_id, owner, doc, created = web.store.records("document")[0]
    doc["pages"][0]["text"] = "Study material. " * 4000
    doc["pages"][-1]["visual_elements"] = [{"ai_narration": "Final figure description"}]
    web.store.put("document", record_id, owner, doc, created)
    expected = client.get(f"/api/documents/{doc_id}").json["text"]
    assert len(expected) > 63877
    calls = []
    def synthesize(engine, text, output, voice=None, speed=1, progress_callback=None):
        calls.append((text, voice, speed))
        Path(output).write_bytes(b"ID3-test-audio")
        engine.last_provider, engine.last_voice = "edge", voice
    monkeypatch.setattr(ModernTTSEngine, "synthesize", synthesize)
    response = client.post("/api/speak", json={"doc_id": doc_id, "provider": "edge",
        "voice": "en-US-GuyNeural", "speed": 1.25})
    assert response.status_code == 200
    assert int(response.request.content_length) < 200
    assert calls == [(expected, "en-US-GuyNeural", 1.25)]
    assert client.get(f"/api/status/{response.json['task_id']}").json["status"] == "completed"
    assert "Page 6 contains" in calls[0][0]
    assert "Final figure description" in calls[0][0]
    assert web.app.test_client().post("/api/speak", json={"doc_id": doc_id}).status_code == 404


def test_document_reference_preserves_text_limit_and_explicit_text(client, web, monkeypatch):
    uploaded = client.post("/api/upload", data={"file": (io.BytesIO(pdf_bytes()), "whole.pdf")}).json
    record_id, owner, doc, created = web.store.records("document")[0]
    doc["pages"][0]["text"] = "x" * 200001
    web.store.put("document", record_id, owner, doc, created)
    assert client.post("/api/speak", json={"doc_id": uploaded["doc_id"]}).status_code == 400
    calls = []
    def synthesize(engine, text, output, **kwargs):
        calls.append(text)
        Path(output).write_bytes(b"ID3-test-audio")
    monkeypatch.setattr(ModernTTSEngine, "synthesize", synthesize)
    assert client.post("/api/speak", json={"doc_id": uploaded["doc_id"], "text": "My edits"}).status_code == 200
    assert calls == ["My edits"]
    assert client.post("/api/speak", json={"doc_id": "missing"}).status_code == 404


def test_speech_failure_is_reported_and_cleans_output(client, web, monkeypatch):
    def fail(engine, text, output, **kwargs):
        Path(output).write_bytes(b"partial")
        raise RuntimeError("Service unavailable")
    monkeypatch.setattr(ModernTTSEngine, "synthesize", fail)
    task = client.post("/api/speak", json={"text": "Hello"}).json["task_id"]
    assert client.get(f"/api/status/{task}").json["status"] == "error"
    assert client.get(f"/api/download/{task}").status_code == 404
    assert not (web.AUDIO_DIR / f"{task}.mp3").exists()


def test_queue_full_response(client, web, monkeypatch):
    monkeypatch.setattr(web, "job_slots", SimpleNamespace(acquire=lambda **kwargs: False))
    assert client.post("/api/speak", json={"text": "Hello"}).status_code == 429


@pytest.mark.parametrize("provider,voice,expected", [
    ("gtts", "en", ["gtts"]), ("edge", "en-US-JennyNeural", ["edge"]),
    ("pyttsx3", "default", ["pyttsx3"]), ("auto", "en-US-GuyNeural", ["edge"]),
])
def test_selected_provider_is_respected(provider, voice, expected, tmp_path, monkeypatch):
    engine = ModernTTSEngine(provider=provider)
    seen = []
    def render(selected, text, path, voice, speed):
        seen.append(selected)
        path.write_bytes(b"ID3-audio")
        return path, voice
    monkeypatch.setattr(engine, "_render_part", render)
    if provider == "pyttsx3":
        # System speech normally produces WAV, so verify chain directly via fallback.
        def convert(args, **kwargs):
            Path(args[-1]).write_bytes(b"ID3-converted")
            return SimpleNamespace(returncode=0)
        monkeypatch.setattr("src.modern_tts_engine.subprocess.run", convert)
    engine.synthesize("Hello", tmp_path / "out.mp3", voice=voice)
    assert seen == expected


def test_failed_provider_falls_back_with_actual_voice(tmp_path, monkeypatch):
    engine = ModernTTSEngine(provider="elevenlabs")
    seen = []
    def render(provider, text, path, voice, speed):
        seen.append(provider)
        if provider == "elevenlabs":
            raise RuntimeError("Quota")
        path.write_bytes(b"ID3-audio")
        return path, "en-US-GuyNeural"
    monkeypatch.setattr(engine, "_render_part", render)
    engine.synthesize("Hello", tmp_path / "out.mp3")
    assert seen == ["elevenlabs", "edge"]
    assert engine.last_provider == "edge"


def test_long_speech_splits_without_losing_text():
    text = "A sentence about study material. " * 500
    parts = ModernTTSEngine.split_text(text)
    assert len(parts) > 1
    assert all(len(part) <= 3000 for part in parts)
    assert " ".join(" ".join(parts).split()) == " ".join(text.split())


def test_speech_reports_progress_for_each_chunk(tmp_path, monkeypatch):
    engine = ModernTTSEngine(provider="edge")
    rendered = []
    reported = []

    def render(provider, text, path, voice, speed):
        rendered.append(text)
        path.write_bytes(b"ID3-audio")
        return path, voice

    monkeypatch.setattr(engine, "_render_part", render)
    def convert(args, **kwargs):
        Path(args[-1]).write_bytes(b"ID3-converted")
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr("src.modern_tts_engine.subprocess.run", convert)
    engine.synthesize(
        "A sentence. " * 600,
        tmp_path / "out.mp3",
        progress_callback=lambda completed, total, provider: reported.append((completed, total, provider)),
    )

    assert len(rendered) > 1
    assert reported == [(index, len(rendered), "edge") for index in range(1, len(rendered) + 1)]


def test_system_speech_uses_isolated_process(tmp_path, monkeypatch):
    calls = []
    def child(args, **kwargs):
        calls.append((args, kwargs))
        Path(args[2]).write_bytes(b"RIFF-test")
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr("src.modern_tts_engine.subprocess.run", child)
    output, voice = ModernTTSEngine(provider="pyttsx3")._render_part(
        "pyttsx3", "A unicode word: caf\u00e9", tmp_path / "speech.mp3", None, 1.25)
    assert output.suffix == ".wav"
    assert calls[0][0][1].endswith("offline_speech.py")
    assert calls[0][1]["input"].decode("utf-8").endswith("caf\u00e9")
    assert calls[0][1]["timeout"] == 120


def test_long_summary_covers_final_chunk_and_combines(monkeypatch):
    companion = StudyCompanion()
    prompts = []
    def generate(prompt, visual=None):
        prompts.append(prompt)
        return f"Notes {len(prompts)}"
    monkeypatch.setattr(companion, "_generate", generate)
    result = companion.generate_chapter_summary("Chapter", "A" * 13000 + "IMPORTANT ENDING")
    assert len(prompts) == 3
    assert "IMPORTANT ENDING" in prompts[1]
    assert "Notes 1" in prompts[2] and "Notes 2" in prompts[2]
    assert result["raw_summary"] == "Notes 3"


def test_qa_retrieves_relevant_text_near_end_of_document():
    text = "General introduction. " * 5000 + "Quasar flux reaches seventeen units. " * 20
    assert "Quasar flux reaches seventeen" in StudyCompanion.select_context(text, "What is the quasar flux?")


def test_gemini_runtime_failure_uses_openai_fallback():
    companion = StudyCompanion()
    def fail(**kwargs):
        raise RuntimeError("Gemini quota")
    companion.gemini_client = SimpleNamespace(models=SimpleNamespace(generate_content=fail))
    companion.openai_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kwargs: SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Fallback answer"))]))))
    assert companion.ask_document("Study notes", "What does this mean?") == "Fallback answer"


def test_unconfigured_ai_returns_clear_error(client):
    response = client.post("/api/study/summarize", json={"text": "Study notes"})
    assert response.status_code == 503
    assert "API_KEY" in response.json["error"]
    assert client.post("/api/study/ask", json={"question": "Why?"}).status_code == 400


def test_diagram_narration_added_once_and_persisted(client, web, monkeypatch):
    doc_id = client.post("/api/upload", data={"file": (io.BytesIO(pdf_bytes(image=True)), "figure.pdf")}).json["doc_id"]
    calls = []
    def describe(visual, context):
        calls.append(visual.element_id)
        return "A blue square illustrates the figure."
    monkeypatch.setattr(type(web.study_companion), "available", property(lambda self: True))
    monkeypatch.setattr(web.study_companion, "narrate_visual_element", describe)
    for _ in range(2):
        response = client.post("/api/study/diagrams", json={"doc_id": doc_id, "pages": [1]})
        assert response.status_code == 200
        assert "A blue square" in response.json["pages"][0]["text"]
        assert "image" not in response.json["pages"][0]
    assert len(calls) == 1
    assert "A blue square" in client.get(f"/api/documents/{doc_id}").json["text"]


def test_generated_wav_parts_merge_into_decodable_mp3(tmp_path, monkeypatch):
    """Run real ffmpeg; fake only the remote provider, using valid WAV fixtures."""
    import subprocess
    import wave
    import imageio_ffmpeg
    engine = ModernTTSEngine(provider="gtts")
    parts = []
    def render(provider, text, path, voice, speed):
        path = path.with_suffix(".wav")
        with wave.open(str(path), "wb") as output:
            output.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            output.writeframes(b"\0\0" * 1600)
        parts.append(path.name)
        return path, "fixture voice"
    monkeypatch.setattr(engine, "_render_part", render)
    output = engine.synthesize("A word. " * 1000, tmp_path / "merged.mp3", speed=1.25)
    assert len(parts) > 1
    assert output.stat().st_size > 100
    result = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(output), "-f", "null", "-"], capture_output=True)
    assert result.returncode == 0, result.stderr


def test_restart_reports_interrupted_jobs_without_losing_completed_jobs(tmp_path):
    import os
    import subprocess
    import sys
    from src.runtime_store import RuntimeStore
    database = tmp_path / "audiodoc.sqlite3"
    store = RuntimeStore(database)
    store.put("job", "interrupted", "owner", {"status": "processing"})
    store.put("job", "ready", "owner", {"status": "completed", "voice": "Saved voice"})
    environment = dict(os.environ, TTS_DATA_DIR=str(tmp_path), PYTHON_DOTENV_DISABLED="1")
    result = subprocess.run([sys.executable, "-c", "import web_app.app"], env=environment, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert store.get("job", "interrupted", "owner")["status"] == "error"
    assert store.get("job", "ready", "owner")["voice"] == "Saved voice"
