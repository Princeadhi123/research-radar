#!/usr/bin/env bash
# A trusted certificate from Let's Encrypt, so that browsers show no warning. Run once on the server, after setup.sh:
#   bash deploy/certificate.sh ADDRESS [test]       with "test" it only tries, and changes nothing
# Running it accepts Let's Encrypt's terms, and the address appears in a public list of certificates.
# For a plain IP address a certificate lasts six days. Certbot looks twice a day and renews it in time; certbot then runs this script
# again as its hook, which hands the new certificate to the proxy. Until the first one arrives, the self-made one stays in use.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"

if [ -n "${RENEWED_LINEAGE:-}" ]; then   # called by certbot, as root
  cd "$here"
  [ "$(openssl x509 -in "$RENEWED_LINEAGE/fullchain.pem" -noout -pubkey)" = "$(openssl pkey -in "$RENEWED_LINEAGE/privkey.pem" -pubout)" ]
  install -m 600 "$RENEWED_LINEAGE/privkey.pem" certs/.key
  install -m 644 "$RENEWED_LINEAGE/fullchain.pem" certs/.crt
  mv certs/.key certs/server.key; mv certs/.crt certs/server.crt
  docker compose exec -T proxy nginx -t -q && docker compose exec -T proxy nginx -s reload
  exit
fi

address=${1:?which address?}
case $address in *[!0-9.]*) for=(-d "$address") ;; *) for=(--ip-address "$address" --preferred-profile shortlived) ;; esac
command -v /snap/bin/certbot >/dev/null || sudo snap install --classic certbot
ask=(/snap/bin/certbot certonly --non-interactive --agree-tos --register-unsafely-without-email --webroot --webroot-path "$here/acme" "${for[@]}")
if [ "${2:-}" = test ]; then sudo "${ask[@]}" --dry-run; exit; fi
sudo "${ask[@]}" --cert-name radar --deploy-hook "bash $here/deploy/certificate.sh"
