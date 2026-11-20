# AudioDoc Studio

A Python document-to-audio reader with optional AI study tools. Upload PDF, DOCX,
PPTX, or TXT files, choose a page, chapter, or whole document, generate an MP3,
and study the selected text with summaries and questions.

## Run locally

Requires Python 3.11 or newer.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_webapp.py
```

On macOS/Linux, use `.venv/bin/python` in place of `.venv/Scripts/python.exe`.
Open http://localhost:5000. `app.py` and `start.py` also launch the same application.
Set `HOST=127.0.0.1` for access only from this computer; the default listens on
all interfaces for use from another device on your network. Set `PORT` to change
the port. The server uses Waitress on Windows and Linux.

If the Windows `python` shortcut does not work, select an installed Python 3.11+
interpreter in your editor or invoke its full path to create the environment.

## Speech providers

The voice selector controls which provider is tried first:

| Selection | Fallback chain |
| --- | --- |
| ElevenLabs | ElevenLabs, Edge, Google TTS, offline system voice |
| Microsoft Edge Neural | Edge, Google TTS, offline system voice |
| Google TTS | Google TTS, offline system voice |
| System voice | Offline system voice |

Cloud speech needs internet. ElevenLabs additionally requires an API key and
available quota. Edge and Google TTS do not require API keys. System speech needs
a working platform speech engine (SAPI on Windows, eSpeak on Linux). Install
`espeak-ng` on Linux; the Docker image includes it.

Long selections are split into small synthesis requests, then merged into one
MP3 using the ffmpeg executable bundled by `imageio-ffmpeg`. Offline WAV output
is converted to a genuine MP3. Speed is supported from 0.75x to 2.0x. The player
shows the provider and voice actually used if a fallback occurs.

## Reader and study workflow

1. Upload a document or paste text into the editor. Maximum upload size: 32 MB.
2. For PDFs choose **Current page**, **Selected chapter / section**, or **Whole document**.
   Selecting a chapter loads its entire page range. Previous/Next switches to page mode.
3. Generate audio and use the player or Download MP3. Editing the text or changing
   the selection clears old audio so playback stays associated with the text shown.
4. Open Study Companion to summarize the selected text or ask questions about it.
5. For PDFs with embedded figures, click **Describe figures in this selection**.
   This uses your configured AI provider, adds descriptions to the reading text,
   and saves them so the same figures are not described again on the next click.

PDF chapters come from top-level bookmarks, detected academic headings, or
four-page listening parts. Nested bookmarks remain inside their parent chapter.
Scanned PDFs need OCR before upload; this application does not include an OCR engine.
Figure detection currently covers embedded raster images, not every vector chart.

Audio and study requests accept up to 200,000 characters. Select a smaller section
for longer documents. Long summaries cover each chunk and combine the results;
questions select relevant excerpts across the full selection using text matching.
This retrieval is lexical, not an embedding/vector database.

## Optional AI configuration

Copy `.env.example` to `.env` only if you do not already have a `.env` file. Set
`GEMINI_API_KEY` and/or `OPENAI_API_KEY` for summaries, questions, and figure
narration. Set `ELEVENLABS_API_KEY` for ElevenLabs voices. Provider SDKs are included
in `requirements.txt`. Missing AI keys leave the reader and speech fallbacks usable.

`GEMINI_MODELS` is a comma-separated model fallback list; `OPENAI_MODEL` overrides
the existing OpenAI model. Choose models available to your account. Gemini is tried
first, then OpenAI if configured, including when Gemini fails at request time.

Document excerpts/figures are sent to the AI provider when you use study tools.
Speech text is sent to the selected cloud speech provider, or processed locally
when System Voice is selected. Provider usage and quota depend on your account.

API references: [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat),
[Google Gen AI Python SDK](https://github.com/googleapis/python-genai).

## Saved documents and jobs

The default data directory is `web_app/data/`. It contains uploads, MP3s, a SQLite
index, and a generated session secret. Override it with `TTS_DATA_DIR` to use a
persistent volume. Set `SECRET_KEY` if you manage the session secret yourself.
Preserve the same secret and data directory across restarts.

Documents and audio are scoped to a signed browser session lasting seven days.
Recent documents can be reopened from the reader. Completed audio survives a
server restart. A job interrupted by a restart reports an error and can be retried.
The queue permits two running jobs and four waiting jobs. Registered files older
than seven days are cleaned when the home page is opened. Cleanup never scans or
deletes arbitrary files from the old `web_app/uploads/` directory.

Use one server process with this local worker queue. This is a single-server
reader, not a completed public subscription service. `src/models.py` is a future
account/billing schema; user sign-in, payments, and subscription enforcement are
not connected. See `ARCHITECTURE_ROADMAP.md` for the broader product roadmap.

## Desktop and command line

The original interfaces remain available:

```powershell
.\.venv\Scripts\python.exe main.py --gui
.\.venv\Scripts\python.exe main.py --text "Hello world"
.\.venv\Scripts\python.exe cli_main.py --file examples/sample.txt
.\.venv\Scripts\python.exe -m src.cli --help
```

The desktop/CLI interfaces use the original system TTS engine and support file,
URL, batch, and voice options. The browser uses the newer multi-provider engine.
Desktop preferences normally live under `~/.tts-automation`; override this with
`TTS_CONFIG_DIR` if needed.

## Package installation

`pip install .` installs the services, templates, assets, and the `tts-app`,
`tts-webapp`, and `tts-cli` commands. `setup.py` delegates to `pyproject.toml`,
which reads the shared dependency list from `requirements.txt`.

## Verification

```powershell
.\.venv\Scripts\python.exe -m pip install pytest build
.\.venv\Scripts\python.exe -m pytest
node --test tests/reader-ui.test.cjs
```

Tests use generated documents, isolated storage, fake provider responses, and real
ffmpeg conversion. They do not read your API keys or call paid services. Node.js is
only needed for the frontend regression tests, not for running the application.
The root `test_api_keys.py` and `test_openai_key.py` scripts are manual live service
checks and are intentionally excluded from automated test discovery.
