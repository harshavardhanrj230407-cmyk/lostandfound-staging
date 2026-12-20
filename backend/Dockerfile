FROM python:3.13.15-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir -r requirements.txt \
    && groupadd --system --gid 10001 findit \
    && useradd --system --uid 10001 --gid findit --create-home findit \
    && mkdir -p /app/private_uploads \
    && chown -R findit:findit /app
COPY --chown=findit:findit app ./app

EXPOSE 8000
USER findit
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=4)" || exit 1
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips=${FINDIT_TRUSTED_PROXIES:-127.0.0.1}"]
