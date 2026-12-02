#!/bin/bash
# One-time setup for the BidBridge server (Ubuntu 24.04 on Azure).
#
#   bash deploy/setup.sh <dns name>
#   example: bash deploy/setup.sh bidbridge-uiuc.northcentralus.cloudapp.azure.com
#
# Safe to run again. It doesn't touch the database or an .env that already exists.
set -e

HOST="$1"
if [ -z "$HOST" ]; then
  echo "Usage: bash deploy/setup.sh <dns name>"
  exit 1
fi
APP="$HOME/bidbridge"
IP=$(curl -s https://api.ipify.org || true)
cd "$APP"

echo "== 1. System packages"
sudo apt-get update
sudo DEBIAN_FRONTEND=noninteractive apt-get -y upgrade
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv python3-pip nginx certbot python3-certbot-nginx sqlite3 git fail2ban
# Cron times (the 8 AM refresh) use this time zone.
sudo timedatectl set-timezone America/Chicago

echo "== 2. Swap file (2 GB), so big installs and MiniLM don't run out of memory"
if [ ! -f /swapfile ]; then
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
fi

echo "== 3. Python packages (PyTorch is the CPU-only build, about 200 MB)"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt gunicorn
.venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv/bin/pip install -r requirements-embed.txt

echo "== 4. Settings file (.env)"
if [ ! -f .env ]; then
  SECRET=$(.venv/bin/python -c "import secrets; print(secrets.token_urlsafe(50))")
  cat > .env <<ENV
DJANGO_SECRET_KEY=$SECRET
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=$HOST,$IP,localhost,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=https://$HOST
# nginx sends http to https, so Django doesn't need to.
DJANGO_SSL_REDIRECT=False

# Fill these two in yourself:  nano ~/bidbridge/.env
SAM_API_KEY=
GROQ_API_KEY=

SAM_DAILY_CALL_CAP=8
GROQ_MODEL=openai/gpt-oss-20b
AI_BASE_URL=
SAM_EXTRACT_URL=
SITE_URL=https://$HOST
EMAIL_HOST=
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=
DEFAULT_FROM_EMAIL=
ENV
  chmod 600 .env
  echo "Made .env. Add your keys with: nano ~/bidbridge/.env"
else
  echo ".env already exists. Leaving it alone."
fi

echo "== 5. Web server (gunicorn behind nginx)"
sudo cp deploy/bidbridge.service /etc/systemd/system/bidbridge.service
sudo systemctl daemon-reload
sudo systemctl enable bidbridge
sed -e "s/HOSTNAME/$HOST/" -e "s/IPADDRESS/$IP/" deploy/nginx.conf | sudo tee /etc/nginx/sites-available/bidbridge > /dev/null
sudo ln -sf /etc/nginx/sites-available/bidbridge /etc/nginx/sites-enabled/bidbridge
sudo rm -f /etc/nginx/sites-enabled/default
# Don't tell visitors the nginx version.
sudo sed -i 's/# server_tokens off;/server_tokens off;/' /etc/nginx/nginx.conf
# nginx needs to reach the static files inside this home folder.
chmod o+x "$HOME" "$APP"
sudo nginx -t
sudo systemctl reload nginx

echo "== 6. fail2ban: block an IP for 1 hour after 5 failed SSH logins in 10 minutes"
# Ubuntu 24.04 names the service ssh.service, but fail2ban looks for sshd.service by default.
printf '[sshd]\nenabled = true\nbackend = systemd\njournalmatch = _SYSTEMD_UNIT=ssh.service\nmaxretry = 5\nfindtime = 10m\nbantime = 1h\n' \
  | sudo tee /etc/fail2ban/jail.d/bidbridge.local > /dev/null
sudo systemctl restart fail2ban

echo "== 7. Daily refresh at 8:00 AM Central"
( crontab -l 2>/dev/null | grep -v refresh_jobs ; \
  echo "0 8 * * * cd $APP && .venv/bin/python manage.py refresh_jobs >> $HOME/refresh.log 2>&1" ) | crontab -

echo
echo "Setup done. Next:"
echo "  1. Copy the database from your PC (scp)."
echo "  2. Add your keys:  nano ~/bidbridge/.env"
echo "  3. Run:  bash deploy/start.sh"
