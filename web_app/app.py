"""AudioDoc: document reading, durable speech jobs, and optional AI study tools."""
import base64
import math
import os
import secrets
import threading
import time
import uuid
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request, send_file, session
from werkzeug.exceptions import HTTPException
from werkzeug.utils import secure_filename

from src.document_readers import UniversalDocumentReader
from src.modern_tts_engine import ModernTTSEngine
from src.pdf_analyzer import IntelligentPDFAnalyzer, VisualElement
from src.runtime_store import RuntimeStore
from src.study_companion import StudyCompanion

load_dotenv()
app = Flask(__name__)
DATA_DIR = Path(os.environ.get("TTS_DATA_DIR", str(Path(__file__).parent / "data"))).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)
secret_path = DATA_DIR / "session.key"
if not secret_path.exists():
    try:
        with secret_path.open("x", encoding="utf-8") as key_file:
            key_file.write(secrets.token_hex(32))
    except FileExistsError:
        pass
app.secret_key = os.environ.get("SECRET_KEY") or secret_path.read_text(encoding="utf-8")
app.config.update(MAX_CONTENT_LENGTH=32 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=timedelta(days=7))
app.config["UPLOAD_FOLDER"] = DATA_DIR / "uploads"
AUDIO_DIR = DATA_DIR / "audio"
app.config["UPLOAD_FOLDER"].mkdir(parents=True, exist_ok=True)
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
store = RuntimeStore(DATA_DIR / "audiodoc.sqlite3")
tts_engine = ModernTTSEngine()
pdf_analyzer = IntelligentPDFAnalyzer()
study_companion = StudyCompanion()
document_reader = UniversalDocumentReader()
executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="audiodoc")
job_slots = threading.BoundedSemaphore(6)
cleanup_lock = threading.Lock()
ALLOWED_EXTENSIONS = {".txt", ".pdf", ".docx", ".pptx"}
MAX_TEXT = 200000
RETENTION_SECONDS = 7 * 24 * 60 * 60

# A restarted process cannot continue the old process's running threads.
for task_id, owner, job, created in store.records("job"):
    if job.get("status") == "processing":
        job.update(status="error", error="The server restarted. Please generate this audio again.")
        store.put("job", task_id, owner, job, created)


def owner_id():
    session.permanent = True
    if "owner_id" not in session:
        session["owner_id"] = secrets.token_urlsafe(24)
    return session["owner_id"]


def json_body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("Send a JSON object")
    return data


def string_value(data, name, default="", limit=MAX_TEXT):
    value = data.get(name, default)
    if not isinstance(value, str):
        raise ValueError(f"{name} must be text")
    if len(value) > limit:
        raise ValueError(f"{name} exceeds the {limit:,} character limit. Select a smaller section.")
    return value.strip()


def page_text(page):
    parts = [page["text"]]
    parts.extend("Visual description: " + v["ai_narration"] for v in page.get("visual_elements", []) if v.get("ai_narration"))
    return "\n\n".join(part for part in parts if part)


def public_document(doc_id, doc):
    result = {key: value for key, value in doc.items() if key not in {"file_path", "pages"}}
    if doc.get("is_pdf"):
        result["pages"] = [
            {"page_number": p["page_number"], "text": page_text(p), "word_count": p["word_count"],
             "diagram_count": len(p.get("visual_elements", [])),
             "narrated_diagram_count": sum(bool(v.get("ai_narration")) for v in p.get("visual_elements", []))}
            for p in doc["pages"]
        ]
        result["text"] = "\n\n".join(f"[Page {p['page_number']}]\n{p['text']}" for p in result["pages"])
    result.update(success=True, doc_id=doc_id)
    return result


def cleanup_old_files():
    # Only delete files registered by this version, never arbitrary user uploads.
    if not cleanup_lock.acquire(blocking=False):
        return
    try:
        cutoff = time.time() - RETENTION_SECONDS
        for kind in ("document", "job"):
            for record_id, owner, record, created in store.records(kind):
                if created >= cutoff or record.get("status") == "processing":
                    continue
                path = Path(record.get("file_path", ""))
                if path.is_file() and DATA_DIR in path.resolve().parents:
                    try:
                        path.unlink()
                    except OSError:
                        continue
                store.delete(kind, record_id)
    finally:
        cleanup_lock.release()


@app.errorhandler(ValueError)
def invalid_input(error):
    return jsonify(error=str(error)), 400


@app.errorhandler(HTTPException)
def http_error(error):
    return jsonify(error=error.description), error.code


