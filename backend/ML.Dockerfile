FROM python:3.12-slim-bookworm

WORKDIR /srv/ml
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1 \
    PD_APPEARANCE_MODEL=/opt/pd-models/mobilenetv2-12.onnx

COPY requirements-appearance.txt ./
RUN pip install --no-cache-dir -r requirements-appearance.txt \
        Pillow==13.0.0 fastapi==0.141.1 uvicorn==0.52.2 \
    && mkdir -p /opt/pd-models \
    && cp /usr/share/common-licenses/Apache-2.0 /opt/pd-models/LICENSE

COPY app/services/appearance.py ./app/services/appearance.py
COPY app/services/receipt_bounds.py ./app/services/receipt_bounds.py
COPY ml_service.py ./
USER 65534:65534
CMD ["python", "-m", "uvicorn", "ml_service:app", "--host", "0.0.0.0", "--port", "8081", "--workers", "1", "--no-access-log", "--no-proxy-headers", "--limit-concurrency", "8", "--backlog", "8", "--timeout-keep-alive", "2", "--timeout-graceful-shutdown", "5"]
