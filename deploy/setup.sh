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
# Ubuntu installs security updates by itself every day. Some need a restart: at 02:30 UTC, well before the weekly run.
printf 'Unattended-Upgrade::Automatic-Reboot "true";\nUnattended-Upgrade::Automatic-Reboot-Time "02:30";\n' | sudo install -m 644 /dev/stdin /etc/apt/apt.conf.d/52radar
# Only with the key, never as root.
printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin no\nX11Forwarding no\n' | sudo install -m 644 /dev/stdin /etc/ssh/sshd_config.d/10-radar.conf
sudo sshd -t && sudo systemctl try-reload-or-restart ssh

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
# The proxy has no right to read other users' files, so these belong to its own user.
sudo chown -R root:root certs; sudo chmod 755 certs; sudo chmod 644 certs/server.crt; sudo chmod 600 certs/server.key

mkdir -p acme; chmod 755 acme

echo "== 4. Build (the first time takes a few minutes)"
sudo docker compose pull -q db proxy || echo "Docker Hub is busy: keeping the images that are here"
sudo docker compose build -q --pull || sudo docker compose build -q

echo "== 5. Data"
sudo docker compose up -d --wait db
if [ -s move/radar.db ]; then
  chmod 755 move; chmod 644 move/radar.db
  # Before any worker starts, so that no finished week is done and paid for again.
  sudo docker compose run --rm --no-deps -v "$PWD/move:/move:ro" web load /move/radar.db && rm -rf move
fi

echo "== 6. Start"
sudo docker compose up -d --wait --wait-timeout 180 web proxy
# The proxy keeps the settings file it started with, and an update puts a new file in its place. Hand it over, if it is sound.
sum() { sha256sum | cut -d' ' -f1; }
if [ "$(sudo docker compose exec -T proxy cat /etc/nginx/conf.d/default.conf </dev/null | sum)" != "$(sum < deploy/nginx.conf)" ]; then
  sudo docker compose run --rm --no-deps -T proxy nginx -t -q </dev/null
  sudo docker compose up -d --wait --no-deps --force-recreate proxy
fi
sudo docker compose up -d
sudo docker image prune -f >/dev/null
sudo docker builder prune -af --max-used-space 5GB >/dev/null || true   # every update leaves some behind; in a year that would fill the disk

echo "== 7. A backup every night, kept for 14 days"
mkdir -p ~/backups
printf '#!/bin/sh\n%s/deploy/backup.sh\n' "$PWD" | sudo tee /etc/cron.daily/radar-backup >/dev/null
sudo chmod 755 /etc/cron.daily/radar-backup
chmod 700 deploy/backup.sh deploy/refresh.sh && deploy/backup.sh
# Every Sunday: the security updates inside the containers.
printf '#!/bin/sh\n%s/deploy/refresh.sh\n' "$PWD" | sudo tee /etc/cron.weekly/radar-refresh >/dev/null
sudo chmod 755 /etc/cron.weekly/radar-refresh

sudo docker compose ps --format 'table {{.Service}}\t{{.Status}}'
curl -skf -o /dev/null --retry 5 --retry-all-errors "https://localhost/api/health" || { echo "The site does not answer: sudo docker compose logs proxy web"; exit 1; }
openssl x509 -in certs/server.crt -noout -issuer | grep -q "Let's Encrypt" ||
  { echo "Self-made certificate. Its fingerprint, to compare with what the browser shows:"; openssl x509 -in certs/server.crt -noout -fingerprint -sha256; }
echo "Ready: https://$address/"
