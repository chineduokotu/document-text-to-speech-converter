# Deployment

Use Python 3.11+ and install `requirements.txt`. Start one Waitress server process
with `python run_webapp.py`. The process listens on `0.0.0.0:$PORT` (default 5000).
`GET /api/health` is the health check.

## Docker

```sh
docker build -t audiodoc .
docker run --rm -p 5000:5000 --env-file .env -e TTS_DATA_DIR=/data -v audiodoc-data:/data audiodoc
```

The image includes eSpeak and ffmpeg. `imageio-ffmpeg` also provides a bundled
ffmpeg executable for local installations. Do not include credentials or uploaded
files in a build context; `.dockerignore` excludes them.

## Render (Docker)

The supplied `render.yaml` uses the [Render Blueprint format](https://render.com/docs/blueprint-spec)
with `runtime: docker`, Dockerfile path `./Dockerfile`, build context `.`, and
health check `/api/health`. It does not provision a paid disk or database.
The Docker image installs the system speech libraries as well as Python packages.

For an existing Render Docker service, check Settings: the linked branch must
contain the current code, the Dockerfile path must point to this project's
Dockerfile, and the build context must be this project directory. Leave Docker
Command empty to use the Dockerfile's `CMD`, or use `python run_webapp.py`.
Keep `HOST=0.0.0.0`; Render provides `PORT` automatically.

The Python version for Docker comes from `FROM python:3.11-slim`. Changing
`PYTHON_VERSION` or `runtime.txt` cannot replace Python inside an older Docker
image. The image build prints `python --version` and checks installed dependencies.

If deployment logs still show Python 3.9 or `Flask==2.3.3`, Render is building an
older revision or another Dockerfile/build context. Commit and push all updated
source and dependency files, including new modules. Then select **Manual Deploy >
Clear build cache & deploy** on Render and verify its deployment commit matches
your pushed commit. Restarting a service alone reuses its current commit.
See [Render deploy options](https://render.com/docs/deploys).

## Another Python host

For a native Python service, install `requirements.txt` and start with
`python run_webapp.py`. Configure Python 3.11+ using the host's Python-version
setting. Native hosts also need eSpeak for offline system speech; cloud providers
can still be used if that system library is unavailable.

For persistent saved documents and audio, attach a volume and set `TTS_DATA_DIR`
to its mount path. On an ephemeral filesystem, saved files disappear when the
platform replaces the instance. Keep `SECRET_KEY` stable across deployments.
Configure `ELEVENLABS_API_KEY`, `GEMINI_API_KEY`, and `OPENAI_API_KEY` only for the
providers you use. They are optional. No Google service-account file is required.

Use a reverse proxy with HTTPS for access beyond a private machine/network. The
app has browser session isolation, not account authentication or billing. The
local bounded worker queue and SQLite store are intended for one process; a
public multi-instance SaaS still needs account authentication, shared storage,
a separate worker service, usage enforcement, and billing integration.

Jobs already running when the server restarts are marked interrupted. Completed
jobs remain downloadable for the same browser session while their files remain
on the persistent volume. Seven-day cleanup targets only registered app files.
