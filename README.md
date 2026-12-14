<p align="center">
  <img src="assets/MAD-logo.png" width="820" alt="MAD — MindFlayer's Active Directory">
</p>

<h1 align="center">M·A·D — MindFlayer's Active Directory</h1>

<p align="center">
  <b>A multi-forest Active Directory attack lab you build from code.</b><br>
  Vanilla Windows boxes in → a fully-weaponised three-domain, two-forest AD out.<br>
  One command. Vagrant boots the machines, Ansible makes them vulnerable.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/provision-Ansible-EE0000?style=for-the-badge&logo=ansible&logoColor=white">
  <img src="https://img.shields.io/badge/providers-VMware%20·%20VirtualBox%20·%20libvirt-1A6AFF?style=for-the-badge&logo=vmware&logoColor=white">
  <img src="https://img.shields.io/badge/focus-Active%20Directory-8A2BE2?style=for-the-badge&logo=windows&logoColor=white">
  <img src="https://img.shields.io/badge/difficulty-realistic-FF8C00?style=for-the-badge">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/domains-3-111?style=flat-square">
  <img src="https://img.shields.io/badge/forests-2-111?style=flat-square">
  <img src="https://img.shields.io/badge/machines-7-111?style=flat-square">
  <img src="https://img.shields.io/badge/build-one%20command-39FF74?style=flat-square">
  <img src="https://img.shields.io/badge/license-educational-111?style=flat-square">
</p>

<p align="center">
  <a href="https://mindflayer-realm.vercel.app/">
    <img src="https://img.shields.io/badge/🌐_Companion_site-Visit-FF2A2A?style=for-the-badge">
  </a>
</p>

<p align="center">
  <b><a href="https://mindflayer-realm.vercel.app/">mindflayer-realm.vercel.app</a></b> — the themed companion site, with the
  install guide, lab overview and topology, built in Next.js + React.
</p>

---

> *"The gate is open. Three domains. Two forests. One Mind Flayer.*
> *Reach the root — or become the architecture."*

**MAD** is a deliberately-vulnerable Active Directory lab for learning and practising
enterprise attack & defence — in the same spirit as GOAD, but **infrastructure-as-code
from the ground up**. It starts from plain `gusztavvargadr/windows-server-2019` boxes and
lays down every user, group, ACL, delegation, certificate template, trust and host
misconfiguration with **Ansible** you can read, diff and toggle. Nothing is pre-baked.

<p align="center">
  <img src="assets/mad-controller.png" width="720" alt="The MAD controller">
</p>

---

## Contents

