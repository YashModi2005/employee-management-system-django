FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Collect CSS/JS into /app/staticfiles. The key is a throwaway used only for
# this build step; the real one comes from the environment at run time.
RUN DJANGO_SECRET_KEY=build-only-not-secret DJANGO_DEBUG=False python manage.py collectstatic --noinput

# Run as an unprivileged user.
RUN useradd --create-home appuser && mkdir -p /app/backups && chown -R appuser /app
USER appuser

EXPOSE 8000
ENTRYPOINT ["sh", "/app/docker-entrypoint.sh"]
