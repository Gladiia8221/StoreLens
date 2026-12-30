FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng && rm -rf /var/lib/apt/lists/*
COPY requirements.txt constraints-tested.txt .
RUN pip install --no-cache-dir -r requirements.txt -c constraints-tested.txt
COPY storelens storelens
COPY static static
COPY fixtures fixtures
COPY benchmark benchmark
RUN groupadd --gid 10001 storelens && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin storelens && mkdir -p /app/data && chown -R storelens:storelens /app/data
ENV STORELENS_DATA_DIR=/app/data
USER 10001:10001
EXPOSE 8788
HEALTHCHECK --interval=15s --timeout=5s --retries=4 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8788/api/health',timeout=3)"
CMD ["uvicorn","storelens.app:app","--host","0.0.0.0","--port","8788"]
