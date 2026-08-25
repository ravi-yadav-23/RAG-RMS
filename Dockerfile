FROM python:3.10-slim

WORKDIR /app

# Install system build dependencies required by PyMuPDF / ChromaDB
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt-get/lists/*

# Copy requirements and install Python packages
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application files
COPY . .

# Environment defaults for production container
ENV API_HOST=0.0.0.0
ENV API_PORT=7860
ENV HF_HUB_OFFLINE=0
ENV TRANSFORMERS_OFFLINE=0

# Expose port (default 7860 for HF Spaces, or set API_PORT in environment)
EXPOSE 7860

# Command to start the production FastAPI server
CMD ["python", "run.py"]
