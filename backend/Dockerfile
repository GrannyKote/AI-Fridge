FROM python:3.12-slim-bookworm

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-rus tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app
ARG ENABLE_APPEARANCE=0
ENV PD_APPEARANCE_MODEL=/opt/pd-models/mobilenetv2-12.onnx
COPY requirements-appearance.txt install_appearance.py ./
RUN if [ "$ENABLE_APPEARANCE" = "1" ]; then \
        pip install --no-cache-dir -r requirements-appearance.txt \
        && python install_appearance.py "$PD_APPEARANCE_MODEL" \
        && cp /usr/share/common-licenses/Apache-2.0 /opt/pd-models/LICENSE; \
    fi
COPY repair_schema.py .
COPY send_push.py .
COPY docker-entrypoint.sh .
COPY docker_healthcheck.py .
COPY wait_for_db.py .
COPY dedupe_alembic_version.py .
RUN sed -i 's/\r$//' docker-entrypoint.sh && chmod +x docker-entrypoint.sh

EXPOSE 8000

# Перед запуском API схема доводится до последней ревизии.
CMD ["sh", "docker-entrypoint.sh"]
