# AudioDoc web application

See [README.md](README.md) for current installation, usage, configuration, storage,
and testing instructions. The web entry point is `python run_webapp.py`.

## API

- `GET /api/health`: server health and AI availability.
- `GET /api/voices`: speech voice choices and providers.
- `POST /api/upload`: multipart `file`, maximum 32 MB.
- `GET /api/documents`: documents owned by this browser session.
- `GET /api/documents/<doc_id>`: reopen a saved document.
- `POST /api/speak`: JSON `text`, optional `voice`, `provider`, `speed`; returns `task_id`.
- `GET /api/status/<task_id>`: job progress, error, or actual completed provider/voice.
- `GET /api/stream/<task_id>`: play the completed MP3.
- `GET /api/download/<task_id>`: download the completed MP3.
- `POST /api/study/summarize`: JSON `text`, optional `title`.
- `POST /api/study/ask`: JSON `context`, `question`.
- `POST /api/study/diagrams`: JSON `doc_id`, `pages` (one-based page numbers).

Document/audio access requires the same signed session cookie used to create it.
Text-based endpoints remain compatible with pasted text and custom API clients.
PDF scope selection is assembled in the browser before speech/study requests.
The unused legacy `static/js/app.js` is retained for reference; the current template
loads only `static/js/main.js`. URL reading and batch tools remain in the desktop
and command-line interfaces. There is no current browser `/api/url` or `/api/settings`.
