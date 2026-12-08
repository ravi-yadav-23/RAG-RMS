# Deploying UniAssist AI (demo)

## How much memory it needs

Measured in the Docker image (Linux, 8 Dec 2026):

| State | RAM |
|---|---|
| Idle (models load on the first query) | ~400 MB |
| After a few queries | ~590 MB |
| Peak, 4 requests at once | ~840 MB |

Plan for **at least 1 GB** (2 GB to be safe). Startup takes ~30 s; an RMS-form answer takes 4–11 s.

- **Render free / Starter (512 MB):** too small, the process is killed.
- **Vercel:** serverless functions only, so it can't run this backend.
- **Hugging Face Docker Spaces:** no longer free (a PRO plan is needed to create one).

**Free option, no card: a Hugging Face *Gradio* Space on CPU basic. Steps: [`DEPLOY_HF_SPACE.md`](DEPLOY_HF_SPACE.md).**

## Option A — Google Cloud Run (recommended: always reachable, free tier)

Needs a Google Cloud account with billing enabled (a card is needed for verification). The free
tier (per month: 180,000 vCPU-seconds, 360,000 GiB-seconds, 2 million requests) covers a demo.
Cloud Run only bills while a request is running, and the instance stops when idle.

```bash
# once
gcloud auth login
gcloud config set project <your-project-id>
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com

# deploy (from the project folder) — builds the Dockerfile on Google's servers
gcloud run deploy uniassist --source . --region us-central1 \
  --memory 2Gi --cpu 1 --max-instances 1 --timeout 120 \
  --allow-unauthenticated \
  --set-env-vars CHAT_RATE_LIMIT=10/day,SESSION_MEMORY_PAIRS=3
```
Then set the secrets (Cloud Run → the service → **Edit & deploy new revision → Variables & Secrets**):
`GEMINI_API_KEY`, `GEMINI_API_KEYS`, `ADMIN_API_KEY` (a long random string: the admin portal is public).

- **Region:** `us-central1` is the safe choice for the free tier. `asia-south1` (Mumbai) is closer but
  check Google's current pricing page first.
- **`.gcloudignore` is required.** Without it gcloud skips everything in `.gitignore`, including
  `vector_store/` (the AI's documents), and the AI would answer "not covered" to everything.
  It also keeps `.env` and `*.pem` out of the upload.
- **`--max-instances 1`:** chatbot sessions and rate limits are kept in memory, so all requests
  must reach the same instance.
- **Cold start:** after ~15 min without visits the instance stops; the next visit takes ~30–60 s.
  Open the site once before a demo. (`--min-instances 1` removes this but is billed all the time.)
- **Temporary storage:** analytics logs and admin edits (notices, FAQs, uploads) are lost when the
  instance stops. Make lasting changes locally and deploy again.

## Option B — Public link from your own laptop (free, no card, 2 minutes)

Good for a live demo. The app runs on your laptop; a Cloudflare tunnel gives it a public `https://` link.
```bash
winget install --id Cloudflare.cloudflared      # once
python run.py                                    # start the app as usual (port 8000)
cloudflared tunnel --url http://localhost:8000   # prints https://<random>.trycloudflare.com
```
- Works only while the laptop is on and both commands are running.
- The link changes every time you start the tunnel.
- Anyone with the link can use it (and your Gemini quota); keep a strong `ADMIN_API_KEY`.

## Option C — Oracle Cloud Always Free VM (24/7, free, more setup)

The Always Free ARM VM (`VM.Standard.A1.Flex`, up to 4 OCPU / 24 GB RAM) runs the app with no
cold starts. Needs a card for sign-up verification; ARM capacity in Indian regions is often
"out of capacity" (retry or pick another region).

- The 1 GB AMD "micro" VM is too small (840 MB peak + the OS).
- ARM: change the PyTorch line in the `Dockerfile` to `pip install --user torch==2.5.1`
  (on ARM the normal PyPI wheel is already CPU-only; `+cpu` builds are for x86).
- On the VM: install Docker, copy the project (with `vector_store/`), create `.env`, then
  ```bash
  docker build -t uniassist .
  docker run -d --restart unless-stopped -p 80:7860 --env-file .env \
    -e API_HOST=0.0.0.0 -e API_PORT=7860 uniassist
  ```
  and open port 80 in the VCN security list and the VM firewall.

## Option D — Azure for Students (no card)

With a university e-mail, Azure for Students gives $100 credit without a card. Azure Container
Apps or App Service (container) with 2 GB RAM runs this image; it reads `PORT` automatically.

## Test the image locally
```bash
docker build -t uniassist .
docker run --rm -p 7860:7860 --env-file .env -e API_HOST=0.0.0.0 -e API_PORT=7860 uniassist
docker stats            # in another terminal: shows the container's memory
```
Open http://localhost:7860. (`-e API_PORT=7860` overrides `API_PORT=8000` from `.env`.)

## Notes
- **Port:** the app listens on `API_PORT` if set, otherwise on `PORT` (Cloud Run, Render, Azure set it),
  otherwise 8000. The image sets `PORT=7860`.
- **Secrets are never in the image:** `.env` and `*.pem` are excluded by `.dockerignore` / `.gcloudignore`.
- The log shows `Failed to send telemetry event … capture() takes 1 positional argument` from ChromaDB.
  It is harmless (a version mismatch inside ChromaDB 0.5.3; nothing is sent).
- To fit 512 MB later, the models could run on ONNX Runtime instead of PyTorch (same models, about
  half the memory). That changes the retrieval stack, so `evaluation/retrieval_eval.py` must be re-run.
