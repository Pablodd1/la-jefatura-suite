FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    ca-certificates \
    curl \
    gnupg \
    git \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

COPY package.json package-lock.json* ./
RUN npm install --omit=dev --no-audit --no-fund

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt opencv-python-headless

COPY . .

RUN mkdir -p /app/seed_samples && cp -r /app/data/samples/. /app/seed_samples/ 2>/dev/null || true
RUN mkdir -p /app/data /app/data/camera_reports /app/data/call_recordings /app/data/tts_cache

ENV PORT=8931
ENV OPENBLAS_NUM_THREADS=1
ENV OMP_NUM_THREADS=1
ENV PYTHONIOENCODING=utf-8
ENV FIREBASE_SA_PATH=/app/data/chatbot-bi-front-desk-sa.json

EXPOSE 8931

CMD ["python", "scripts/start_cloud.py"]
