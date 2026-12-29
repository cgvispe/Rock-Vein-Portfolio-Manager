FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --require-hashes --only-binary :all: -r requirements.txt
COPY cartera ./cartera
COPY alembic.ini ./
COPY migrations ./migrations
# Aquí se monta el volumen de claves. El número de usuario va fijo para que siga siendo suyo.
RUN useradd --system --uid 10001 app && install -d -o app -m 700 /ajustes
USER app
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn cartera.asgi:app --host 0.0.0.0 --port ${PORT:-8000}"]
