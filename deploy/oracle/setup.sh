#!/usr/bin/env bash
# Set up the whole SATURN backend on one Ubuntu 24.04 server. Safe to run again.
#
#   sudo ./setup.sh /path/to/saturn.env
#
# saturn.env holds AUTHOR_HASH_KEY, OWNER_KEY and NEON_URL (see docs/DEPLOY.md).
# The server's address defaults to <public ip>.sslip.io, which needs no domain.
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "Run this with sudo."; exit 1; }
secrets=$(realpath "${1:?Usage: sudo ./setup.sh saturn.env}")
here=$(cd "$(dirname "$0")" && pwd)
cd / # the saturn account may not read the folder this was started from
app=/opt/saturn
conf=/etc/saturn/saturn.env

value() { sed -n "s/^$1=//p" "$secrets" | tail -1; }
author_key=$(value AUTHOR_HASH_KEY)
owner_key=$(value OWNER_KEY)
neon_url=$(value NEON_URL)
[[ -n $author_key && -n $owner_key && -n $neon_url ]] \
  || { echo "AUTHOR_HASH_KEY, OWNER_KEY and NEON_URL must all be set in $secrets."; exit 1; }
host=$(value SITE_HOST)
[[ -n $host ]] || host="$(curl -fsS4 --max-time 10 https://api.ipify.org).sslip.io"

echo "== Packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -yq git curl python3-venv postgresql-common iptables-persistent \
  debian-keyring debian-archive-keyring apt-transport-https
/usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y # Neon runs 18, Ubuntu ships an older one
if [[ ! -f /etc/apt/sources.list.d/caddy-stable.list ]]; then
  curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/gpg.key \
    | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
    > /etc/apt/sources.list.d/caddy-stable.list
fi
apt-get update -q
apt-get install -yq postgresql-18 caddy

echo "== Firewall"
# Oracle's Ubuntu image rejects everything except SSH, whatever the cloud console allows.
for port in 80 443; do
  iptables -C INPUT -p tcp --dport "$port" -j ACCEPT 2>/dev/null \
    || iptables -I INPUT 1 -p tcp --dport "$port" -j ACCEPT
done
netfilter-persistent save

echo "== Code"
id saturn &>/dev/null || useradd --system --create-home --home-dir /var/lib/saturn --shell /usr/sbin/nologin saturn
as_saturn() { sudo -u saturn -H "$@"; }
install -d -o saturn -g saturn "$app" /var/lib/saturn/models /var/lib/saturn/backups
[[ -d $app/.git ]] || as_saturn git clone -q --branch main https://github.com/kishanss4/saturn.git "$app"
[[ -x $app/.venv/bin/python ]] || as_saturn python3 -m venv "$app/.venv"
as_saturn "$app/.venv/bin/pip" install -q --index-url https://download.pytorch.org/whl/cpu torch
as_saturn "$app/.venv/bin/pip" install -q -e "$app/backend[models]"

echo "== Database"
# The database listens on this machine only. The saturn account signs in as itself, with no password.
sudo -u postgres psql -tAc "select 1 from pg_roles where rolname='saturn'" | grep -q 1 \
  || sudo -u postgres createuser saturn
fresh=no
if ! sudo -u postgres psql -tAc "select 1 from pg_database where datname='saturn'" | grep -q 1; then
  sudo -u postgres createdb --owner=saturn saturn
  fresh=yes
fi

echo "== Settings"
install -d -m 750 -o root -g saturn /etc/saturn
install -m 640 -o root -g saturn /dev/null "$conf"
cat > "$conf" <<EOF
DATABASE_URL=postgresql+psycopg://saturn@/saturn?host=/var/run/postgresql
AUTHOR_HASH_KEY=$author_key
OWNER_KEY=$owner_key
ALLOWED_HOSTS=["$host","127.0.0.1"]
DEVICE=cpu
MODEL_DIR=/var/lib/saturn/models
NEON_URL=$neon_url
EOF

if [[ $fresh == yes ]]; then
  echo "== Copying the data from Neon"
  dump=$(sudo -u saturn mktemp)
  { as_saturn pg_dump --format=custom --no-owner --no-acl --schema=public \
      --exclude-table-data='procrastinate_*' --file="$dump" "$neon_url" \
    && as_saturn pg_restore --clean --if-exists --no-owner --no-acl --single-transaction --dbname=saturn "$dump"; } \
    || { rm -f "$dump"; sudo -u postgres dropdb saturn; echo "The copy failed. Run setup again."; exit 1; }
  rm -f "$dump"
fi

echo "== Services"
install -m 755 "$here/update.sh" /usr/local/sbin/saturn-update
install -m 755 "$here/backup.sh" /usr/local/bin/saturn-backup
install -m 644 "$here"/*.service "$here"/*.timer /etc/systemd/system/
sed "s/SITE_HOST/$host/" "$here/Caddyfile" > /etc/caddy/Caddyfile
systemctl daemon-reload
systemctl start saturn-migrate
systemctl enable -q saturn-api saturn-worker
systemctl restart saturn-api saturn-worker
systemctl reload-or-restart caddy
systemctl enable -q --now saturn-update.timer saturn-backup.timer

echo "== Check"
for _ in {1..30}; do
  curl -fsS --max-time 5 "https://$host/api/health" && { echo; echo "Ready: https://$host"; exit 0; }
  sleep 4
done
echo "The API does not answer at https://$host yet. Are ports 80 and 443 open in the Oracle console?"
echo "Logs: journalctl -u saturn-api -u caddy -n 50"
exit 1
