#!/usr/bin/env bash
# One-time setup for a fresh Ubuntu 24.04 Lightsail server.
# Run on the server:  sudo bash setup-server.sh
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

apt-get update
apt-get -y upgrade
apt-get -y install docker.io docker-compose-v2 unattended-upgrades sqlite3

# Automatic security updates.
dpkg-reconfigure -f noninteractive unattended-upgrades

systemctl enable --now docker
usermod -aG docker "${SUDO_USER:-ubuntu}"

# 1 GB of swap as headroom for Chromium when it renders PDFs.
if ! swapon --show | grep -q '^/swapfile'; then
  fallocate -l 1G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "Done. Log out and back in so that docker works without sudo."
