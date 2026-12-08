# UniAssist AI — Docker image for any container host with at least 1 GB RAM (Cloud Run, a VM, …).
# Measured in this image: ~400 MB idle, ~840 MB peak (PyTorch +
# embedding model + cross-encoder + ChromaDB), so 512 MB plans (Render free/Starter) are too small.

FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# OCR tools are only used when an admin uploads a scanned PDF.
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr poppler-utils \
    && rm -rf /var/lib/apt/lists/*

# Hugging Face Spaces runs the container as user 1000; the app writes logs/,
# notices and the vector store, so everything lives in that user's home.
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    HF_HOME=/home/user/.cache/huggingface
WORKDIR /home/user/app

# CPU-only PyTorch first: the default Linux wheel bundles CUDA (+4 GB image, more RAM).
# (+cpu build from PyTorch's index; its dependencies still come from PyPI.)
RUN pip install --user "torch==2.5.1+cpu" --extra-index-url https://download.pytorch.org/whl/cpu

COPY --chown=user requirements.txt .
RUN pip install --user -r requirements.txt

# Download both models at BUILD time, then run fully offline (no Hugging Face calls,
# no startup delay). Same models as local: all-MiniLM-L6-v2 + ms-marco-MiniLM-L-6-v2.
RUN python -c "from sentence_transformers import SentenceTransformer, CrossEncoder; \
SentenceTransformer('all-MiniLM-L6-v2'); \
CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2')"

COPY --chown=user . .
RUN mkdir -p logs

ENV HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    API_HOST=0.0.0.0 \
    PORT=7860

# The app listens on $PORT (Cloud Run, Render, Azure … set it), or on API_PORT if that is set.
EXPOSE 7860

# Secrets are NOT baked in: set GEMINI_API_KEY / GEMINI_API_KEYS / ADMIN_API_KEY
# as environment variables on the host (Cloud Run: service → Variables & Secrets).
CMD ["python", "run.py"]
