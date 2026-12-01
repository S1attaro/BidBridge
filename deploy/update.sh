#!/bin/bash
# Get the newest code from GitHub and restart.
#
#   bash deploy/update.sh
set -e
cd "$HOME/bidbridge"
git pull
.venv/bin/pip install -r requirements.txt -r requirements-embed.txt
bash deploy/start.sh
