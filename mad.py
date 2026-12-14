#!/usr/bin/env python3
"""
MAD controller — MindFlayer's Active Directory.

Rewired for the IaC model:
    vanilla boxes  ->  (vagrant up)  ->  Ansible provisioning  ->  ROE

Fixes vs the old controller:
  * run() now returns the real exit code (old one returned None, so the ROE
    never fired after `vagrant up`).
  * provider-aware: all vagrant commands run inside providers/<provider>/.
  * adds the Ansible provisioning step the old flow was missing entirely.
"""
import base64
import datetime
import glob
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import time

import yaml

REPO = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(REPO, "config.yml")

# ----------------------------- logging --------------------------------
# The installer screen stays clean and themed; the full firehose goes to
# logs/debug.log, and anything error-ish is also copied to logs/error.log.
LOG_DIR = os.path.join(REPO, "logs")
DEBUG_LOG = os.path.join(LOG_DIR, "debug.log")
ERROR_LOG = os.path.join(LOG_DIR, "error.log")

# ----------------------------- styling --------------------------------
RESET = "\033[0m"; TITLE = "\033[38;5;81m"; MENU = "\033[38;5;117m"
INFO = "\033[38;5;250m"; OK = "\033[38;5;82m"; WARN = "\033[38;5;214m"
ERR = "\033[38;5;196m"; ACC = "\033[38;5;141m"

COMPONENT_GROUPS = {
    "install_root_ad":  ["hawkins"],
    "install_child_ad": ["lab_hawkins"],
    "install_adcs":     ["starcourt"],
}


def load_config():
    with open(CONFIG_FILE) as f:
        return yaml.safe_load(f) or {}


def save_config(cfg):
    with open(CONFIG_FILE, "w") as f:
        yaml.safe_dump(cfg, f, default_flow_style=False, sort_keys=False)


def run(cmd, cwd=None, env=None):
    """Run a shell command, return its exit code (0 == success)."""
    return subprocess.call(cmd, shell=True, cwd=cwd, env=env)


# ---- clean, logged streaming for the long install commands -------------
_PLAY_RE  = re.compile(r"^PLAY \[(.+?)\]")
_TASK_RE  = re.compile(r"^TASK \[(.+?)\]")
_RECAP_RE = re.compile(r"^PLAY RECAP")
_VAGRANT_RE = re.compile(r"^==>\s*([^:]+):\s*(.*)$")
_ERR_RE   = re.compile(r"(ERROR|fatal:|failed:|FAILED(?! - RETRYING)|UNREACHABLE|unreachable=|"
                       r"non-zero return code|Traceback|not recognized|cannot|denied)", re.I)
_SPIN = "|/-\\"


def _log_header(title):
    os.makedirs(LOG_DIR, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for p in (DEBUG_LOG, ERROR_LOG):
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"\n{'='*72}\n[{stamp}] {title}\n{'='*72}\n")


def stream(cmd, cwd=None, title="", quiet=False):
    """Run a long command (vagrant/ansible). Tee ALL output to logs/debug.log,
    copy error-ish lines to logs/error.log, and show only a clean themed
    progress view (current stage + a spinning task line + a final summary).
    With quiet=True nothing is shown on screen (used for background probes)."""
    _log_header(title or cmd)
    proc = subprocess.Popen(cmd, shell=True, cwd=cwd, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, bufsize=1,
                            encoding="utf-8", errors="replace")
    dbg = open(DEBUG_LOG, "a", encoding="utf-8")
    errf = open(ERROR_LOG, "a", encoding="utf-8")
    live_len = [0]
    spin_i = [0]
    in_recap = [False]

    def clear_live():
        if live_len[0]:
            sys.stdout.write("\r" + " " * live_len[0] + "\r")
            sys.stdout.flush()
            live_len[0] = 0

    def live(text):
        if quiet:
            return
        clear_live()
        text = text[:96]
        sys.stdout.write(text)
        sys.stdout.flush()
        live_len[0] = len(text)

    def perm(text):
        if quiet:
            return
        clear_live()
        sys.stdout.write(text + "\n")
        sys.stdout.flush()

    try:
        for raw in proc.stdout:
            dbg.write(raw); dbg.flush()
            line = raw.rstrip("\n")
            if _ERR_RE.search(line) and "RETRYING" not in line:
                errf.write(raw); errf.flush()

            m = _PLAY_RE.match(line)
            if m:
                if not in_recap[0]:
                    perm(f"  {ACC}▶{RESET} {m.group(1).strip()}")
                continue
            if _RECAP_RE.match(line):
                in_recap[0] = True
                perm(f"\n  {ACC}── summary ──{RESET}")
                continue
            if in_recap[0]:
                if ("ok=" in line or "failed=" in line) and ":" in line:
                    host = line.split(":")[0].strip()
                    g = lambda k: (re.search(k + r"=(\d+)", line) or [None, "?"])[1] \
                        if re.search(k + r"=(\d+)", line) else "0"
                    bad = g("failed") not in ("0", "?") or g("unreachable") not in ("0", "?")
                    mark = (ERR + "✗" + RESET) if bad else (OK + "✓" + RESET)
                    perm(f"     {mark} {host:<24} changed={g('changed')}  failed={g('failed')}")
                continue

            m = _TASK_RE.match(line)
            if m:
                spin_i[0] = (spin_i[0] + 1) % len(_SPIN)
                live(f"     {_SPIN[spin_i[0]]} {m.group(1).strip()}")
                continue

            m = _VAGRANT_RE.match(line)
            if m:
                msg = m.group(2).strip()
                if msg:
                    spin_i[0] = (spin_i[0] + 1) % len(_SPIN)
                    live(f"     {_SPIN[spin_i[0]]} {m.group(1).strip()}: {msg}")
                continue
        proc.wait()
    finally:
        clear_live()
        dbg.close(); errf.close()
    return proc.returncode


# ---- Windows / WSL awareness -------------------------------------------
# Vagrant + VirtualBox run natively on Windows, but the Ansible CONTROL NODE
# cannot run on native Windows (it needs POSIX). So on Windows we run Vagrant
# natively and run every Ansible command inside WSL. See docs/WINDOWS.md.
IS_WINDOWS = (os.name == "nt")
PY = f'"{sys.executable}"'      # quoted: handles spaces in the path


