#!/bin/bash
# Start or restart the site after setup, a code update, or a new database.
#
#   bash deploy/start.sh
set -e
cd "$HOME/bidbridge"

if [ ! -f db.sqlite3 ]; then
  echo "No db.sqlite3 yet. Copy it from your PC first."
  exit 1
fi
if grep -q "^GROQ_API_KEY=$" .env; then
  echo "Note: GROQ_API_KEY is empty, so summaries will be the basic kind."
fi

.venv/bin/python manage.py migrate
.venv/bin/python manage.py collectstatic --noinput
sudo systemctl restart bidbridge
sleep 2
sudo systemctl reload nginx

HOST=$(grep "^SITE_URL=" .env | sed -e 's#SITE_URL=https://##')
# Check over HTTPS, since plain http only redirects (301) once certbot has run.
CODE=$(curl -s -o /dev/null -w "%{http_code}" --resolve "$HOST:443:127.0.0.1" "https://$HOST/")
if [ "$CODE" = "000" ]; then
  # No HTTPS yet (before certbot), so check plain http.
  CODE=$(curl -s -o /dev/null -w "%{http_code}" -H "Host: $HOST" http://127.0.0.1/)
fi
if [ "$CODE" = "200" ]; then
  echo "The site is up (HTTP 200)."
else
  echo "The site answered HTTP $CODE. See: sudo journalctl -u bidbridge -n 50"
fi