@app.route("/")
def index():
    owner_id()
    cleanup_old_files()
    return render_template("index.html")


@app.route("/api/health")
def health():
    return jsonify(status="ok", ai_available=study_companion.available)


@app.route("/api/voices")
def get_voices():
    return jsonify(provider=tts_engine.provider, voices=tts_engine.get_available_voices())


@app.route("/api/speak", methods=["POST"])
def speak_text():
    data = json_body()
    if "text" not in data and "doc_id" in data:
        doc_id = string_value(data, "doc_id", limit=100)
        doc = store.get("document", doc_id, owner_id())
        if not doc:
            return jsonify(error="Document not found. Upload it again."), 404
        if not doc.get("is_pdf"):
            raise ValueError("Select a PDF document")
        text = string_value(public_document(doc_id, doc), "text")
    else:
        text = string_value(data, "text")
    voice = string_value({"voice": data.get("voice") or ""}, "voice", limit=200) or None
    provider = string_value({"provider": data.get("provider") or "auto"}, "provider", "auto", 30)
    if not text:
        raise ValueError("No text provided")
    try:
        speed = float(data.get("speed", 1))
    except (TypeError, ValueError):
        raise ValueError("Speed must be a number")
    if not math.isfinite(speed) or not 0.75 <= speed <= 2:
        raise ValueError("Speed must be between 0.75 and 2.0")
    if provider not in ModernTTSEngine.PROVIDERS:
        raise ValueError("Unsupported speech provider")
    if not job_slots.acquire(blocking=False):
        return jsonify(error="The audio queue is full. Please try again shortly."), 429
    task_id, owner = str(uuid.uuid4()), owner_id()
    created = time.time()
    output = AUDIO_DIR / f"{task_id}.mp3"
    job = {"status": "processing", "progress": 10, "message": "Waiting to start",
           "file_path": str(output), "filename": "speech.mp3"}
    try:
        store.put("job", task_id, owner, job, created)
        def process_speech():
            try:
                active_engine = ModernTTSEngine(provider=provider)
                job.update(progress=15, message="Preparing speech synthesis")
                store.put("job", task_id, owner, job, created)

                def report_progress(completed, total, active_provider):
                    progress = 20 + int(70 * completed / total)
                    job.update(
                        progress=max(job["progress"], progress),
                        message=f"Generating audio with {active_provider} (chunk {completed} of {total})",
                    )
                    store.put("job", task_id, owner, job, created)

                active_engine.synthesize(
                    text, output, voice=voice, speed=speed, progress_callback=report_progress
                )
                if not output.exists() or not output.stat().st_size:
                    raise RuntimeError("No audio was produced. Please try another voice.")
                job.update(status="completed", progress=100, message="Audio is ready",
                           provider=active_engine.last_provider, voice=active_engine.last_voice)
            except Exception as exc:
                output.unlink(missing_ok=True)
                job.update(status="error", error=str(exc))
            finally:
                try:
                    store.put("job", task_id, owner, job, created)
                finally:
                    job_slots.release()
        executor.submit(process_speech)
    except Exception:
        job_slots.release()
        raise
    return jsonify(task_id=task_id, status="processing")


@app.route("/api/upload", methods=["POST"])
def upload_file():
    file = request.files.get("file")
    if not file or not file.filename:
        raise ValueError("No file selected")
    if Path(file.filename).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError("Supported file types: TXT, PDF, DOCX, PPTX")
    filename = secure_filename(file.filename)
    if not filename:
        raise ValueError("Invalid filename")
    doc_id = str(uuid.uuid4())
    path = app.config["UPLOAD_FOLDER"] / f"{doc_id}_{filename}"
    file.save(path)
    try:
        doc = {"filename": filename, "file_path": str(path), "is_pdf": path.suffix.lower() == ".pdf"}
        if doc["is_pdf"]:
            analysis = pdf_analyzer.analyze(path)
            if not analysis.total_words:
                raise ValueError("This PDF has no readable text. For a scanned document, run OCR and upload the searchable PDF.")
            doc.update(total_pages=analysis.total_pages, total_words=analysis.total_words)
            doc["pages"] = [
                {"page_number": p.page_number, "text": p.text, "word_count": p.word_count,
                 "visual_elements": [{"element_id": v.element_id, "page_number": v.page_number,
                    "bbox": v.bbox, "image": base64.b64encode(v.image_bytes).decode("ascii"),
                    "format": v.format, "ai_narration": v.ai_narration} for v in p.visual_elements]}
                for p in analysis.pages
            ]
            doc["sections"] = [
                {"title": s.title, "start_page": s.start_page, "end_page": s.end_page,
                 "section_type": s.section_type, "word_count": s.word_count, "diagram_count": s.diagram_count}
                for s in analysis.sections
            ]
        else:
            content = document_reader.read_file(path)
            if not content or not content.strip():
                raise ValueError("Could not extract text from this file")
            doc.update(text=content, length=len(content), total_words=len(content.split()))
        store.put("document", doc_id, owner_id(), doc)
        return jsonify(public_document(doc_id, doc))
    except Exception as exc:
        path.unlink(missing_ok=True)
        if isinstance(exc, ValueError):
            raise
        return jsonify(error="Could not read this document. Check that it is a valid, unencrypted file."), 400


