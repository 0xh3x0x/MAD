#!/usr/bin/env python3
"""
Generate ansible/inventory/mad.yml from data/machines.yml.

Run with -I so a planted module in CWD can't be imported:
    python3 -I scripts/gen_inventory.py
"""
import os
import sys
import yaml

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MACHINES = os.path.join(REPO, "data", "machines.yml")
CONFIG = os.path.join(REPO, "config.yml")
OUT = os.path.join(REPO, "ansible", "inventory", "mad.yml")


def winrm_forward_port(ip):
    """Must match the pinned forward in providers/vmware/Vagrantfile:
    host port = 55000 + last octet of the lab IP (e.g. .110 -> 55110)."""
    return 55000 + int(ip.split(".")[-1])


def main():
    with open(MACHINES, encoding="utf-8") as f:
        data = yaml.safe_load(f)

    provider = "virtualbox"
    try:
        with open(CONFIG, encoding="utf-8") as f:
            provider = (yaml.safe_load(f) or {}).get("provider", "virtualbox")
    except FileNotFoundError:
        pass

    groups = {}
    for m in data["machines"]:
        host = f"MAD-{m['name']}"
        hostvars = {
            "ansible_host": m["ip"],
            "machine_name": m["name"],
            "machine_os": m["os"],
            "dns_servers": m.get("dns", []),
        }
        if m["os"] == "linux":
            # Linux host is reached over SSH, not WinRM. mad.py injects the
            # vagrant-managed key path at runtime; these are the static bits.
            # NOTE: ansible_port must be set to 22 here to override the global
            # 5985 (WinRM) default in group_vars/all.yml — otherwise Ansible
            # tries to SSH to port 5985 and gets "connection refused".
            hostvars.update({
                "ansible_connection": "ssh",
                "ansible_user": "vagrant",
                "ansible_port": 22,
                "ansible_ssh_common_args": "-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null",
            })
        elif provider == "vmware":
            # VMware/Windows: the lab IP isn't up inside the guest yet, so we
            # CAN'T reach it on m["ip"]. Connect over the NAT-forwarded WinRM
            # port (same 127.0.0.1 channel Vagrant uses) and let the base role
            # assign the lab IP (carried here as lab_ip) to the host-only NIC.
            hostvars.update({
                "ansible_host": "127.0.0.1",
                "ansible_port": winrm_forward_port(m["ip"]),
                "lab_ip": m["ip"],
                "configure_lab_ip": True,
            })
        for role in m["roles"]:
            g = groups.setdefault(role, {"hosts": {}})
            g["hosts"][host] = dict(hostvars)

    # Derive the HAWKINS root-DC IP (used for time sync, child join, trust).
    def ip_with_roles(*need):
        for m in data["machines"]:
            if all(r in m["roles"] for r in need):
                return m["ip"]
        return None

    hawkins_root = ip_with_roles("hawkins", "root_dc")
    all_vars = {}
    if hawkins_root:
        all_vars = {
            "hawkins_root_dc_ip": hawkins_root,   # time sync
            "parent_dc_ip": hawkins_root,         # child-domain join
            "trust_target_dc_ip": hawkins_root,   # cross-forest trust
        }

    inv = {"all": {"children": {}}}
    if all_vars:
        inv["all"]["vars"] = all_vars
    for gname, gval in sorted(groups.items()):
        inv["all"]["children"][gname] = gval

    header = (
        "# AUTO-GENERATED from data/machines.yml by scripts/gen_inventory.py\n"
        "# Do not edit by hand - edit machines.yml and regenerate.\n"
        "# Connection vars live in ansible/inventory/group_vars/*.yml\n"
    )
    # Force UTF-8: on Windows, Python's default text encoding is cp1252, which
    # writes non-ASCII bytes Ansible can't parse. Keep the file pure UTF-8/ASCII.
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(header)
        yaml.safe_dump(inv, f, default_flow_style=False, sort_keys=False,
                       allow_unicode=False)
    print(f"[+] wrote {OUT}")


if __name__ == "__main__":
    sys.exit(main())
