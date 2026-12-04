#!/bin/sh
# Apply database migrations, then start the production web server.
set -e

python manage.py migrate --noinput

# WEB_CONCURRENCY (number of worker processes) is read by gunicorn; default 3.
exec gunicorn EMS_Styled.wsgi:application \
    --bind "0.0.0.0:${PORT:-8000}" \
    --workers "${WEB_CONCURRENCY:-3}" \
    --access-logfile - \
    --error-logfile -