def to_wsl(path):
    """C:\\Users\\Kam\\MAD-iac -> /mnt/c/Users/Kam/MAD-iac"""
    p = os.path.abspath(path)
    drive, rest = os.path.splitdrive(p)
    rest = rest.replace("\\", "/")
    return f"/mnt/{drive[0].lower()}{rest}" if drive else rest


# MAD keeps its own Ansible in an isolated venv inside WSL so it never clashes
# with (or picks up) an ancient distro Ansible, and sidesteps PEP-668.
WSL_VENV = "$HOME/.mad-ansible"


def have_wsl_ansible():
    """True if WSL exists and MAD's venv ansible-playbook is present."""
    if not shutil.which("wsl"):
        return False
    return subprocess.call(
        f'wsl bash -lc "test -x {WSL_VENV}/bin/ansible-playbook"', shell=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0


def run_ansible(cmdline, quiet=False):
    """Run an ansible-* command from the ansible/ dir. On Windows this runs
    inside WSL using MAD's venv (paths translated by the caller)."""
    adir = os.path.join(REPO, "ansible")
    if IS_WINDOWS:
        wadir = to_wsl(adir)
        # Call the venv binary by ABSOLUTE path — never touch $PATH, because the
        # Windows PATH contains "Program Files (x86)" and its parens break bash.
        # cmdline starts with "ansible-playbook ..." or "ansible-galaxy ..." —
        # both live in the venv bin, so just prefix it.
        inner = (f"export ANSIBLE_CONFIG='{wadir}/ansible.cfg'; "
                 f"cd '{wadir}' && {WSL_VENV}/bin/{cmdline}")
        return stream(f'wsl bash -lc "{inner}"', title="ANSIBLE " + cmdline, quiet=quiet)
    return stream(cmdline, cwd=adir, title="ANSIBLE " + cmdline, quiet=quiet)


def provider_dir(cfg):
    return os.path.join(REPO, "providers", cfg.get("provider", "virtualbox"))


# ---- provider (hypervisor) detection & selection -----------------------
PROVIDER_INFO = {
    "virtualbox": {"label": "VirtualBox", "bins": ["VBoxManage", "vboxmanage"],
                   "plugin": None,
                   "win_paths": [
                       r"C:\Program Files\Oracle\VirtualBox\VBoxManage.exe"],
                   "note": "Free. Conflicts with Hyper-V/WSL2 (can be slow on Windows)."},
    "vmware":     {"label": "VMware Workstation/Fusion", "bins": ["vmrun", "vmware"],
                   "plugin": "vagrant-vmware-desktop",
                   "win_paths": [
                       r"C:\Program Files (x86)\VMware\VMware Workstation\vmrun.exe",
                       r"C:\Program Files\VMware\VMware Workstation\vmrun.exe",
                       r"C:\Program Files (x86)\VMware\VMware Player\vmrun.exe"],
                   "note": "Coexists with Hyper-V/WSL2. Needs the VMware Vagrant Utility."},
    "libvirt":    {"label": "libvirt/KVM", "bins": ["virsh"], "win_paths": [],
                   "plugin": "vagrant-libvirt",
                   "note": "Linux only."},
}


def provider_installed(name):
    """True if this hypervisor is on PATH or at a known Windows install path."""
    info = PROVIDER_INFO[name]
    if any(shutil.which(b) for b in info["bins"]):
        return True
    return any(os.path.exists(p) for p in info.get("win_paths", []))


def detect_providers():
    """Which hypervisors are actually installed on this machine."""
    return [name for name in PROVIDER_INFO if provider_installed(name)]


def choose_provider(cfg):
    """Let the user pick any hypervisor (installed or not); save to config.yml."""
    print(ACC + "\n  Choose hypervisor (provider):" + RESET)
    options = list(PROVIDER_INFO.keys())        # always list all, mark availability
    for i, name in enumerate(options, 1):
        info = PROVIDER_INFO[name]
        mark = (OK + " [installed]" if provider_installed(name)
                else WARN + " [not found]") + RESET
        cur = ACC + " (current)" + RESET if cfg.get("provider") == name else ""
        print(f"   [{i}] {info['label']}{mark}{cur}")
        print(INFO + f"       {info['note']}" + RESET)
    sel = input(ACC + "  pick a number (Enter to keep current): " + RESET).strip()
    if sel.isdigit() and 1 <= int(sel) <= len(options):
        chosen = options[int(sel) - 1]
        cfg["provider"] = chosen
        save_config(cfg)
        print(OK + f"  [✓] Provider set to {chosen}." + RESET)
        if not provider_installed(chosen):
            print(WARN + f"  [!] {PROVIDER_INFO[chosen]['label']} isn't detected yet." + RESET)
            if chosen == "vmware":
                print(INFO + "      Install VMware Workstation, then run [1] "
                      "(installs the plugin) and grab the VMware Vagrant Utility." + RESET)
    return cfg


def ensure_provider(cfg):
    """Make sure the configured provider is installed; if not, fall back to an
    installed one (or let the user pick). Keeps the lab runnable 'out of the box'."""
    found = detect_providers()
    want = cfg.get("provider", "virtualbox")
    if want in found:
        return cfg
    if found:
        print(WARN + f"[!] Selected provider '{want}' isn't detected. "
              f"Installed: {', '.join(found)}." + RESET)
        ans = input(f"  Use {found[0]} instead for this build? (Y/n): ").strip().lower()
        if ans in ("", "y"):
            cfg["provider"] = found[0]
            save_config(cfg)
            print(OK + f"[✓] Using {found[0]}." + RESET)
        return cfg
    print(WARN + f"[!] No supported hypervisor detected (looked for VirtualBox, "
          f"VMware, libvirt). Install one, then re-run." + RESET)
    return cfg


def enabled_groups(cfg):
    groups = []
    for key, grp in COMPONENT_GROUPS.items():
        if cfg.get(key):
            groups += grp
    return groups


# ----------------------------- actions --------------------------------
def gen_inventory():
    print(INFO + "[*] Regenerating Ansible inventory from data/machines.yml" + RESET)
    script = os.path.join(REPO, "scripts", "gen_inventory.py")
    run(f'{PY} -I "{script}"')


def vagrant_up(cfg):
    pdir = provider_dir(cfg)
    print(ACC + f"  ▶ Bringing up the machines ({cfg.get('provider')})" + RESET)
    return stream("vagrant up", cwd=pdir, title="VAGRANT up")


def dnd_key_for_ansible(keypath):
    """Return a key path the ssh client will accept for the Linux host.

    On Windows the vagrant key lives on /mnt/c, which WSL exposes world-readable
    (0777); OpenSSH refuses a key that open. Copy it into the WSL filesystem with
    600 perms and hand back that path. On Linux, make a 600 copy in /tmp.
    """
    if not keypath:
        return None
    dest = "/tmp/mad-dnd-key"
    if IS_WINDOWS:
        src = to_wsl(keypath)
        run(f"wsl bash -lc \"cp '{src}' {dest} && chmod 600 {dest}\"")
        return dest
    import shutil as _shutil
    _shutil.copy(keypath, dest)
    os.chmod(dest, 0o600)
    return dest


def write_runtime_vars(cfg):
    """Capture the vagrant-managed SSH key for the Linux host so Ansible can
    reach it, and surface config toggles to the play."""
    pdir = provider_dir(cfg)
    # Vagrant stores the key under the PLUGIN provider's dir name, which differs
    # from our config value (e.g. config 'vmware' -> 'vmware_desktop'). Glob for
    # whatever provider subdir actually exists rather than guessing the name.
    matches = glob.glob(os.path.join(
        pdir, ".vagrant", "machines", "MAD-DND-SERVER", "*", "private_key"))
    keypath = matches[0] if matches else os.path.join(
        pdir, ".vagrant", "machines", "MAD-DND-SERVER",
        cfg.get("provider", "virtualbox"), "private_key")
    rv = {
        "attack_surface": cfg.get("attack_surface", "lab"),
        "enable_sysmon": cfg.get("enable_sysmon", True),
    }
    if os.path.exists(keypath):
        # applied only to the linux host group via group_vars at runtime
        rv["dnd_ssh_key"] = keypath
    path = os.path.join(REPO, "ansible", "inventory", "runtime.yml")
    with open(path, "w") as f:
        yaml.safe_dump(rv, f)
    return keypath if os.path.exists(keypath) else None


def ansible_provision(cfg, skip_tags=None):
    groups = enabled_groups(cfg)
    limit = ":".join(groups) if groups else "all"
    keypath = write_runtime_vars(cfg)
    cfgref = to_wsl(CONFIG_FILE) if IS_WINDOWS else CONFIG_FILE
    extra = f"-e @'{cfgref}' -e @inventory/runtime.yml"
    if keypath:
        kp = dnd_key_for_ansible(keypath)
        extra += f" -e ansible_ssh_private_key_file='{kp}'"
    print(ACC + "  ▶ Opening the gate — provisioning the lab" + RESET)
    print(INFO + "    (forests, trust and vulns; first run reboots DCs, so give it time)" + RESET)
    cmdline = (f"ansible-playbook playbooks/site.yml {extra} "
               f"--limit '{limit}:localhost'")
    if skip_tags:
        cmdline += f" --skip-tags {skip_tags}"
    return run_ansible(cmdline)


def resume_build(cfg):
    """Continue a build that stopped AFTER the domain controllers were promoted.

    The base and promotion stages log in with the box's local 'vagrant' account,
    which no longer exists on a machine once it becomes a domain controller, so
    re-running them on a promoted lab fails. This skips those stages and runs
    everything after them (member joins, AD objects, trusts, vulns, Linux).
    Every later stage is safe to repeat."""
    print(ACC + "[*] Continuing the build (skipping base setup + DC promotion)..." + RESET)
    names = {"install_root_ad": "HAWKINS", "install_child_ad": "LAB (child)",
             "install_adcs": "STARCOURT"}
    on = [n for k, n in names.items() if cfg.get(k)]
    off = [n for k, n in names.items() if not cfg.get(k)]
    print(INFO + f"    forests in this run: {', '.join(on) or 'none'}" + RESET)
    if off:
        print(WARN + f"    NOT included (disabled in config.yml): {', '.join(off)}" + RESET)
        if input(WARN + "    Include them too? (Y/n): " + RESET).strip().lower() != "n":
            for k in names:
                cfg[k] = True
            save_config(cfg)
    gen_inventory()
    fix_vmware_host_net(cfg)
    rc = ansible_provision(cfg, skip_tags="base,forest")
    if rc == 0:
        print(OK + "\n[✓] MAD provisioned. The gate is open." + RESET)
        show_status(cfg, live=False)
    else:
        print(WARN + "[!] Still errors — check the log above. You can run this option again." + RESET)


CHILD_VM = "MAD-BRENNER-DC02"   # the child DC (LAB.HAWKINS.MAD)


def _ansible_extra(cfg):
    keypath = write_runtime_vars(cfg)
    cfgref = to_wsl(CONFIG_FILE) if IS_WINDOWS else CONFIG_FILE
    extra = f"-e @'{cfgref}' -e @inventory/runtime.yml"
    if keypath:
        kp = dnd_key_for_ansible(keypath)
        extra += f" -e ansible_ssh_private_key_file='{kp}'"
    return extra


def rebuild_child(cfg):
    """Destroy and re-promote ONLY the child DC (BRENNER), leaving the root DCs.

    A child DC whose first boot after promotion could not reach its parent in
    DNS ends up with NTDS unable to start, which no in-place repair fixes. This
    wipes just that one VM and promotes it again with the DNS-before-first-boot
    fix, so you don't lose the working HAWKINS/STARCOURT DCs.
    """
    pdir = provider_dir(cfg)
    print(ACC + f"[*] Rebuilding the child DC ({CHILD_VM}) only..." + RESET)
    print(INFO + "    The root DCs and their data are left untouched." + RESET)
    if input(WARN + f"    Destroy and re-promote {CHILD_VM}? (y/N): " + RESET).strip().lower() != "y":
        print(INFO + "[*] Cancelled." + RESET)
        return
    run(f"vagrant destroy -f {CHILD_VM}", cwd=pdir)
    if run(f"vagrant up {CHILD_VM}", cwd=pdir) != 0:
        print(ERR + "[!] vagrant up failed for the child DC." + RESET)
        return
    gen_inventory()
    fix_vmware_host_net(cfg)
    extra = _ansible_extra(cfg)
    # First open the firewall on the RUNNING parent DCs (HAWKINS/STARCOURT), so
    # the rebuilt child can reach them on RPC (tcp/135) to replicate. Without
    # this the child's NTDS can't initialise ("DSA object could not be found").
    print(ACC + "[*] Opening the lab firewall on the parent DCs (for replication)..." + RESET)
    run_ansible(f"ansible-playbook playbooks/site.yml {extra} "
                f"--limit 'root_dc:localhost' --tags firewall")
    cmd = (f"ansible-playbook playbooks/site.yml {extra} "
           f"--limit 'child_dc:localhost' --tags base,forest,childdns")
    rc = run_ansible(cmd)
    if rc == 0:
        print(OK + "\n[✓] Child DC rebuilt and promoted. Run option 14 to continue the build." + RESET)
    else:
        print(WARN + "[!] Child DC rebuild hit errors — check the log above." + RESET)


# ----------------------- lab info & health ------------------------------
DOMAIN_BY_GROUP = {
    "hawkins": "HAWKINS.MAD",
    "lab_hawkins": "LAB.HAWKINS.MAD",
    "starcourt": "STARCOURT.MAD",
}

QUOTES = [
    "Friends don't lie. Service accounts do.",
    "The gate is open. Mind the SPNs.",
    "Nobody normal ever escalated anything meaningful.",
    "She's our friend and she's crazy — like this ACL chain.",
    "Mornings are for coffee and contemplation... and Kerberoasting.",
    "You're the Wheeler who runs the forest root now.",
]


def load_machines():
    with open(os.path.join(REPO, "data", "machines.yml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def domain_of(roles):
    for g, d in DOMAIN_BY_GROUP.items():
        if g in roles:
            return d
    return "-"


def ping_host(ip):
    cmd = (f"ping -n 1 -w 1500 {ip}" if IS_WINDOWS else f"ping -c 1 -W 1 {ip}")
    return subprocess.call(cmd, shell=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL) == 0


def port_open(ip, port, timeout=1.5):
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def vagrant_states(cfg):
    out = subprocess.run("vagrant status --machine-readable", shell=True,
                         cwd=provider_dir(cfg), capture_output=True, text=True).stdout
    states = {}
    for line in out.splitlines():
        p = line.split(",")
        if len(p) >= 4 and p[2] == "state":
            states[p[1]] = p[3]
    return states


def show_status(cfg, live=True):
    """Print the lab network summary; with live=True also probe each machine."""
    data = load_machines()
    prefix = data["network"]["prefix"]
    machines = [m for m in data["machines"] if cfg.get(m["component"])]

    print(ACC + "\n  ╔═ THE HIVE MIND ═ lab network " + "═" * 30 + RESET)
    print(INFO + f"   subnet {prefix}.0/24   |   host gateway {prefix}.1   |   "
          f"DNS = root DC ({prefix}.110)" + RESET)
    print()

    if live:
        print(f"   {'MACHINE':<16}{'IP':<15}{'DOMAIN':<18}{'VM':<13}{'PING':<7}{'SVC'}")
        print("   " + "─" * 66)
        states = vagrant_states(cfg)
        running = 0
        for m in machines:
            host = f"MAD-{m['name']}"
            st = states.get(host, "not created")
            up = (st == "running")
            running += 1 if up else 0
            pg = ping_host(m["ip"]) if up else False
            svc_port = 22 if m["os"] == "linux" else 5985
            svc = port_open(m["ip"], svc_port) if up else False
            stc = (OK if up else WARN) + f"{st:<13}" + RESET
            pgc = (OK if pg else ERR) + f"{'up' if pg else '--':<7}" + RESET
            svcc = (OK if svc else ERR) + f"{'up' if svc else '--'}" + RESET
            print(f"   {m['name']:<16}{m['ip']:<15}{domain_of(m['roles']):<18}{stc}{pgc}{svcc}")
        print("   " + "─" * 66)
        health = OK + "ALL SYSTEMS UP" + RESET if running == len(machines) else \
            WARN + f"{running}/{len(machines)} VMs running" + RESET
        print(f"   {health}")
        if IS_WINDOWS:
            print(INFO + "   (PING/SVC are from Windows. Ansible reaches these from WSL — "
                  "if WSL can't, see docs/WINDOWS.md.)" + RESET)
    else:
        print(f"   {'MACHINE':<16}{'IP':<15}{'DOMAIN':<18}{'OS':<9}{'NOTE'}")
        print("   " + "─" * 66)
        for m in machines:
            tags = [r for r in m["roles"] if r not in DOMAIN_BY_GROUP]
            note = "DC" if "domain_controllers" in m["roles"] else ", ".join(tags[:2])
            print(f"   {m['name']:<16}{m['ip']:<15}{domain_of(m['roles']):<18}"
                  f"{m['os']:<9}{note}")
        print("   " + "─" * 66)
    print(INFO + "   logins: data/users_*.yml    flags/vulns: data/vulns.yml" + RESET)


def is_admin():
    try:
        import ctypes
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def fix_vmware_host_net(cfg):
    """VMware on Windows doesn't put the HOST onto the lab's host-only vmnet, so
    the host (and WSL behind it) can't reach 172.16.56.x. Find that vmnet adapter
    and give it <prefix>.1. Runs each build; re-run from the menu after a VMware
    restart. (VirtualBox configures its host-only adapter itself — skipped there.)"""
    if not (IS_WINDOWS and cfg.get("provider") == "vmware"):
        return
    prefix = load_machines()["network"]["prefix"]
    ps = f"""$ErrorActionPreference='SilentlyContinue'
$prefix='{prefix}'; $gw="$prefix.1"
$t=$null
foreach($n in (Get-NetAdapter | ? {{ $_.InterfaceDescription -like '*VMware*' -and $_.Status -eq 'Up' }})){{
  $ips=Get-NetIPAddress -InterfaceIndex $n.ifIndex -AddressFamily IPv4
  if($ips | ? {{ $_.IPAddress -like "$prefix.*" }}){{ $t=$n; break }}
  if($ips | ? {{ $_.IPAddress -like '169.254.*' }}){{ $t=$n }}
}}
if($t){{
  Get-NetIPAddress -InterfaceIndex $t.ifIndex -AddressFamily IPv4 | Remove-NetIPAddress -Confirm:$false
  New-NetIPAddress -InterfaceIndex $t.ifIndex -IPAddress $gw -PrefixLength 24 | Out-Null
  'MAD: host placed on '+$gw+' via '+$t.Name | Out-Host
}} else {{ 'MAD: lab VMnet adapter not found - set it in Virtual Network Editor' | Out-Host }}
"""
    b64 = base64.b64encode(ps.encode("utf-16-le")).decode()
    print(ACC + "[*] Wiring the host onto the VMware lab network "
          "(approve the admin prompt if it appears)..." + RESET)
    if is_admin():
        run(f"powershell -NoProfile -EncodedCommand {b64}")
    else:
        run(f'powershell -NoProfile -Command "Start-Process powershell -Verb RunAs '
            f"-Wait -ArgumentList '-NoProfile','-EncodedCommand','{b64}'\"")


def _winrm_ok(cfg, limit, user, password):
    """True if WinRM answers on the given hosts with the given credentials."""
    extra = _ansible_extra(cfg)
    cmd = (f"ansible-playbook playbooks/probe.yml {extra} "
           f"--limit '{limit}' -e ansible_user='{user}' -e ansible_password='{password}'")
    return run_ansible(cmd, quiet=True) == 0


def heal_wedged_child(cfg):
    """A child DC that was promoted but whose NTDS never came up answers on
    NEITHER its local 'vagrant' account (gone after promotion) NOR a domain
    account (the directory is down). That state can't be fixed in place, so
    recreate just that VM — it then promotes cleanly on the main run. Automatic,
    so the single 'set up' action handles a wedged DC without a separate option."""
    if not cfg.get("install_child_ad"):
        return
    print(ACC + "[*] Checking the child DC is healthy..." + RESET)
    if _winrm_ok(cfg, "child_dc", "vagrant", cfg.get("box_admin_password", "vagrant")):
        return   # fresh box (local vagrant works) — the main run will promote it
    child_admin = "LAB\\" + cfg.get("domain_admin_user", "Administrator")
    if _winrm_ok(cfg, "child_dc", child_admin, cfg.get("box_admin_password", "vagrant")):
        return   # already a healthy DC (domain login works)
    print(WARN + "    Child DC is wedged (no login works) — recreating it..." + RESET)
    pdir = provider_dir(cfg)
    run(f"vagrant destroy -f {CHILD_VM}", cwd=pdir)
    run(f"vagrant up {CHILD_VM}", cwd=pdir)
    gen_inventory()
    fix_vmware_host_net(cfg)


def deploy(cfg):
    """The one and only setup action. Safe to run repeatedly: it brings up any
    missing VMs, figures out each host's state itself, and provisions whatever
    is not done yet — fresh build, resume, or repair, all the same command."""
    cfg = ensure_provider(cfg)             # pick/validate hypervisor
    if not check_requirements(cfg):        # pre-flight: RAM/CPU/disk
        if input(WARN + "Requirements are below recommended. Continue anyway? (y/N): "
                 + RESET).lower() != "y":
            print(INFO + "[*] Cancelled." + RESET)
            return
    ensure_prereqs(cfg)          # auto-installs Vagrant / Ansible / collections
    gen_inventory()
    if vagrant_up(cfg) != 0:
        print(ERR + "\n  ✗ Could not bring up the machines." + RESET)
        print(INFO + f"    Full log: {DEBUG_LOG}   ·   errors: {ERROR_LOG}" + RESET)
        return
    fix_vmware_host_net(cfg)     # put the host on the lab net (VMware/Windows)
    heal_wedged_child(cfg)       # auto-recreate a stuck child DC, if any
    rc = ansible_provision(cfg)
    if rc == 0:
        print(OK + "\n  ✓ MAD is set up. The gate is open." + RESET)
        print(INFO + f"    Full log saved to {DEBUG_LOG}" + RESET)
        show_status(cfg, live=False)         # subnet + IP map so you know where to point tools
        print(INFO + "\n  Tip: menu [8] runs a live network health check.\n" + RESET)
        run_roe()
    else:
        print(WARN + "\n  ! Some steps need another pass — just run [2] again (it resumes)." + RESET)
        print(INFO + f"    What failed: {ERROR_LOG}" + RESET)
        print(INFO + f"    Full detail: {DEBUG_LOG}" + RESET)


def run_roe():
    roe = os.path.join(REPO, "roe.ps1")
    if not os.path.exists(roe):
        return
    if os.name == "nt":
        run(f'powershell -ExecutionPolicy Bypass -File "{roe}"')
    elif subprocess.call("command -v pwsh", shell=True,
                         stdout=subprocess.DEVNULL) == 0:
        run(f'pwsh -ExecutionPolicy Bypass -File "{roe}"')


def enable_full(cfg):
    for k in COMPONENT_GROUPS:
        cfg[k] = True
    save_config(cfg)
    print(OK + "[✓] Full MAD enabled." + RESET)


def configure(cfg):
    for key, label in [("install_root_ad", "ROOT  (HAWKINS.MAD)"),
                       ("install_child_ad", "CHILD (LAB.HAWKINS.MAD)"),
                       ("install_adcs", "ADCS  (STARCOURT.MAD)")]:
        cur = "ON" if cfg.get(key) else "OFF"
        ans = input(f"  {label} [{cur}] (y/n): ").strip().lower()
        if ans == "y":
            cfg[key] = True
        elif ans == "n":
            cfg[key] = False
    save_config(cfg)


def show_map(cfg):
    """Draw the lab topology as a colored ASCII diagram from machines.yml."""
    try:
        with open(os.path.join(REPO, "data", "machines.yml"), encoding="utf-8") as f:
            machines = yaml.safe_load(f)["machines"]
    except Exception as e:
        print(ERR + f"  Could not read machines.yml: {e}" + RESET)
        return
    subnet = ".".join(machines[0]["ip"].split(".")[:3]) + ".0/24"

    def by(role):
        return [m for m in machines if role in m["roles"]]

    def line(m, color):
        dc = "domain_controllers" in m["roles"]
        tag = ("DC " if dc else ("LX " if m["os"] == "linux" else "PC "))
        nm = (OK if dc else INFO) + f"{m['name']:<15}" + RESET
        return (f"   {color}│{RESET}  {ACC}{tag}{RESET}{nm} {ACC}{m['ip']}{RESET}")

    def box(title, sub, hosts, color):
        print(f"   {color}┌─ {RESET}{color}{title}{RESET}  {INFO}{sub}{RESET}")
        for m in hosts:
            print(line(m, color))
        print(f"   {color}╵{RESET}")

    print()
    print(TITLE + "   THE UPSIDE DOWN" + INFO + "   ·   lab subnet " + ACC + subnet + RESET)
    print()
    box("HAWKINS.MAD", "forest root", by("hawkins"), MENU)
    print(f"   {ACC}      │ parent ╱ child{RESET}")
    box("LAB.HAWKINS.MAD", "child domain", by("lab_hawkins"), ACC)
    print()
    print(f"   {ERR}  ╳ ─── forest trust  ·  SID history relaxed ─── ╳{RESET}")
    print()
    box("STARCOURT.MAD", "forest root · AD CS", by("starcourt"), WARN)
    print()
    print(INFO + "   DC domain controller   ·   PC member/workstation   ·   LX linux" + RESET)


def configure(cfg):
    for key, label in [("install_root_ad", "ROOT  (HAWKINS.MAD)"),
                       ("install_child_ad", "CHILD (LAB.HAWKINS.MAD)"),
                       ("install_adcs", "ADCS  (STARCOURT.MAD)")]:
        cur = "ON" if cfg.get(key) else "OFF"
        ans = input(f"  {label} [{cur}] (y/n): ").strip().lower()
        if ans == "y":
            cfg[key] = True
        elif ans == "n":
            cfg[key] = False
    save_config(cfg)


_MAD_ART = [
    r" ███╗   ███╗  █████╗  ██████╗ ",
    r" ████╗ ████║ ██╔══██╗ ██╔══██╗",
    r" ██╔████╔██║ ███████║ ██║  ██║",
    r" ██║╚██╔╝██║ ██╔══██║ ██║  ██║",
    r" ██║ ╚═╝ ██║ ██║  ██║ ██████╔╝",
    r" ╚═╝     ╚═╝ ╚═╝  ╚═╝ ╚═════╝ ",
]
# Stranger-Things "alphabet wall" bulb palette.
_BULBS = [196, 208, 226, 46, 51, 27, 201, 214, 118, 199]


def splash():
    """Flickering 'Hawkins lights' title animation. Plays once at launch.
    Set MAD_NO_SPLASH=1 to skip."""
    if os.environ.get("MAD_NO_SPLASH") or not sys.stdout.isatty():
        return
    if os.name == "nt":
        os.system("")          # enable ANSI/VT processing on Windows consoles
    hide, show = "\033[?25l", "\033[?25h"
    home = "\033[H"
    os.system("cls" if os.name == "nt" else "clear")
    sys.stdout.write(hide)

    # title colour states: dim red, mid red, bright red, white surge, near-off
    states = [52, 88, 124, 196, 196, 160, 231, 52, 196, 236, 196, 124, 196, 231, 196]

    def bulbs(on_prob):
        row = "   "
        for i in range(12):
            if random.random() < on_prob:
                row += f"\033[38;5;{random.choice(_BULBS)}m●{RESET} "
            else:
                row += f"\033[38;5;236m•{RESET} "
        return row

    try:
        for i, col in enumerate(states):
            frame = [home, "", bulbs(0.35 + 0.5 * (i / len(states))), ""]
            for ln in _MAD_ART:
                frame.append(f"   \033[38;5;{col}m{ln}{RESET}")
            tag = INFO if col in (231, 196) else "\033[38;5;238m"
            frame.append("")
            frame.append(f"   {tag}MindFlayer's Active Directory{RESET}")
            frame.append("   \033[38;5;238m. . . . . . . . . . . . . . . . . . .\033[0m")
            sys.stdout.write("\n".join(frame) + "\n")
            sys.stdout.flush()
            time.sleep(0.07 + (0.02 if col in (236, 52) else 0))
        # final clean, bright hold
        frame = [home, "", bulbs(1.0), ""]
        for ln in _MAD_ART:
            frame.append(f"   {ERR}{ln}{RESET}")
        frame.append("")
        frame.append(f"   {ACC}MindFlayer's Active Directory{RESET}")
        frame.append(f"   {ERR}>> the gate is opening...{RESET}")
        sys.stdout.write("\n".join(frame) + "\n")
        sys.stdout.flush()
        time.sleep(0.7)
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write(show)
        sys.stdout.flush()


DIM = "\033[38;5;238m"
_W = 60   # content width for rules


def _lab_subnet():
    try:
        with open(os.path.join(REPO, "data", "machines.yml"), encoding="utf-8") as f:
            m = yaml.safe_load(f)["machines"]
        return ".".join(m[0]["ip"].split(".")[:3]) + ".0/24"
    except Exception:
        return "172.16.56.0/24"


def banner(cfg):
    os.system("cls" if os.name == "nt" else "clear")
    print()
    for ln in _MAD_ART:
        print(TITLE + "   " + ln + RESET)
    print(f"   {ACC}MindFlayer's Active Directory{DIM}  ·  IaC edition{RESET}")
    print(f"   {DIM}{'─' * _W}{RESET}")

    def forest(name, on):
        dot = (OK + "●" + RESET) if on else (DIM + "○" + RESET)
        label_col = RESET if on else DIM
        return f"{dot} {label_col}{name}{RESET}"

    prov = PROVIDER_INFO.get(cfg.get("provider", "virtualbox"), {}).get("label", "?")
    strip = "   ".join([forest("HAWKINS", cfg.get("install_root_ad")),
                        forest("LAB", cfg.get("install_child_ad")),
                        forest("STARCOURT", cfg.get("install_adcs"))])
    print(f"   {strip}")
    print(f"   {DIM}hypervisor{RESET} {ACC}{prov}{DIM}   ·   subnet {RESET}{ACC}{_lab_subnet()}{RESET}")
    print(f"   {DIM}\"{random.choice(QUOTES)}\"{RESET}")


def menu(cfg):
    def sec(label):
        print(f"\n   {MENU}▎{label}{RESET} {DIM}{'─' * (_W - len(label) - 2)}{RESET}")

    def row(n, text, color=ACC):
        print(f"     {color}{n:>2}{RESET} {DIM}›{RESET} {text}")

    sec("BUILD")
    row(1, "Install required tools")
    row(2, f"Set up the lab  {DIM}(safe to re-run — builds / resumes / repairs){RESET}")
    row(3, "Pick forests, then set up")
    row(4, "Re-apply the vulnerabilities")
    sec("RUN")
    row(5, "Machine status (vagrant)")
    row(6, "Pause the lab")
    row(7, "Delete the lab", ERR)
    sec("INSPECT")
    row(8, "Network health check  (live: VM / ping / service)")
    row(9, "Can my computer run it?")
    row(14, "Lab map  (ASCII topology)")
    sec("SETTINGS")
    row(10, "Choose hypervisor (VirtualBox / VMware)")
    row(11, "Fix VMware lab network (host adapter)")
    row(12, "Mission briefing (ROE)")
    row(13, "Refresh machine list")
    print()
    row(0, "Quit", ERR)


def have(cmd):
    """True if a command is on PATH."""
    return shutil.which(cmd) is not None


# ---------------------- minimum requirements ----------------------
def _host_ram_gb():
    try:
        import psutil
        return psutil.virtual_memory().total / 1e9
    except Exception:
        pass
    if IS_WINDOWS:
        try:
            import ctypes
            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS(); m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.ullTotalPhys / 1e9
        except Exception:
            return None
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal"):
                    return int(line.split()[1]) * 1024 / 1e9
    except Exception:
        return None


def _status(ok, warn):
    if ok:
        return OK + "OK" + RESET
    return (WARN + "TIGHT" + RESET) if warn else (ERR + "LOW" + RESET)


def check_requirements(cfg):
    """Compare what the ENABLED machines need against this computer."""
    data = yaml.safe_load(open(os.path.join(REPO, "data", "machines.yml")))
    enabled = [m for m in data["machines"] if cfg.get(m["component"])]
    if not enabled:
        print(WARN + "No components enabled in config.yml." + RESET)
        return False

    # ---- what the lab needs ----
    need_ram_mb = sum(m["memory"] for m in enabled)
    overhead_mb = 2048                                  # host OS + VirtualBox
    rec_ram_gb = (need_ram_mb + overhead_mb) / 1024
    win = [m for m in enabled if m["os"] == "windows"]
    lnx = [m for m in enabled if m["os"] == "linux"]
    need_disk_gb = len(win) * 25 + len(lnx) * 12 + 15   # guests + base-box cache
    rec_cpu = max(2, -(-sum(m["cpus"] for m in enabled) // 2))  # ~half of total vCPU

    # ---- what this computer has ----
    host_ram = _host_ram_gb()
    host_cpu = os.cpu_count() or 0
    try:
        free_disk = shutil.disk_usage(REPO).free / 1e9
    except Exception:
        free_disk = None

    print(ACC + "\n  Minimum requirements check "
          f"({len(enabled)} machines: {len(win)} Windows, {len(lnx)} Linux)" + RESET)
    print("  " + "-" * 52)
    print(f"  {'Resource':10} {'Needed':>12} {'You have':>12}   Status")

    ok = True
    # RAM
    if host_ram is None:
        print(f"  {'RAM':10} {rec_ram_gb:>10.1f}G {'?':>12}   {WARN}unknown{RESET}")
    else:
        good = host_ram >= rec_ram_gb
        tight = host_ram >= (need_ram_mb / 1024)
        ok = ok and (good or tight)
        print(f"  {'RAM':10} {rec_ram_gb:>10.1f}G {host_ram:>10.1f}G   {_status(good, tight)}")
    # CPU
    good = host_cpu >= rec_cpu
    ok = ok and (host_cpu >= 2)
    print(f"  {'CPU cores':10} {rec_cpu:>11}  {host_cpu:>11}    {_status(good, host_cpu >= 2)}")
    # Disk
    if free_disk is None:
        print(f"  {'Disk free':10} {need_disk_gb:>10}G {'?':>12}   {WARN}unknown{RESET}")
    else:
        good = free_disk >= need_disk_gb * 1.3
        tight = free_disk >= need_disk_gb
        ok = ok and tight
        print(f"  {'Disk free':10} {need_disk_gb:>10}G {free_disk:>10.1f}G   {_status(good, tight)}")
    print("  " + "-" * 52)

    # virtualization hint (Linux)
    if sys.platform.startswith("linux"):
        try:
            with open("/proc/cpuinfo") as f:
                if not any(x in f.read() for x in ("vmx", "svm")):
                    print(WARN + "  [!] CPU virtualization (VT-x/AMD-V) not detected "
                          "— enable it in BIOS." + RESET)
        except Exception:
            pass

    print((OK + "  [✓] This computer can run the selected lab.\n" if ok else
           WARN + "  [!] Below recommended — the lab may swap or fail to boot all VMs.\n"
           "      Trim components in config.yml, or run fewer machines.\n") + RESET)
    return ok


def sudo(cmd):
    """Prefix sudo when not already root (POSIX only)."""
    is_root = getattr(os, "geteuid", lambda: 0)() == 0
    return cmd if is_root else "sudo " + cmd


def install_vagrant():
    print(INFO + "[*] Vagrant not found — installing..." + RESET)
    if IS_WINDOWS:
        if shutil.which("choco"):
            run("choco install vagrant virtualbox -y")
            return have("vagrant")
        if shutil.which("winget"):
            run("winget install --silent Hashicorp.Vagrant Oracle.VirtualBox")
            return have("vagrant")
        print(WARN + "    Install Vagrant: https://developer.hashicorp.com/vagrant/install" + RESET)
        print(WARN + "    and VirtualBox:  https://www.virtualbox.org/wiki/Downloads" + RESET)
        return False
    ver = "2.4.9"
    deb = f"vagrant_{ver}-1_amd64.deb"
    ok = run(f"wget -q https://releases.hashicorp.com/vagrant/{ver}/{deb} "
             f"&& {sudo(f'dpkg -i {deb}')} || {sudo('apt -f install -y')}; rm -f {deb}")
    return ok == 0 and have("vagrant")


def install_ansible_linux():
    print(INFO + "[*] Ansible not found — installing (pip)..." + RESET)
    run(f'{PY} -m pip install --user -q '
        f'"ansible-core>=2.16" "pywinrm>=0.4.3" requests-ntlm pyyaml')
    return have("ansible-playbook") or have("ansible")


def setup_ansible_in_wsl():
    """Install a MODERN Ansible + pywinrm into an isolated venv inside WSL.
    Avoids the distro's ancient apt Ansible (2.2) and PEP-668 restrictions."""
    print(INFO + "    Installing Ansible into an isolated venv inside WSL..." + RESET)
    print(INFO + "    (enter your WSL sudo password if prompted)" + RESET)
    cmds = (
        "sudo apt-get update -y && "
        "sudo apt-get install -y python3-venv python3-pip && "
        f"python3 -m venv {WSL_VENV} && "
        f"{WSL_VENV}/bin/pip install -q --upgrade pip && "
        f"{WSL_VENV}/bin/pip install -q 'ansible-core>=2.16' pywinrm requests-ntlm pyyaml"
    )
    run(f'wsl bash -lc "{cmds}"')
    return have_wsl_ansible()


def ensure_prereqs(cfg):
    """Check the tools MAD needs and install whatever is missing.
    On Windows: Vagrant runs natively, Ansible runs in WSL."""
    print(ACC + "[*] Checking prerequisites..." + RESET)
    ok = True

    # ---- Vagrant (native on every OS) ----
    if have("vagrant"):
        print(OK + "  [✓] Vagrant" + RESET)
    else:
        if install_vagrant():
            print(OK + "  [✓] Vagrant installed" + RESET)
        else:
            ok = False
            print(ERR + "  [x] Vagrant missing — install it, then re-run." + RESET)

    # ---- Ansible ----
    if IS_WINDOWS:
        # The Ansible control node CANNOT run on native Windows -> use WSL.
        if have_wsl_ansible():
            print(OK + "  [✓] Ansible (in WSL)" + RESET)
        elif shutil.which("wsl"):
            print(WARN + "  [!] WSL found but Ansible not installed in it." + RESET)
            if input("      Install Ansible inside WSL now? (y/N): ").lower() == "y" \
                    and setup_ansible_in_wsl():
                print(OK + "  [✓] Ansible installed in WSL" + RESET)
            else:
                ok = False
        else:
            ok = False
            print(ERR + "  [x] Ansible can't run on native Windows." + RESET)
            print(WARN + "      Install WSL first:  wsl --install  (then reboot)," + RESET)
            print(WARN + "      re-run me, and I'll set up Ansible inside WSL." + RESET)
            print(WARN + "      See docs/WINDOWS.md for the full setup." + RESET)
    else:
        if have("ansible-playbook") or install_ansible_linux():
            print(OK + "  [✓] Ansible" + RESET)
            if subprocess.call(f'{PY} -c "import winrm"', shell=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) != 0:
                run(f'{PY} -m pip install --user -q pywinrm requests-ntlm')
        else:
            ok = False
            print(ERR + "  [x] Ansible install failed — run: pip install ansible-core pywinrm" + RESET)

    # ---- Ansible collections (via WSL on Windows) ----
    if (IS_WINDOWS and have_wsl_ansible()) or (not IS_WINDOWS and have("ansible-galaxy")):
        print(INFO + "  [*] Installing Ansible collections (AD modules)..." + RESET)
        run_ansible("ansible-galaxy collection install -r requirements.yml -p ./collections")

    # ---- provider-specific Vagrant plugin ----
    plugin = PROVIDER_INFO.get(cfg.get("provider", ""), {}).get("plugin")
    if plugin and have("vagrant"):
        installed = subprocess.run("vagrant plugin list", shell=True,
                                   capture_output=True, text=True).stdout
        if plugin not in installed:
            print(INFO + f"  [*] Installing Vagrant plugin {plugin}..." + RESET)
            run(f"vagrant plugin install {plugin}")
        if cfg.get("provider") == "vmware":
            print(INFO + "  [i] VMware also needs the 'VMware Vagrant Utility':" + RESET)
            print(INFO + "      https://developer.hashicorp.com/vagrant/install/vmware" + RESET)

    print((OK + "[✓] Prerequisites ready." if ok else
           WARN + "[!] Some tools are still missing (see above)." ) + RESET)
    return ok


def main():
    splash()                      # flickering boot intro, once per launch
    while True:
        cfg = load_config()
        banner(cfg)
        menu(cfg)
        c = input("\n  " + ACC + "mad>" + RESET + " ").strip()
        if c == "1":
            ensure_prereqs(cfg)
        elif c == "2":
            enable_full(cfg); deploy(load_config())
        elif c == "3":
            configure(cfg); deploy(load_config())
        elif c == "4":
            cfgref = to_wsl(CONFIG_FILE) if IS_WINDOWS else CONFIG_FILE
            run_ansible(f"ansible-playbook playbooks/reset-vulns.yml -e @'{cfgref}'")
        elif c == "5":
            run("vagrant status", cwd=provider_dir(cfg))
        elif c == "6":
            run("vagrant halt", cwd=provider_dir(cfg))
        elif c == "7":
            if input(WARN + "Delete the whole lab? This cannot be undone (y/N): " + RESET).lower() == "y":
                run("vagrant destroy -f", cwd=provider_dir(cfg))
        elif c == "8":
            show_status(cfg, live=True)
        elif c == "9":
            check_requirements(cfg)
        elif c == "10":
            choose_provider(cfg)
        elif c == "11":
            fix_vmware_host_net(cfg)
        elif c == "12":
            run_roe()
        elif c == "13":
            gen_inventory()
        elif c == "14":
            show_map(cfg)
        elif c == "0":
            print(ACC + "  The gate closes behind you. See you in the Upside Down.\n" + RESET)
            break
        else:
            print(ERR + "  Unknown option." + RESET)
        input(INFO + "\n  Enter to continue..." + RESET)


if __name__ == "__main__":
    sys.exit(main())
