# Imaginea aplicatiei pentru Raspberry Pi (arm64) — merge si pe x86.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FLASK_APP=app

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

EXPOSE 8000
# Ca Procfile-ul de pe Railway: migrari + user admin (idempotent), apoi gunicorn.
# Pi 4: 2 workeri x 4 threaduri ajung cu prisosinta pentru un singur utilizator.
CMD ["bash", "-c", "flask db upgrade && flask init-user && exec gunicorn 'app:create_app()' --bind 0.0.0.0:${PORT:-8000} --workers 2 --worker-class gthread --threads 4 --timeout 300 --access-logfile -"]
