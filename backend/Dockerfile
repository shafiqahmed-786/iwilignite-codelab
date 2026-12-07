# Build context: project root (see docker-compose.yml and Render Docker deploy).
# Layout in image: /app/app (backend code), /app/tasks (task definitions).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    TASKS_DIR=/app/tasks DATABASE_URL=sqlite:////app/data/codelab.db \
    PORT=8000 RUN_MIGRATIONS=false
WORKDIR /app
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --uid 10001 --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /app/data && chown -R appuser:appuser /app
COPY backend/app ./app
COPY backend/alembic.ini ./alembic.ini
COPY backend/alembic ./alembic
COPY tasks /app/tasks
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --retries=5 \
  CMD python -c "import os,urllib.request,json; p=os.environ.get('PORT','8000'); d=json.load(urllib.request.urlopen(f'http://127.0.0.1:{p}/api/health', timeout=3)); assert d.get('status')=='ok', d"
CMD ["python", "-m", "app.start"]
