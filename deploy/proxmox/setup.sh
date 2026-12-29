#!/bin/sh
# Sets up the site inside a fresh Debian container: nginx, a clone of main, and a timer that updates it every 15 minutes.
# Run as root inside the container. Safe to run again.
set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq nginx-light git ca-certificates >/dev/null
id joburg >/dev/null 2>&1 || useradd --system --home-dir /srv/visit-joburg --shell /usr/sbin/nologin joburg
if [ ! -d /srv/visit-joburg/.git ]; then
    install -d -o joburg -g joburg /srv/visit-joburg
    su -s /bin/sh joburg -c "git clone --quiet --depth 1 --branch main https://github.com/nickjacksonza/Visit-Joburg.git /srv/visit-joburg"
fi
S=/srv/visit-joburg/deploy/proxmox
install -m 644 $S/nginx.conf /etc/nginx/sites-available/visit-joburg
install -m 644 $S/cache.conf /etc/nginx/conf.d/visit-joburg-cache.conf
ln -sf /etc/nginx/sites-available/visit-joburg /etc/nginx/sites-enabled/visit-joburg
rm -f /etc/nginx/sites-enabled/default
install -m 755 $S/update.sh /usr/local/bin/visit-joburg-update
cat >/etc/systemd/system/visit-joburg-update.service <<'EOF'
[Unit]
Description=Update the How To Visit Joburg site from GitHub
After=network-online.target
Wants=network-online.target
[Service]
Type=oneshot
User=joburg
ExecStart=/usr/local/bin/visit-joburg-update
EOF
cat >/etc/systemd/system/visit-joburg-update.timer <<'EOF'
[Unit]
Description=Update the How To Visit Joburg site every 15 minutes
[Timer]
OnBootSec=2min
OnUnitActiveSec=15min
[Install]
WantedBy=timers.target
EOF
nginx -t
systemctl daemon-reload
systemctl enable --now nginx visit-joburg-update.timer
systemctl reload nginx
echo "ready: $(git -c safe.directory=/srv/visit-joburg -C /srv/visit-joburg log -1 --format='%h %s')"
