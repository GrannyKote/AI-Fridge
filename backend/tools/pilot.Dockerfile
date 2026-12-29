FROM node:22-bookworm-slim AS ui
WORKDIR /ui
COPY frontend/app/package.json frontend/app/package-lock.json ./
RUN npm ci
COPY frontend/app/vite.config.js frontend/app/index.html ./
COPY frontend/app/public ./public
COPY frontend/app/src ./src
RUN node node_modules/vite/bin/vite.js build

FROM python:3.12-slim-bookworm
WORKDIR /srv/backend
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-rus tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt pgserver==0.1.4 httpx==0.29.0
COPY backend/app ./app
COPY backend/alembic ./alembic
COPY backend/alembic.ini backend/assign_pilot.py ./
COPY backend/tools/pilot_server.py ./tools/
COPY --from=ui /ui/dist /srv/static
ENV PYTHONPATH=/srv/backend:/srv/backend/tools HOME=/tmp
USER nobody
CMD ["python", "-B", "-c", "from pilot_server import run; run(container=True)"]
