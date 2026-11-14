#!/usr/bin/env python3
"""
Text-to-Speech Web Application (Modernized)

Flask web app that provides a mobile-friendly interface for the TTS automation tool,
featuring:
1. Multi-tier TTS (OpenAI, ElevenLabs, gTTS, pyttsx3)
2. Intelligent PDF processing (PyMuPDF with exact page tracking and diagram detection)
3. AI Study Companion (chapter summaries, visual figure narration, conversational Q&A)
"""

import os
import sys
from pathlib import Path
import tempfile
import threading
import time
import uuid
from flask import Flask, render_template, request, jsonify, send_file, session
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

# Load environment variables (.env)
load_dotenv()

# Add parent src directory to path
SRC_DIR = Path(__file__).parent.parent / "src"
sys.path.append(str(SRC_DIR))

# Core imports
from modern_tts_engine import ModernTTSEngine
from pdf_analyzer import IntelligentPDFAnalyzer
from study_companion import StudyCompanion
from document_readers import UniversalDocumentReader
from config_manager import ConfigManager

# Initialize Flask app
app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-key-tts-companion-2026')
app.config['MAX_CONTENT_LENGTH'] = 32 * 1024 * 1024  # 32MB max file size
app.config['UPLOAD_FOLDER'] = Path(__file__).parent / 'uploads'
app.config['UPLOAD_FOLDER'].mkdir(exist_ok=True)

# Global services
tts_engine = ModernTTSEngine()
pdf_analyzer = IntelligentPDFAnalyzer()
study_companion = StudyCompanion()
document_reader = UniversalDocumentReader()
config_manager = ConfigManager()

ALLOWED_EXTENSIONS = {'.txt', '.pdf', '.docx', '.pptx'}

# Active in-memory session caches (PostgreSQL/Redis in production)
audio_files = {}
processing_status = {}
analyzed_documents = {}  # doc_id -> AnalyzedDocument


def allowed_file(filename):
    return Path(filename).suffix.lower() in ALLOWED_EXTENSIONS


def cleanup_old_files():
    current_time = time.time()
    for file_path in app.config['UPLOAD_FOLDER'].glob('*'):
        if current_time - file_path.stat().st_mtime > 3600:
            try:
                file_path.unlink()
            except Exception:
                pass

    to_remove = []
    for task_id, info in audio_files.items():
        if current_time - info.get('created', 0) > 3600:
            to_remove.append(task_id)
            if info.get('file_path') and Path(info['file_path']).exists():
                try:
                    Path(info['file_path']).unlink()
                except Exception:
                    pass
    for task_id in to_remove:
        audio_files.pop(task_id, None)
        processing_status.pop(task_id, None)


@app.route('/')
def index():
    cleanup_old_files()
    return render_template('index.html')


