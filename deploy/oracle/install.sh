#!/usr/bin/env bash
# Installation en une commande sur Ubuntu 22.04/24.04 (Oracle Always Free Ampere A1, arm64).
# Usage, depuis le dépôt copié sur la VM :
#   sudo bash deploy/oracle/install.sh
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Relancer avec sudo : sudo bash deploy/oracle/install.sh" >&2
  exit 1
fi

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
APP_DIR="/opt/sonfack-sfk"
ENV_FILE="${APP_DIR}/deploy/oracle/.env"

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y ca-certificates curl gnupg iptables-persistent rsync

if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker

# Oracle Ubuntu bloque souvent 80/443 dans iptables, en plus de la liste de sécurité OCI.
iptables -C INPUT -p tcp --dport 80 -j ACCEPT 2>/dev/null || iptables -I INPUT -p tcp --dport 80 -j ACCEPT
iptables -C INPUT -p tcp --dport 443 -j ACCEPT 2>/dev/null || iptables -I INPUT -p tcp --dport 443 -j ACCEPT
netfilter-persistent save || true

mkdir -p "${APP_DIR}"
if [[ "${ROOT}" != "${APP_DIR}" ]]; then
  rsync -a --delete \
    --exclude '.git' \
    --exclude 'data/klines' \
    --exclude 'desktop/node_modules' \
    --exclude 'desktop/dist' \
    "${ROOT}/" "${APP_DIR}/"
fi

mkdir -p "${APP_DIR}/deploy/oracle/data/runtime"
chmod 700 "${APP_DIR}/deploy/oracle/data/runtime"

if [[ ! -f "${ENV_FILE}" ]]; then
  umask 077
  cat > "${ENV_FILE}" <<'EOF'
TRADING_MODE=DEMO
PYTHONPATH=/app/src
PORT=10000
BINANCE_API_KEY=
BINANCE_API_SECRET=
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
DASHBOARD_PASSWORD=
HEALTHCHECKS_URL=
DOMAIN=
EOF
  chmod 600 "${ENV_FILE}"
  echo
  echo "Fichier secret créé : ${ENV_FILE}"
  echo "Renseignez les clés, puis relancez : sudo bash ${APP_DIR}/deploy/oracle/install.sh"
  exit 2
fi

chmod 600 "${ENV_FILE}"
# shellcheck disable=SC1090
set -a
source "${ENV_FILE}"
set +a

if [[ -z "${DASHBOARD_PASSWORD:-}" ]]; then
  echo "DASHBOARD_PASSWORD est vide dans ${ENV_FILE}" >&2
  exit 2
fi

DOMAIN_VALUE="${DOMAIN:-}"
CADDY="${APP_DIR}/deploy/oracle/Caddyfile"
if [[ -n "${DOMAIN_VALUE}" ]]; then
  cat > "${CADDY}" <<EOF
${DOMAIN_VALUE} {
  encode gzip
  reverse_proxy bot:10000
}
EOF
else
  cat > "${CADDY}" <<'EOF'
:80 {
  encode gzip
  reverse_proxy bot:10000
}
EOF
  echo "DOMAIN vide : le tableau de bord sera en HTTP. La PWA iPhone et les notifications exigent HTTPS."
fi

install -m 644 "${APP_DIR}/deploy/oracle/sonfack-sfk.service" /etc/systemd/system/sonfack-sfk.service
systemctl daemon-reload
systemctl enable sonfack-sfk.service

cd "${APP_DIR}/deploy/oracle"
docker compose up -d --build --remove-orphans
systemctl restart sonfack-sfk.service

echo
echo "SONFACK SFK est installé et redémarre tout seul."
echo "Santé : curl -fsS http://127.0.0.1/healthz"
if [[ -n "${DOMAIN_VALUE}" ]]; then
  echo "Tableau de bord : https://${DOMAIN_VALUE}"
else
  echo "Tableau de bord : http://ADRESSE_IP_PUBLIQUE"
fi
