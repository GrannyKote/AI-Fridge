FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 HF_HOME=/tmp/hf \
    OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir --only-binary=:all: \
    fastapi==0.141.1 uvicorn==0.52.2 faster-whisper==1.2.1 \
    ctranslate2==4.9.1 av==16.0.1 numpy==2.5.4 onnxruntime==1.32.0
COPY app/services/speech_contract.py ./app/services/
COPY tools/whisper_server.py ./tools/
USER 65534:65534
CMD ["python", "-m", "uvicorn", "tools.whisper_server:app", "--host", "0.0.0.0", "--port", "8090", "--workers", "1", "--no-access-log", "--no-proxy-headers", "--limit-concurrency", "12"]