@app.route('/api/voices')
def get_voices():
    """Return available voices from the multi-tier TTS engine."""
    try:
        voices = tts_engine.get_available_voices()
        return jsonify({
            'provider': tts_engine.provider,
            'voices': voices
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/speak', methods=['POST'])
def speak_text():
    """Synthesize text using ModernTTSEngine."""
    try:
        data = request.get_json() or {}
        text = data.get('text', '').strip()
        voice = data.get('voice')
        speed = float(data.get('speed', 1.0))
        provider = data.get('provider')

        if not text:
            return jsonify({'error': 'No text provided'}), 400

        task_id = str(uuid.uuid4())
        processing_status[task_id] = {'status': 'processing', 'progress': 10}

        def process_speech():
            try:
                temp_file = tempfile.NamedTemporaryFile(suffix='.mp3', delete=False)
                temp_path = temp_file.name
                temp_file.close()

                processing_status[task_id]['progress'] = 40

                active_engine = tts_engine
                if provider and provider != tts_engine.provider:
                    active_engine = ModernTTSEngine(provider=provider)

                print(f"[Speak API] Generating with provider={active_engine.provider}, voice={voice}")
                active_engine.synthesize(
                    text=text,
                    output_file=temp_path,
                    voice=voice,
                    speed=speed,
                )

                audio_files[task_id] = {
                    'file_path': temp_path,
                    'created': time.time(),
                    'filename': 'speech.mp3'
                }
                processing_status[task_id] = {'status': 'completed', 'progress': 100}

            except Exception as e:
                processing_status[task_id] = {'status': 'error', 'error': str(e)}

        thread = threading.Thread(target=process_speech)
        thread.daemon = True
        thread.start()

        return jsonify({'task_id': task_id, 'status': 'processing'})

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/upload', methods=['POST'])
def upload_file():
    """Upload and process document. Uses PyMuPDF analyzer for PDFs."""
    if 'file' not in request.files:
        return jsonify({'error': 'No file provided'}), 400

    file = request.files['file']
    if not file or file.filename == '':
        return jsonify({'error': 'No file selected'}), 400

    if not allowed_file(file.filename):
        return jsonify({'error': 'Supported file types: TXT, PDF, DOCX, PPTX'}), 400

    try:
        filename = secure_filename(file.filename)
        doc_id = str(uuid.uuid4())
        file_path = app.config['UPLOAD_FOLDER'] / f"{doc_id}_{filename}"
        file.save(file_path)

        # PDF intelligent extraction with page tracking & diagrams
        if file_path.suffix.lower() == '.pdf':
            doc_analysis = pdf_analyzer.analyze(file_path)
            analyzed_documents[doc_id] = doc_analysis

            pages_data = [
                {
                    'page_number': p.page_number,
                    'text': p.text,
                    'word_count': p.word_count,
                    'diagram_count': len(p.visual_elements)
                }
                for p in doc_analysis.pages
            ]

            sections_data = [
                {
                    'title': s.title,
                    'start_page': s.start_page,
                    'end_page': s.end_page,
                    'section_type': s.section_type,
                    'word_count': s.word_count,
                    'diagram_count': s.diagram_count,
                }
                for s in doc_analysis.sections
            ]

            full_text = doc_analysis.get_full_narration_text(include_diagram_narration=False)

            return jsonify({
                'success': True,
                'doc_id': doc_id,
                'is_pdf': True,
                'filename': filename,
                'total_pages': doc_analysis.total_pages,
                'total_words': doc_analysis.total_words,
                'pages': pages_data,
                'sections': sections_data,
                'text': full_text
            })

        # Non-PDF documents fallback
        content = document_reader.read_file(file_path)
        if not content:
            return jsonify({'error': 'Could not extract text from file'}), 400

        return jsonify({
            'success': True,
            'doc_id': doc_id,
            'is_pdf': False,
            'filename': filename,
            'text': content,
            'length': len(content)
        })

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/study/summarize', methods=['POST'])
def generate_summary():
    """AI Study Companion endpoint to generate chapter/document summary."""
    try:
        data = request.get_json() or {}
        text = data.get('text', '').strip()
        title = data.get('title', 'Document')

        if not text:
            return jsonify({'error': 'No text provided for summary'}), 400

        result = study_companion.generate_chapter_summary(title=title, text=text)
        return jsonify({'success': True, 'result': result})

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/study/ask', methods=['POST'])
def ask_document():
    """AI Study Companion endpoint to ask questions during playback."""
    try:
        data = request.get_json() or {}
        question = data.get('question', '').strip()
        context = data.get('context', '').strip()

        if not question:
            return jsonify({'error': 'No question provided'}), 400

        answer = study_companion.ask_document(document_context=context, question=question)
        return jsonify({'success': True, 'answer': answer})

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/status/<task_id>')
def get_status(task_id):
    return jsonify(processing_status.get(task_id, {'status': 'not_found'}))


@app.route('/api/download/<task_id>')
def download_audio(task_id):
    if task_id not in audio_files:
        return jsonify({'error': 'Audio file not found'}), 404

    file_info = audio_files[task_id]
    return send_file(
        file_info['file_path'],
        as_attachment=True,
        download_name=file_info['filename'],
        mimetype='audio/mpeg'
    )


@app.route('/api/stream/<task_id>')
def stream_audio(task_id):
    if task_id not in audio_files:
        return jsonify({'error': 'Audio file not found'}), 404

    response = send_file(
        audio_files[task_id]['file_path'],
        mimetype='audio/mpeg',
        as_attachment=False
    )
    # Prevent browser audio element from caching previous speech
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=True)
