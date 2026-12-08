#!/usr/bin/env bash
# Render build step. Runs at build time, on a filesystem that does NOT
# survive to runtime except for what is baked into the image.
#
# Deliberately does not create accounts or write credentials: those are
# restored at process start by ph_host/bootstrap.py, because Render Free
# rebuilds the instance from the image on every cold start and anything
# written here at build time would be the only copy.
set -o errexit

pip install --upgrade pip
pip install -r requirements.txt

# Static files are baked into the image and served by WhiteNoise.
python manage.py collectstatic --no-input

# The module declares no model, so this only creates Django's own auth and
# session tables. On ephemeral SQLite it runs again on each cold start,
# which is why it must stay idempotent - it is.
python manage.py migrate --no-input
