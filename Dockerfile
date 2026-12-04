FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    ONNX_MODEL_PATH=/models/deepfake_model_int8.onnx

WORKDIR /app

# Runtime libraries for audio decoding and scientific Python packages.
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN python -m pip install --upgrade pip \
    && pip install -r requirements.txt

COPY server.py voice_guard.py enterprise_billing.py ./

# The ONNX weights are mounted at runtime, not copied into the image.
RUN mkdir -p /models \
    && useradd --create-home --uid 10001 veracust \
    && chown -R veracust:veracust /app /models
USER veracust

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)" || exit 1

CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000"]
