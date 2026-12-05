FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data/db \
    FILES_DIR=/data/files \
    BACKUP_DIR=/data/backups \
    DEBUG=0

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN SECRET_KEY=build-only python manage.py collectstatic --noinput \
 && useradd -u 1000 -m app \
 && mkdir -p /data/db /data/files /data/backups \
 && chown -R app /data

USER app
EXPOSE 8000
# gthread: ít tiến trình + nhiều luồng — hợp với SQLite và server nhỏ.
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 2 --threads 4 --worker-class gthread --timeout 120 --max-requests 2000 --max-requests-jitter 200 --access-logfile -"]