- [Why MAD](#why-mad)
- [The lab](#the-lab)
- [Attack surface](#attack-surface)
- [Requirements](#requirements)
- [Install](#install)
- [The controller](#the-controller)
- [Machines](#machines)
- [How it's built](#how-its-built)
- [Logs & troubleshooting](#logs--troubleshooting)
- [Safety](#-safety)

---

## Why MAD

| | |
|---|---|
| 🧩 **Code, not snapshots** | Every misconfiguration is a line of YAML in [`data/`](data/). Read the whole attack surface, change it, rebuild it. |
| 🌐 **Multi-forest by design** | A parent/child domain **and** a second forest across a trust — the relationships real engagements turn on. |
| 🔁 **One safe button** | `[2] Set up the lab` builds, resumes a half-finished build, and repairs a wedged DC — all the same command. |
| 🎨 **It looks the part** | A themed controller with a flickering boot splash, a live status strip, an ASCII lab map, and clean file logs. |
| 🧱 **Toggle anything** | Build one forest or all three. Flip AD CS, the child domain, Sysmon, or individual vuln classes on and off. |

---

## The lab

```
                        ┌───────────────────────────── forest trust ─────────────────────────────┐
                        │                                                                          │
        ╔═══════════════╧═══════════════╗                                   ╔══════════════════════╧═══════════╗
        ║        HAWKINS.MAD            ║                                   ║          STARCOURT.MAD            ║
        ║        (forest root)          ║                                   ║     (second forest · AD CS)       ║
        ║                               ║                                   ║                                   ║
        ║  VECNA-DC01     .110  DC      ║                                   ║  STARCOURT-DC03   .155  DC + CA   ║
        ║  ARCADE-PC01    .120  MSSQL   ║                                   ╚═══════════════════════════════════╝
        ║  DND-SERVER     .125  Linux   ║
        ╚═══════════════╤═══════════════╝
                        │ parent / child trust
        ╔═══════════════╧═══════════════╗
        ║     LAB.HAWKINS.MAD           ║            subnet   172.16.56.0/24
        ║     (child domain)            ║            network  host-only · isolated
        ║                               ║
        ║  BRENNER-DC02   .115  DC      ║
        ║  LAB-SYSTEM01   .130  Web/IIS ║
        ║  BYERS-PC01     .135  Worksta ║
        ╚═══════════════════════════════╝
```

- **HAWKINS.MAD** — the forest root: the primary DC, a domain-joined **MSSQL** server, and a **Linux** host in the realm.
- **LAB.HAWKINS.MAD** — a **child domain** with its own DC, a vulnerable **web server**, and a workstation.
- **STARCOURT.MAD** — a **separate forest** running **Active Directory Certificate Services**, reached over a cross-forest trust.

> 💡 `python3 mad.py` → **[14] Lab map** renders this topology live in your terminal, with each host and IP.

---

## Attack surface

MAD covers the techniques that matter on real internal engagements. Categories only — **the lab
hands you no walkthroughs; working the paths out is the point.**

| Domain of AD | What you'll practise |
|---|---|
| 🔐 **ACL abuse** | Object-takeover primitives and multi-step permission chains across users, groups and computers. |
| 🎫 **Kerberos** | Kerberoasting, AS-REP roasting, and **unconstrained / constrained** delegation. |
| 🪪 **Shadow & gMSA** | Shadow-credential abuse and Group Managed Service Account password retrieval. |
| 📜 **AD CS** | Misconfigured PKI — **ESC1 / ESC2 / ESC3 / ESC5 / ESC8** and **Certifried (CVE-2022-26923)**. |
| 🗄️ **MSSQL** | A domain-joined SQL Server: logins, impersonation and link abuse inside the directory. |
| 🖥️ **Host & network** | LLMNR/NBT-NS, SMB-signing relay targets, WDigest cleartext, and **coercion** (PrinterBug / PetitPotam). |
| 🌐 **Web → AD** | A deliberately vulnerable IIS/PHP app on LAB-SYSTEM01 as a foothold into the domain. |
| ⚙️ **Dangerous privileges** | `SeEnableDelegationPrivilege`, `SeImpersonatePrivilege` and friends. |
| 🌉 **Trusts** | Parent/child and cross-forest trust abuse, including **SID history**. |
| 🐧 **Linux in AD** | A realm-joined Linux host and the credential material it leaves behind. |

When a build finishes, open the **Rules of Engagement** from the controller (**[12] Mission briefing**)
for your objectives and scope.

---

## Requirements

| | Minimum | Recommended |
|---|---|---|
| **CPU** | 4 cores, VT-x / AMD-V on | 8+ cores |
| **RAM** | 24 GB (partial lab) | 32 GB — the full 7-host lab asks ~18.5 GB of guest RAM |
| **Disk** | 100 GB free | 120 GB+ SSD |
| **Hypervisor** | VMware Workstation **or** VirtualBox (libvirt/KVM supported) | — |
| **Tooling** | Vagrant · Python 3.9+ · Ansible | installed for you by `[1]` |

> **Ansible can't run on native Windows.** On a Windows host, `mad.py` runs Vagrant natively and
> Ansible inside **WSL 2** for you automatically — see [`docs/WINDOWS.md`](docs/WINDOWS.md).
> **[9] Can my computer run it?** sizes the enabled machines against your hardware before anything boots.

---

## Install

```bash
# 1 — clone
git clone https://github.com/0xh3x0x/MAD.git
cd MAD

# 2 — (optional) choose what to build
$EDITOR config.yml          # toggle root / child / adcs, provider, mode

# 3 — drive everything from the controller
python3 mad.py
#   [1]  Install required tools        (Vagrant, Ansible, collections, plugins)
#   [10] Choose hypervisor             (VMware / VirtualBox)   ← optional
#   [2]  Set up the lab                ← the one button that builds it all
```

`[2]` is **idempotent**: it boots any missing VMs, works out each host's state, and provisions only
what isn't done yet — fresh build, resume, or repair, all the same command. A full build is ~1–2 hours,
most of it Windows reboots during domain promotion. Leave it running.

<details>
<summary><b>Prefer to drive it by hand?</b></summary>

```bash
python3 -I scripts/gen_inventory.py                      # machines.yml -> inventory
cd providers/vmware && vagrant up && cd -                # boot vanilla boxes
cd ansible
ansible-galaxy collection install -r requirements.yml -p ./collections
ansible-playbook playbooks/site.yml -e @../config.yml    # provision everything
```
</details>

---

## The controller

`python3 mad.py` opens with a flickering **Hawkins-lights** boot splash, then a themed menu with a
live forest-status strip. Set `MAD_NO_SPLASH=1` to skip the intro.

```
  ── BUILD ───────────────────────────────
  [1]  Install required tools
  [2]  Set up the lab      (safe to re-run — builds / resumes / repairs)
  [3]  Pick forests, then set up
  [4]  Re-apply the vulnerabilities
  ── RUN ─────────────────────────────────
  [5]  Machine status (vagrant)
  [6]  Pause the lab
  [7]  Delete the lab
  ── INSPECT ─────────────────────────────
  [8]  Network health check  (live: VM / ping / service)
  [9]  Can my computer run it?
  [14] Lab map  (ASCII topology)
  ── SETTINGS ────────────────────────────
  [10] Choose hypervisor (VirtualBox / VMware)
  [11] Fix VMware lab network (host adapter)
  [12] Mission briefing (ROE)
  [13] Refresh machine list
```

---

## Machines

| Host | Domain | IP | Role |
|---|---|---|---|
| **VECNA-DC01** | HAWKINS.MAD | `172.16.56.110` | Forest-root Domain Controller |
| **ARCADE-PC01** | HAWKINS.MAD | `172.16.56.120` | Member · MSSQL |
| **DND-SERVER** | HAWKINS.MAD | `172.16.56.125` | Realm-joined Linux host |
| **BRENNER-DC02** | LAB.HAWKINS.MAD | `172.16.56.115` | Child Domain Controller |
| **LAB-SYSTEM01** | LAB.HAWKINS.MAD | `172.16.56.130` | Member · Web (IIS/PHP) |
| **BYERS-PC01** | LAB.HAWKINS.MAD | `172.16.56.135` | Workstation |
| **STARCOURT-DC03** | STARCOURT.MAD | `172.16.56.155` | Domain Controller · AD CS |

---

## How it's built

```
data/            the whole lab as data — edit here
  machines.yml       hosts, memory, IPs, roles
  users_*.yml        users / groups / service accounts per domain
  vulns.yml          the misconfiguration matrix (toggle per entry)
ansible/
  playbooks/site.yml adaptive one-playbook build (detect → promote → join → objects → trusts → vulns)
  roles/             base · ad-forest · domain-member · ad-objects
                     vuln-acl · vuln-kerberos · vuln-adcs · vuln-mssql
                     vuln-host · vuln-privs · linux-kerberos
providers/           Vagrantfiles — vmware · virtualbox · libvirt
mad.py               the controller
```

Change the **data**, re-run `[2]`, and the lab follows. Add a user by editing
`data/users_<domain>.yml`; add a misconfiguration by adding an entry to `data/vulns.yml`.
See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the full design.

---

## Logs & troubleshooting

- `logs/debug.log` — full, verbose output of every Vagrant & Ansible run.
- `logs/error.log` — failures only, for a fast look at what broke.

The screen itself stays clean and themed; the detail goes to the files.
Build interrupted? Just run **[2]** again — it resumes, and auto-recreates a child DC that got
wedged mid-promotion. VMware host network out of sync? **[11] Fix VMware lab network**, then **[2]**.

---

## ⚠️ Safety

MAD is **insecure on purpose** — weak credentials, plaintext WinRM, disabled defences. Run it **only**
on an isolated **host-only / NAT** network that you control. **Never** bridge it to a shared network or
expose it to the internet, and use it only for learning and authorised training. No private keys are
committed; the Linux keypair is generated per deploy.

---

<p align="center">
  <sub>
    Built by <a href="https://github.com/0xh3x0x">0xh3x_</a> · a fan-made, Stranger-Things-themed
    training lab. Not affiliated with Netflix or the <i>Stranger Things</i> series.<br>
    <i>Friends don't lie. Service accounts do.</i>
  </sub>
</p>
