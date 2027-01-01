FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends espeak-ng ffmpeg libreoffice-writer poppler-utils fonts-dejavu-core fonts-noto-core && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY AIQ/ AIQ/
RUN install -d -o 65532 -g 65532 -m 0700 /var/lib/aiq
USER 65532:65532
CMD ["python", "-B", "-m", "AIQ"]
