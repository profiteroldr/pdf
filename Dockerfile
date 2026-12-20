# Kitap Tarama — tek imaj: web paneli + API + worker (OCR dahil).
# Aynı imaj iki rolde çalışır: "api" ve "worker" (bkz. docker-compose.yml).

# ---------------------------------------------------------------- 1) web paneli
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# ---------------------------------------------------------------- 2) sunucu
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    WEB_DIR=/app/web

# OCR dilleri (Türkçe, İngilizce, Almanca, Fransızca, Arapça). Başka dil için bu listeye ekleyin.
ARG OCR_LANGS="tur eng deu fra ara"
# INSTALL_DEV=1 yalnızca test imajı için (docker-compose.test.yml).
ARG INSTALL_DEV=0

RUN set -eux; \
    pkgs="tesseract-ocr"; \
    for l in $OCR_LANGS; do pkgs="$pkgs tesseract-ocr-$l"; done; \
    if [ "$INSTALL_DEV" = "1" ]; then pkgs="$pkgs fonts-dejavu-core"; fi; \
    apt-get update; \
    apt-get install -y --no-install-recommends $pkgs; \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/requirements.txt backend/requirements-dev.txt ./
RUN if [ "$INSTALL_DEV" = "1" ]; then pip install -r requirements-dev.txt; \
    else pip install -r requirements.txt; fi

COPY backend/ ./
COPY --from=web /web/dist /app/web
RUN chmod +x entrypoint.sh \
    && useradd --create-home --uid 1000 app \
    && mkdir -p /data && chown app:app /data
USER app

EXPOSE 8000
ENTRYPOINT ["./entrypoint.sh"]
CMD ["api"]