@app.route("/api/documents")
def list_documents():
    owner = owner_id()
    documents = [{"doc_id": key, "filename": doc["filename"], "total_words": doc["total_words"]}
                 for key, record_owner, doc, created in store.records("document", owner)]
    return jsonify(documents=documents)


@app.route("/api/documents/<doc_id>")
def get_document(doc_id):
    doc = store.get("document", doc_id, owner_id())
    if not doc:
        return jsonify(error="Document not found. Upload it again."), 404
    return jsonify(public_document(doc_id, doc))


@app.route("/api/study/diagrams", methods=["POST"])
def narrate_diagrams():
    data = json_body()
    doc_id = string_value(data, "doc_id", limit=100)
    doc = store.get("document", doc_id, owner_id())
    if not doc or not doc.get("is_pdf"):
        return jsonify(error="PDF document not found"), 404
    pages = data.get("pages")
    if not isinstance(pages, list) or not pages or any(type(p) is not int or not 1 <= p <= doc["total_pages"] for p in pages):
        raise ValueError("Select valid PDF pages")
    if not study_companion.available:
        return jsonify(error="Configure GEMINI_API_KEY or OPENAI_API_KEY to describe figures."), 503
    errors = []
    for page in doc["pages"]:
        if page["page_number"] not in pages:
            continue
        for item in page["visual_elements"]:
            if item.get("ai_narration"):
                continue
            try:
                visual = VisualElement(element_id=item["element_id"], page_number=item["page_number"],
                    bbox=item["bbox"], image_bytes=base64.b64decode(item["image"]), format=item["format"])
                item["ai_narration"] = study_companion.narrate_visual_element(visual, page["text"])
            except RuntimeError as exc:
                errors.append(str(exc))
                break
        if errors:
            break
    store.put("document", doc_id, owner_id(), doc)
    result = public_document(doc_id, doc)
    result["warnings"] = errors
    return jsonify(result)


@app.route("/api/study/summarize", methods=["POST"])
def generate_summary():
    data = json_body()
    text, title = string_value(data, "text"), string_value(data, "title", "Document", 500)
    if not text:
        raise ValueError("No text provided for summary")
    try:
        result = study_companion.generate_chapter_summary(title, text)
        return jsonify(success=True, result=result)
    except RuntimeError as exc:
        return jsonify(error=str(exc)), 503


@app.route("/api/study/ask", methods=["POST"])
def ask_document():
    data = json_body()
    question = string_value(data, "question", limit=2000)
    context = string_value(data, "context")
    if not question or not context:
        raise ValueError("Provide a question and document text")
    try:
        answer = study_companion.ask_document(context, question)
        return jsonify(success=True, answer=answer)
    except RuntimeError as exc:
        return jsonify(error=str(exc)), 503


@app.route("/api/status/<task_id>")
def get_status(task_id):
    job = store.get("job", task_id, owner_id())
    if not job:
        return jsonify(status="not_found", error="Audio job not found"), 404
    return jsonify({k: v for k, v in job.items() if k != "file_path"})


def audio_response(task_id, attachment):
    job = store.get("job", task_id, owner_id())
    if not job or job["status"] != "completed" or not Path(job["file_path"]).is_file():
        return jsonify(error="Audio file not found. Please generate it again."), 404
    response = send_file(job["file_path"], as_attachment=attachment, download_name=job["filename"], mimetype="audio/mpeg")
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.route("/api/download/<task_id>")
def download_audio(task_id):
    return audio_response(task_id, True)


@app.route("/api/stream/<task_id>")
def stream_audio(task_id):
    return audio_response(task_id, False)


if __name__ == "__main__":
    from run_webapp import main
    main()
