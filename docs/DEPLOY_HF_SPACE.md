# Deploy on a free Hugging Face Gradio Space

Free "CPU basic" hardware: 2 vCPU, 16 GB RAM, no card needed. The app needs ~1 GB.

Docker Spaces need a PRO plan now, but **Gradio** Spaces on CPU basic are still free. A Gradio
Space runs `python app.py`; our `app.py` starts the normal FastAPI app on port 7860. The Gradio
UI isn't used: the student page and the admin portal look and work exactly as they do locally.

**Tested (8 Dec 2026)** in Docker, with the same packages the Space installs (Python 3.10,
Gradio 5.50.0, FastAPI 0.115, CPU-only PyTorch): no dependency conflicts. These all worked:
- models downloaded at startup
- notices while typing
- RMS form (NeoColab → PEP > Practice Platform)
- chatbot
- admin portal, AI Test Console and document upload

Memory: ~550 MB.

## Files used for the Space

| File | What it does |
|---|---|
| `app.py` | Entry point. Allows model downloads, starts the server on port 7860, loads both models in the background. |
| `deploy/hf-space/README.md` | Becomes the Space's `README.md`. Its header tells Hugging Face: Gradio SDK 5.50.0, Python 3.10, run `app.py`. |
| `deploy/hf-space/requirements.txt` | Becomes the Space's `requirements.txt`. Same as the project's, plus CPU-only PyTorch, FastAPI 0.115 and python-multipart 0.0.20 (Gradio 5.50 needs them). |

The project's own `README.md`, `requirements.txt` and `Dockerfile` are not used by the Space.

## Step 1 — Create the Space
1. huggingface.co → **New Space**.
2. **Space name:** e.g. `uniassist-ai`.
3. **SDK: Gradio** (template: Blank).
4. **Hardware: CPU basic · Free**.
5. **Visibility: Public** (a private Space is only reachable by you when signed in).
6. **Create Space**.

## Step 2 — Add the secrets (before uploading the code)
Space → **Settings → Variables and secrets**:

| Name | Type | Value |
|---|---|---|
| `GEMINI_API_KEY` | Secret | your main Gemini key |
| `GEMINI_API_KEYS` | Secret | extra keys, comma-separated (optional) |
| `ADMIN_API_KEY` | Secret | a long random password. The admin portal is on the public internet. |
| `CHAT_RATE_LIMIT` | Variable | `10/day` (same as your local `.env`) |
| `SESSION_MEMORY_PAIRS` | Variable | `3` (same as your local `.env`) |

Do **not** add `API_HOST` or `API_PORT`; `app.py` sets them.

## Step 3 — Log in from your computer
In the project folder, with the virtual environment active:
```bash
hf auth login
```
Paste a token with **Write** access (huggingface.co → Settings → Access Tokens → Create new token → Write).

## Step 4 — Upload the code
Replace `<user>/<space>` with your Space (e.g. `ravi/uniassist-ai`).

```bash
# 1. The project, without secrets, local-only files, and the 3 files the Space gets its own version of
hf upload <user>/<space> . . --repo-type space \
  --exclude ".env" ".env.*" "*.pem" ".venv/*" "venv/*" "scratch/*" "logs/*.jsonl" \
            "**/__pycache__/*" "__pycache__/*" ".git/*" \
            "ml_classifier/*" "stage2_rms_assistant/*" "evaluation/*" \
            "README.md" "requirements.txt" "Dockerfile" "deploy/*"

# 2. The Space's own README (settings) and requirements
hf upload <user>/<space> deploy/hf-space/README.md README.md --repo-type space
hf upload <user>/<space> deploy/hf-space/requirements.txt requirements.txt --repo-type space
```
- `vector_store/` (the AI's document index) and `documents/` are uploaded; the AI needs them.
- `ml_classifier/` (old ML experiment, 2.2 GB of models), `stage2_rms_assistant/` (Stage 2 planning
  notes) and `evaluation/` (test scripts) are left out: the running app doesn't use them.
- `.env` and `*.pem` are excluded. **Never upload them.** The keys come from Step 2.
- On Windows PowerShell, put each command on one line (remove the `\` line breaks).

## Step 5 — Wait for the build, then check
- The Space page shows **Building** (about 5–10 minutes the first time), then **Running**.
  **Logs** (top of the Space page) should end with:
  ```
  [warm-up] embedding model ready, cross-encoder ready
  Uvicorn running on http://0.0.0.0:7860
  ```
- Links:
  - Student app: `https://<user>-<space>.hf.space`
  - Admin portal: `https://<user>-<space>.hf.space/admin/`
  - The Space page (`huggingface.co/spaces/<user>/<space>`) shows the same app in a frame.
- Test: type "attendance" (notices appear), submit a NeoColab request, open `/admin/` → AI Test Console.

## Updating
- Code or documents changed: run the Step 4 commands again. Each upload rebuilds the Space.
- After changing documents, re-ingest locally first (`python -m ingestion.embedder --folder documents/ --reset -y`)
  so the uploaded `vector_store/` matches.

## Things to know
- **Sleeps after ~48 h without visits.** The next visit wakes it (1–2 minutes). Open it once before a demo.
- **Storage is temporary.** Analytics, notice and FAQ edits, and admin uploads are lost on every restart
  or rebuild. Make lasting changes locally and upload again.
- **Public link = public Gemini quota.** The RMS form allows 200 requests/hour per visitor and the chatbot
  uses `CHAT_RATE_LIMIT`. Keep the key pool (`GEMINI_API_KEYS`) for failover.
- **Harmless log lines:** the `google.generativeai` end-of-support warning, and ChromaDB's
  `Failed to send telemetry event` (nothing is sent).
- This uses a Gradio Space to host a FastAPI app. If Hugging Face ever stops the Space for that reason,
  fall back to the laptop tunnel in `docs/DEPLOY.md` (Option B).

## If something goes wrong
| Symptom | Fix |
|---|---|
| Build error mentioning `gradio` or `fastapi` versions | Make sure step 2 of the upload ran (the Space must use `deploy/hf-space/requirements.txt`). |
| Space says "Runtime error", log shows `GEMINI_API_KEY` | Add the secrets (Step 2), then **Settings → Factory rebuild**. |
| Every answer says the documents don't cover it | `vector_store/` wasn't uploaded. Check the Space's **Files** tab, then upload again. |
| Admin portal rejects the key | Use the `ADMIN_API_KEY` value from the Space secrets, not your local one. |
| `[warm-up] … cross-encoder FAILED` | Model download failed. Restart the Space (**Settings → Restart**). |
