#!/usr/bin/env bash
# Security updates inside the containers. Runs by itself every Sunday; the program and its libraries stay the same version.
# If the site does not come up healthy on the new images, it goes back to the ones it had.
set -euo pipefail
cd "$(dirname "$0")/.."
images=(radar-app radar-runner nginx:1.30-alpine postgres:17-alpine)
old() { echo "radar-old:$(echo "$1" | tr ':/' '--')"; }
up() { sudo docker compose up -d --wait --wait-timeout 180 db web proxy && sudo docker compose up -d --no-build; }

for i in "${images[@]}"; do sudo docker tag "$i" "$(old "$i")"; done
if ! { sudo docker compose pull -q db proxy && sudo docker compose build -q --pull web builders && up; }; then
  echo "The update failed. Going back to the images from before."
  for i in "${images[@]}"; do sudo docker tag "$(old "$i")" "$i"; done
  up; exit 1
fi
sudo docker image prune -f >/dev/null
sudo docker builder prune -af --max-used-space 5GB >/dev/null || true
