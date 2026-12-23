#!/usr/bin/env bash
# Runs on the server (Ubuntu 24.04), started by send.sh. Safe to run again: it keeps passwords, certificate and data.
set -euo pipefail
cd "$(dirname "$0")/.."
address=${1:?give the public address of this server}
umask 077

echo "== 1. Programs"
if ! docker compose version >/dev/null 2>&1; then
  sudo apt-get update -qq
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq docker.io docker-compose-v2 docker-buildx fail2ban unattended-upgrades openssl >/dev/null
  sudo systemctl enable --now docker fail2ban >/dev/null 2>&1
fi

echo "== 2. Secrets (made here, never shown)"
touch .env; chmod 600 .env
has() { grep -q "^$1=." .env; }
put() { sed -i "/^$1=/d" .env; printf '%s=%s\n' "$1" "$2" >> .env; }
has POSTGRES_PASSWORD || put POSTGRES_PASSWORD "$(openssl rand -hex 24)"
has RADAR_SESSION_KEY || put RADAR_SESSION_KEY "$(openssl rand -hex 32)"
if [ -s deploy/password.env ]; then sed -i '/^RADAR_PASSWORD_HASH=/d' .env; tr -d '\r' < deploy/password.env >> .env; rm -f deploy/password.env; fi
has RADAR_PASSWORD_HASH || { echo "No password yet. On your own computer run: python -m radar.cli password"; exit 1; }
if [ -s deploy/snowflake.env ]; then sed -i '/^SNOWFLAKE_/d' .env; tr -d '\r' < deploy/snowflake.env >> .env; rm -f deploy/snowflake.env; fi

echo "== 3. Certificate"
if [ ! -s certs/server.crt ]; then
  mkdir -p certs
  case $address in *[!0-9.]*) name="DNS:$address" ;; *) name="IP:$address" ;; esac
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 825 -subj "/CN=$address" -addext "subjectAltName=$name" \
    -keyout certs/server.key -out certs/server.crt 2>/dev/null
fi

echo "== 4. Build (the first time takes a few minutes)"
sudo docker compose build -q

echo "== 5. Data"
sudo docker compose up -d --wait db
if [ -s move/radar.db ]; then
  chmod 755 move; chmod 644 move/radar.db
  # Before any worker starts, so that no finished week is done and paid for again.
  sudo docker compose run --rm --no-deps -v "$PWD/move:/move:ro" web load /move/radar.db && rm -rf move
fi

echo "== 6. Start"
sudo docker compose up -d --wait --wait-timeout 180 web proxy
sudo docker compose up -d
sudo docker image prune -f >/dev/null

echo "== 7. A backup every night, kept for 14 days"
mkdir -p ~/backups
printf '#!/bin/sh\n%s/deploy/backup.sh\n' "$PWD" | sudo tee /etc/cron.daily/radar-backup >/dev/null
sudo chmod 755 /etc/cron.daily/radar-backup
chmod 700 deploy/backup.sh && deploy/backup.sh

sudo docker compose ps --format 'table {{.Service}}\t{{.Status}}'
echo "Ready: https://$address/"
