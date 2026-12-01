# Deploying BidBridge

The live site runs on an Azure for Students Linux server (Ubuntu 24.04, Standard B2als_v2: 2 vCPUs, 4 GB),
with gunicorn behind nginx and a free Let's Encrypt HTTPS certificate.

| File | What it does |
|---|---|
| `setup.sh` | One-time setup: packages, swap, Python, `.env`, gunicorn service, nginx, 8 AM cron |
| `start.sh` | Migrate, collect static files, restart. Run after setup or a new database |
| `update.sh` | `git pull`, install packages, then `start.sh` |
| `bidbridge.service` | systemd service for gunicorn (2 workers on 127.0.0.1:8000) |
| `nginx.conf` | Serves `/static/` and passes everything else to gunicorn |

## Daily refresh

Cron runs `refresh_jobs` at 8:00 AM Central. It downloads the SAM.gov file, loads jobs, makes MiniLM
vectors for new jobs, and sends alerts. The log is `~/refresh.log`.

## Useful commands

```
sudo systemctl status bidbridge          # is the site running?
sudo journalctl -u bidbridge -n 50       # last 50 lines of the site's log
tail -n 50 ~/refresh.log                 # last refresh
bash deploy/update.sh                    # after pushing new code
```
