FROM python:3.11-slim
ENV PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
    PADDLE_PDX_DISABLE_DEV_MODEL_WL=True PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir paddlepaddle==3.2.2 paddleocr==3.3.2 'paddlex==3.3.13' 'numpy<2' 'fastapi>=0.116,<1' 'uvicorn>=0.35,<1'
WORKDIR /app
RUN --mount=type=bind,source=.,target=/build python /build/weights.py
COPY server.py .
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8080"]
