FROM ghcr.io/astral-sh/uv:0.9.18 AS uv
FROM python:3.12-slim
COPY --from=uv /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=never \
    TRADEMORI_HOST=0.0.0.0 TRADEMORI_NO_BROWSER=1
WORKDIR /app
RUN useradd --create-home --uid 10001 trademori \
    && install -d -m 0700 -o 10001 /app/data
COPY requirements.txt ./
RUN uv pip install --system --no-cache -r requirements.txt
COPY app.py ./
COPY trademori ./trademori
COPY web ./web
COPY tests ./tests
USER trademori
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=3).close()"]
CMD ["uv", "run", "--no-project", "--python", "/usr/local/bin/python", "python", "app.py"]
