FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

RUN pip install --no-cache-dir uv
COPY pyproject.toml README.md requirements-api.txt requirements-institutional.txt ./
COPY vmt_intelligence ./vmt_intelligence
RUN uv pip install --system . -r requirements-institutional.txt \
    && useradd --create-home --uid 10001 appuser \
    && mkdir -p /data/documents /data/index \
    && chown -R appuser:appuser /data /app

ENV VMT_DOCUMENTS=/data/documents \
    VMT_INDEX=/data/index/index.sqlite3 \
    VMT_API_DOCS=0

USER appuser
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/health', timeout=3)" || exit 1
CMD ["uvicorn", "vmt_intelligence.api.app:app", "--host", "0.0.0.0", "--port", "8765", "--workers", "1"]
