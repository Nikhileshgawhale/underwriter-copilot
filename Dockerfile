# ── Stage 1: build the Angular review console ─────────────────────
FROM node:20-alpine AS ui
WORKDIR /ui
COPY angular-ui/package.json angular-ui/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY angular-ui/ ./
RUN npx ng build

# ── Stage 2: Python API + Tesseract OCR ───────────────────────────
FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY src/ ./src/
COPY samples/ ./samples/
COPY --from=ui /ui/dist/underwriter-copilot/browser ./ui
ENV UI_DIR=/app/ui PYTHONUNBUFFERED=1
RUN useradd --create-home app
USER app
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/api/health')" || exit 1
CMD ["uvicorn", "src.api:app", "--host", "0.0.0.0", "--port", "8000"]
