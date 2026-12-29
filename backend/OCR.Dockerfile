FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
RUN mkdir -p /run/pd-ocr /models && chown 65532:0 /run/pd-ocr && chmod 0750 /run/pd-ocr
WORKDIR /opt/ocr
COPY ocr_service.py requirements-ocr.txt ./
CMD ["python", "-B", "ocr_service.py"]

# An isolated build context may supply a clean pip --target installation instead.
FROM base AS offline
COPY packages/ /usr/local/lib/python3.12/site-packages/
RUN python -m pip check && python -c 'import cv2, onnxruntime, rapidocr, PIL'
USER 65532:0

FROM base AS release
RUN python -m pip install --no-cache-dir -r requirements-ocr.txt \
    && rm -f /usr/local/lib/python3.12/site-packages/rapidocr/models/*.onnx \
    && python -m pip check && python -c 'import cv2, onnxruntime, rapidocr, PIL'
USER 65532:0
