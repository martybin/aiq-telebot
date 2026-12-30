FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY chatty/ chatty/
USER 65532:65532
CMD ["python", "-B", "-m", "chatty"]
