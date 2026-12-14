# Running MAD on Windows

**Short version:** Vagrant + VirtualBox run on Windows; **Ansible runs inside
WSL2**. `mad.py` does this split for you automatically — on Windows it runs
every `vagrant` command natively and every `ansible` command inside WSL.

Why the split: the Ansible **control node cannot run on native Windows** (it
needs POSIX — that's the `os.get_blocking` crash you hit). This is an Ansible
limitation, not a MAD one, and it's the same reason GOAD tells Windows users to
use WSL.

---

## One-time setup

1. **Install VirtualBox + Vagrant on Windows** (native). `mad.py` option
   **[1] Install required tools** will try `winget`/`choco`, or grab them from
   virtualbox.org and developer.hashicorp.com.

2. **Install WSL2 + Ubuntu** (PowerShell as admin, then reboot):
   ```powershell
   wsl --install
   ```

3. **Let `mad.py` install Ansible inside WSL** — re-run `python mad.py`, choose
   **[1]**; it detects WSL and installs a **modern Ansible into an isolated venv**
   at `~/.mad-ansible` (works on Ubuntu *or* Debian WSL). It deliberately does
   **not** use `apt install ansible` — several distros still ship Ansible 2.2
   (Python 2), which is far too old for the collection-based playbooks and has
   no `ansible-galaxy collection` subcommand.

4. **Fix WSL2 → host-only networking (important).** By default WSL2 is NAT'd and
   **cannot reach** the VirtualBox host-only network (`172.16.56.0/24`) where
   the lab VMs live, so Ansible/WinRM can't connect. Use **mirrored networking**
   (Windows 11 22H2+). Create `C:\Users\<you>\.wslconfig`:
   ```ini
   [wsl2]
   networkingMode=mirrored
   ```
   Then `wsl --shutdown` and reopen. WSL now shares the Windows network stack,
   including the host-only adapter.

   *Older Windows / no mirrored mode?* Run the Ansible control node in a small
   Linux VM attached to the same host-only network instead, or add a static
   route from WSL to the host-only subnet.

---

## Recommended: keep the repo inside WSL

`/mnt/c` is world-writable, which makes Ansible **ignore `ansible.cfg`** (MAD
works around this by pinning `ANSIBLE_CONFIG`, but WinRM runs and file perms are
still cleaner natively). For the smoothest run, copy the project into the WSL
home and launch from Windows pointing there — or simply clone it twice. At
minimum, running from `/mnt/c` works because `mad.py` sets `ANSIBLE_CONFIG`
explicitly.

---

## What `mad.py` does on Windows (so you can do it by hand if needed)

| Step | Where | Command |
|------|-------|---------|
| Inventory | Windows | `python -I scripts\gen_inventory.py` |
| Bring up VMs | Windows | `cd providers\virtualbox && vagrant up` |
| Provision | WSL | `wsl bash -lc "export PATH=~/.mad-ansible/bin:$PATH; export ANSIBLE_CONFIG=…; cd /mnt/c/…/ansible && ansible-playbook playbooks/site.yml -e @…/config.yml"` |

The Linux box (DND-SERVER) is reached over SSH using the Vagrant-managed key;
`mad.py` translates its Windows path to `/mnt/c/...` for WSL automatically.

---

## "Black screen" and slow / stuck `vagrant up`

**Black VirtualBox window is normal.** These boxes boot *headless*, so the
preview stays black until WinRM is ready. To actually watch a boot, set
`vm_gui: true` in `config.yml`.

**Easiest fix: use VMware instead of VirtualBox.** VMware Workstation coexists
with Hyper-V/WSL2, so there's no slowdown and nothing to disable. Install VMware
Workstation, then in `mad.py` press **[9]** and pick VMware (or set
`provider: vmware` in `config.yml`). The controller installs the
`vagrant-vmware-desktop` plugin; you also install the one-time
[VMware Vagrant Utility](https://developer.hashicorp.com/vagrant/install/vmware).
Everything else (same boxes, same IPs, same Ansible) is identical.

**Why VirtualBox is slow here.** Installing WSL2 enables the
Windows Hypervisor Platform, and VirtualBox 7 then runs its VMs *through*
Hyper-V, which is much slower. Windows Server first-boot can take 10–20+ minutes,
so Vagrant's WinRM wait can time out and drop you back to the menu even though
the VM is still coming up. The Vagrantfile now waits ~30 min per box, but you
have three ways to make it bearable:

1. **Build in stages (recommended).** Don't boot all 7 at once. In `config.yml`:
   ```yaml
   install_root_ad:  true
   install_child_ad: false
   install_adcs:     false
   ```
   Build HAWKINS (2 Windows + 1 Linux) first, confirm it works, then flip the
   others on and build again. `vagrant up` only touches machines not yet created.

2. **Give it RAM + patience.** Each Windows VM wants ~3 GB; 6 of them need ~20 GB.
   Run menu **[8]** to see the gap on your machine. Re-running `[2]` resumes where
   it left off — already-created boxes are skipped.

3. **Go faster by removing the Hyper-V tax (recommended if boots time out).**
   If `vagrant up` times out on WinRM even for a single box, VirtualBox-under-
   Hyper-V is the cause. Best fix — **switch WSL to v1 and turn Hyper-V off**, so
   VirtualBox runs natively *and* you keep WSL for Ansible. In an **admin**
   PowerShell:
   ```powershell
   wsl -l -v                       # note your distro name + version
   wsl --set-version Debian 1      # convert to WSL1 (Ansible still works)
   bcdedit /set hypervisorlaunchtype off
   ```
   Reboot. Also disable Settings → Core Isolation → **Memory Integrity** if on
   (it forces Hyper-V back). Undo later with
   `bcdedit /set hypervisorlaunchtype auto`.
   - Bonus: **WSL1 shares the Windows network**, so you can skip the
     `.wslconfig` mirrored-networking step — Ansible in WSL1 reaches
     `172.16.56.x` directly.
   - Verify: VirtualBox no longer shows a turtle icon / "VT-x in use by Hyper-V",
     and a single `vagrant up MAD-VECNA-DC01` reaches login in ~2–3 min.

   *Alternative — the Hyper-V provider.* Keep Hyper-V on and run the VMs on it
   instead of VirtualBox (gusztavvargadr boxes support it). Needs a
   `providers/hyperv/Vagrantfile`; ask and I'll add one. Hyper-V networking works
   differently (no VirtualBox-style host-only), so IPs are handled differently.

### Diagnose one box before building the lab
```
cd providers\virtualbox
vagrant up MAD-VECNA-DC01       # build a single machine, with vm_gui: true to watch
```
Reaches the Windows login screen in a couple of minutes → you're fine, flip the
rest on. Takes 15+ min or VirtualBox shows a turtle → apply the Hyper-V fix above.

## VMware on Windows: the host-only network (important)

VMware on Windows creates the lab's host-only **VMnet** for the VMs, but it often
**doesn't give the Windows host an IP on it** — the host adapter ends up on a
`169.254.x` APIPA address. Result: the host (and WSL behind it) has no route to
`172.16.56.0/24`, so Ansible gets "connection refused / timed out" even though
the VMs are up with their IPs. (Symptom: `Test-NetConnection 172.16.56.110 -Port
5985` shows `SourceAddress` = your Wi-Fi/LAN, not `172.16.56.1`.)

**MAD fixes this automatically.** After `vagrant up`, `mad.py` finds the lab's
VMware adapter and assigns it `172.16.56.1` (you'll get one admin/UAC prompt).
You can re-run it any time from menu **[11] Fix VMware lab network** — needed
again after a VMware service restart, which resets the adapter.

**For a truly permanent fix** (survives VMware restarts with no prompt), set it
once in **Virtual Network Editor** (Run as admin): select the lab VMnet (the one
your VMs' *Network Adapter 2* uses) → **Subnet IP `172.16.56.0`**, mask
`255.255.255.0`, **uncheck "Use local DHCP service"** → Apply. The host then
keeps `172.16.56.1` on that VMnet across reboots.

Once the host is on `172.16.56.1`, WSL2 (even NAT) can usually reach the lab
through it; if not, use mirrored networking (above) or WSL1.

## VMware on Windows: static IPs + when users appear

Two VMware-on-Windows specifics MAD handles for you:

- **Static IPs (how it works now).** VMware on Windows won't auto-configure the
  host-only (second) adapter, so the lab IP isn't up inside the guest when
  `vagrant up` finishes. Rather than set it with a Vagrant shell provisioner —
  which uploads a script over WinRM and gets force-closed by VMware's WinRM right
  after the NIC step (`HTTPClient::KeepAliveDisconnected` / WSMAN 995) — MAD does
  **not** provision networking in the Vagrantfile at all. Instead:
    - The `vmware/` Vagrantfile pins each Windows VM's WinRM NAT forward to a
      deterministic host port: `55000 + last octet` (so `172.16.56.110` →
      `127.0.0.1:55110`).
    - `gen_inventory.py` points Ansible at `127.0.0.1:<that port>` — the same NAT
      channel Vagrant itself uses — instead of the (not-yet-up) lab IP.
    - The Ansible `base` role's first task assigns `172.16.56.x` to the host-only
      adapter from over that NAT connection. Because Ansible rides the NAT
      adapter, configuring the *other* adapter never drops its own session, and
      it deliberately does **not** restart WinRM.
  Net effect: no flaky provisioner upload, and the IP is applied with Ansible's
  real wait/retry. On **VirtualBox** the host-only IP comes up on its own, so
  Ansible connects straight to `172.16.56.x` (none of the above applies).
- **WSL must be able to reach `172.16.56.x`.** Ansible runs in WSL. It reaches
  Windows VMs via `127.0.0.1:55xxx` (NAT, always works from WSL), but the Linux
  VM and your own tools still use the lab subnet, so keep WSL able to reach it:
  WSL1 shares the Windows network (works out of the box); WSL2 needs
  `networkingMode=mirrored` in `.wslconfig` (see step 4 above). Check with
  `wsl bash -lc "ping 172.16.56.110"` after provisioning completes.

**When do the AD users/groups/vulns appear?** Only **after** `vagrant up` finishes
building every enabled machine **and** the Ansible step runs successfully. The
boxes come up blank; `mad.py` then runs Ansible, which promotes the forest and
creates all users, groups, ACLs, delegation and ADCS templates on the DC. If
`vagrant up` fails on any machine, Ansible never starts — so you'll see no users
until the whole pipeline completes. Build HAWKINS-only first (menu **[3]**) to
get through it faster.

## Quick checklist if provisioning can't connect

- `wsl --status` shows version 2, and `.wslconfig` has `networkingMode=mirrored`.
- From WSL: `ping 172.16.56.110` reaches the DC (if not → networking, step 4).
- From WSL: `nc -vz 172.16.56.110 5985` (WinRM) succeeds after `vagrant up`.
- `vagrant status` (Windows) shows the VMs running.
