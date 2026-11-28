#!/bin/bash
# Haricot Pi setup, step 2: Docker + write-friendly system settings. Idempotent.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

echo "== Docker repository (official, Debian $(. /etc/os-release && echo "$VERSION_CODENAME"))"
sudo apt-get install -y -q ca-certificates curl >/dev/null
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt-get update -q >/dev/null

echo "== Install Docker Engine + compose plugin"
sudo apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin >/dev/null

echo "== Container logs: json-file, max 10 MB x 3 per container"
sudo mkdir -p /etc/docker
sudo tee /etc/docker/daemon.json >/dev/null <<'JSON'
{
  "log-driver": "json-file",
  "log-opts": { "max-size": "10m", "max-file": "3" }
}
JSON

echo "== System journal: persistent but capped at 100 MB"
sudo mkdir -p /etc/systemd/journald.conf.d
sudo tee /etc/systemd/journald.conf.d/50-haricot.conf >/dev/null <<'CONF'
[Journal]
SystemMaxUse=100M
CONF
sudo systemctl restart systemd-journald

echo "== Docker starts at boot; user $USER may use docker without sudo"
sudo systemctl enable --now docker containerd >/dev/null 2>&1
sudo usermod -aG docker "$USER"
sudo systemctl restart docker

echo "== Versions"
docker --version
docker compose version
echo "STEP2-OK"
