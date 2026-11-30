FROM python:3.14-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Africa/Casablanca HOME=/home/attendo

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates libegl1 libgl1 libgles2 libglib2.0-0 libgomp1 libportaudio2 tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --home-dir /home/attendo --uid 10001 attendo

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

USER 10001
RUN python - <<'PY'
from pathlib import Path

from flask import Flask
from liveness import moteur

app = Flask(__name__)
app.config["LIVENESS_MODEL"] = Path("assets/face_landmarker.task").resolve()
with app.app_context():
    _, detector, _ = moteur()
    detector.close()
PY

CMD ["sh", "-c", "exec gunicorn --workers 1 --threads 4 --bind 0.0.0.0:${PORT:-10000} --access-logfile - 'app:create_app()'"]
