#!/usr/bin/env bash
# Put Research Radar on a server, or update it there. From the project folder, in Git Bash:
#   deploy/send.sh ADDRESS KEYFILE          the first time also sends the weeks made on this computer
# The Snowflake settings go straight from this computer's settings into a private file on the server. They are never shown.
set -euo pipefail
cd "$(dirname "$0")/.."
address=${1:?which address?}; key=${2:?which key file?}; user=${3:-ubuntu}
go() { ssh -i "$key" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15 -o ServerAliveInterval=20 "$user@$address" "$@"; }

go 'umask 077; mkdir -p ~/research-radar/deploy; . /etc/os-release; echo "$PRETTY_NAME, $(nproc) cores, $(free -g | awk "/Mem/{print \$2+1}") GB"'
tar -cz --exclude='__pycache__' --exclude='*.env' radar web content deploy docker-compose.yml requirements.txt .dockerignore | go 'cd ~/research-radar && rm -rf radar web content && tar -xz'
[ -s deploy/password.env ] && go 'umask 077; cat > ~/research-radar/deploy/password.env' < deploy/password.env
python -m radar.settings_for_server | go 'umask 077; cat > ~/research-radar/deploy/snowflake.env'
if ! go 'sudo docker volume inspect research-radar_db >/dev/null 2>&1'; then
  copy=$(mktemp -d); trap 'rm -rf "$copy"' EXIT
  python - "$copy/radar.db" <<'P'
import sqlite3, sys
a, b = sqlite3.connect("file:data/radar.db?mode=ro", uri=True), sqlite3.connect(sys.argv[1])
a.backup(b); b.execute("PRAGMA journal_mode=DELETE"); b.close()
P
  go 'umask 077; mkdir -p ~/research-radar/move; cat > ~/research-radar/move/radar.db' < "$copy/radar.db"
fi
go "bash ~/research-radar/deploy/setup.sh $address"
