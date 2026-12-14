#!/usr/bin/env bash
set -e

echo "[*] MAD Linux setup starting..."

# Sanity checks
if [[ $EUID -ne 0 ]]; then
  echo "[!] Please run as root (sudo ./setup.sh)"
  exit 1
fi


# System update

echo "[*] Updating system..."
apt update -y && apt upgrade -y


# Core dependencies

echo "[*] Installing core packages..."
apt install -y \
  curl wget unzip git \
  python3 python3-pip python3-venv \
  build-essential \
  ca-certificates \
  software-properties-common \
  apt-transport-https


# Virtualization
echo "[*] Installing VirtualBox..."
apt install -y virtualbox virtualbox-ext-pack || true

# Vagrant
echo "[*] Installing Vagrant..."
VAGRANT_VER="2.4.9"
if ! command -v vagrant >/dev/null 2>&1; then
  DEB="vagrant_${VAGRANT_VER}-1_amd64.deb"
  wget -q "https://releases.hashicorp.com/vagrant/${VAGRANT_VER}/${DEB}"
  dpkg -i "${DEB}" || apt -f install -y
  rm -f "${DEB}"
fi

# Python libraries: MAD controller + Ansible WinRM stack
echo "[*] Installing Python libraries..."
pip3 install --upgrade pip
pip3 install \
  pyyaml \
  "ansible-core>=2.16" \
  "pywinrm>=0.4.3" \
  requests-ntlm

# Ansible collections for AD provisioning
echo "[*] Installing Ansible collections..."
ansible-galaxy collection install -r "$(dirname "$0")/../ansible/requirements.yml" \
  -p "$(dirname "$0")/../ansible/collections" || true

# Optional AD interaction tools (NO exploitation)
echo "[*] Installing optional AD tooling..."
apt install -y \
  smbclient \
  ldap-utils \
  krb5-user \
  dnsutils \
  nmap

# Kerberos defaults
if [ ! -f /etc/krb5.conf ]; then
cat <<EOF >/etc/krb5.conf
[libdefaults]
  default_realm = HAWKINS.MAD
  dns_lookup_kdc = true
  dns_lookup_realm = true
  rdns = false
EOF
fi

# Vagrant plugins
echo "[*] Installing Vagrant plugins..."
vagrant plugin install vagrant-reload || true
vagrant plugin install vagrant-vbguest || true

# Done
echo "[✓] Linux setup complete"
echo "[i] You can now run: ./mad.py"
