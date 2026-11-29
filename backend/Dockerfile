# Production image for the API. Render builds this from the backend/ folder.

# Same Python as development and CI. "slim" = Debian without extras (~50 MB base).
FROM python:3.13-slim

# Don't write .pyc files; print logs immediately (no buffering), so Render shows them live;
# don't keep pip's download cache inside the image.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install dependencies BEFORE copying the code. Docker caches each step: if only the code
# changes, this slow step is reused and rebuilds take seconds instead of minutes.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Run as a normal user, not root: if the app were ever compromised, the attacker
# would not have root inside the container.
RUN useradd --create-home --uid 10001 appuser
USER appuser

# Render tells the app which port to use through $PORT; default to 8000 elsewhere.
EXPOSE 8000
CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
