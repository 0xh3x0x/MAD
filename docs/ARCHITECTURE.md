# MAD — Architecture (IaC edition)

This document describes the re-architecture of MAD from **pre-baked Vagrant
Cloud boxes** to **vanilla boxes provisioned by Ansible** — the GOAD model,
extended.

---

## 1. Why the change

The original MAD shipped seven hand-built boxes (`MAD-AD/VECNA-DC01`, …) with
every user, ACL, delegation, GPO and cert template baked inside the image.
Nothing in the repo *defined* those misconfigurations, so they could not be
reviewed, diffed, versioned, or rebuilt. This edition inverts that:

| | Old MAD | New MAD |
|---|---|---|
| Box | custom 8 GB snapshot per host | one vanilla `gusztavvargadr/windows-server-2019` |
| Vulns live in | the image (opaque) | `data/` + `roles/vuln-*` (declarative) |
| Change a user | rebuild + re-upload box | edit YAML, re-run a role |
| Provider | VirtualBox only | VirtualBox / libvirt / (VMware) via a shared machine model |
| Review | impossible | `git diff` |

---

## 2. The provider / provisioning split

```
            config.yml          data/machines.yml
          (what to build)     (names, IPs, sizing)
                 │                     │
                 ▼                     ▼
        ┌─────────────────────────────────────┐
        │  PROVIDER  (providers/<name>/Vagrantfile)   → boots VANILLA boxes
        └─────────────────────────────────────┘
                 │ WinRM / SSH reachable
                 ▼
        ┌─────────────────────────────────────┐
        │  PROVISIONING (ansible/)             → lays down ALL AD content
        └─────────────────────────────────────┘
```

A provider only knows how to boot blank Windows/Linux and give it a static IP.
It never touches Active Directory. Swapping VirtualBox → libvirt changes
nothing about the lab's content. `scripts/gen_inventory.py` builds the Ansible
inventory from the **same** `machines.yml`, so an IP is defined exactly once.

---

## 3. Directory layout

```
MAD/
├── config.yml                 # component toggles, provider, box, mode
├── mad.py                     # controller: vagrant up -> ansible -> ROE
├── data/
│   ├── machines.yml           # hosts/IPs/sizing  (single source of truth)
│   ├── users_hawkins.yml      # users/groups/OUs per domain  (lab "content")
│   ├── users_lab.yml
│   ├── users_starcourt.yml
│   └── vulns.yml              # the vulnerability matrix (toggleable + flags)
├── providers/
│   ├── virtualbox/Vagrantfile
│   └── libvirt/Vagrantfile
├── ansible/
│   ├── ansible.cfg
│   ├── requirements.yml
│   ├── inventory/
│   │   ├── mad.yml            # AUTO-GENERATED from machines.yml (+ derived DC IPs)
│   │   └── group_vars/        # per-domain settings + connection creds (adjacent to inventory)
│   ├── playbooks/
│   │   ├── site.yml           # full ordered run
│   │   └── reset-vulns.yml    # re-apply only the vuln layer
│   └── roles/
│       ├── base               # rename, DNS, Defender/WDigest, Sysmon
│       ├── ad-forest          # root + child promotion, trusts, SIDHistory
│       ├── domain-member      # join servers/workstations
│       ├── ad-objects         # data-driven users/groups/OUs/SPNs
│       ├── linux-kerberos     # DND-SERVER SSSD + keytab
│       ├── vuln-acl           # GenericAll / WriteDacl / RBCD
│       ├── vuln-kerberos      # kerberoast / asrep / delegation
│       ├── vuln-adcs          # CA + ESC1/2/3/6/8/10/14 + Certifried
│       ├── vuln-mssql         # xp_cmdshell / linked server / impersonation
│       ├── vuln-privs         # SeImpersonate / SeEnableDelegation
│       └── vuln-host          # RDP session theft / LLMNR / web LFI+upload
└── scripts/
    ├── gen_inventory.py       # machines.yml -> inventory
    └── setup-host-linux.sh    # install vagrant/virtualbox/ansible on the host
```

---

## 4. Forest & trust map

```
        HAWKINS.MAD  (root)  ──── parent/child ───  LAB.HAWKINS.MAD (child)
        VECNA-DC01 .110                              BRENNER-DC02 .115
        ARCADE-PC01 .120 (MSSQL)                     LAB-SYSTEM01 .130 (web/deleg)
        DND-SERVER .125 (linux)                      BYERS-PC01   .135 (host vulns)
              │
              └──── cross-forest trust (SID filter OFF) ────  STARCOURT.MAD
                                                               STARCOURT-DC .155 (ADCS)
```

- **Parent/child** (`HAWKINS` ⇄ `LAB`): intra-forest, SID filtering relaxed →
  child-to-parent via forged **SIDHistory/ExtraSids** (`TRUST-01`).
- **Cross-forest** (`HAWKINS` ⇄ `STARCOURT`): SID-filter quarantine disabled →
  forest trust abuse + cross-forest ADCS (`TRUST-02`).

---

## 5. Vulnerability matrix

Full source: `data/vulns.yml`. Every entry is independently toggleable
(`enabled`), tagged with the role that applies it, and carries a CTF `flag`.

| ID | Host | Technique | Role |
|----|------|-----------|------|
| HWK-ACL-01 | VECNA-DC01 | GenericAll → hidden DA | vuln-acl |
| HWK-KRB-01 | (domain) | Kerberoasting | vuln-kerberos |
| HWK-KRB-02 | (domain) | AS-REP roasting | vuln-kerberos |
| HWK-KRB-03 | ARCADE-PC01 | Unconstrained delegation | vuln-kerberos |
| HWK-MSSQL-01 | ARCADE-PC01 | xp_cmdshell + linked server + impersonation | vuln-mssql |
| HWK-HOST-01 | VECNA-DC01 | RDP session cred theft (WDigest) | vuln-host |
| HWK-LNX-01 | DND-SERVER | Kerberos keytab leak | linux-kerberos |
| LAB-ACL-01 | BRENNER-DC02 | RBCD | vuln-acl |
| LAB-PRIV-01 | LAB-SYSTEM01 | SeEnableDelegationPrivilege | vuln-privs |
| LAB-WEB-01 | LAB-SYSTEM01 | LFI + unrestricted upload | vuln-host |
| LAB-PRIV-02 | BYERS-PC01 | SeImpersonatePrivilege (Potato) | vuln-privs |
| LAB-HOST-01 | BYERS-PC01 | LLMNR poisoning + LSASS cleartext | vuln-host |
| STAR-ESC1..14 | STARCOURT-DC | ADCS ESC1/2/3/6/8/10/14 | vuln-adcs |
| STAR-CERTIFRIED | STARCOURT-DC | CVE-2022-26923 | vuln-adcs |
| TRUST-01/02 | DCs | SIDHistory / forest trust | ad-forest |

> **Reconciled with the Notion build docs** — see `RECONCILIATION.md`. The
> real configured ADCS set is **ESC1/2/3/5/8 + Certifried** (ESC6/10/14 are
> Notion stubs, shipped disabled). The HAWKINS path is the full ACL domino
> chain + GMSA + Shadow Credentials, not a single ACL. `data/vulns.yml` is the
> source of truth; `RECONCILIATION.md` lists every correction and naming
> decision.

---

## 6. Build order (what `site.yml` enforces)

1. `base` on every Windows host (rename, DNS, attack-surface shaping).
2. Promote **root** forests (HAWKINS, STARCOURT) — parallel.
3. Promote **child** (BRENNER) — needs its parent first.
4. **Join** member servers/workstations.
5. **ad-objects** — users/groups/OUs/SPNs on each DC.
6. **Trusts** — cross-forest, once both roots exist.
7. **Vuln roles** — ACL, Kerberos, ADCS, MSSQL, privs, host.
8. **linux-kerberos** — DND-SERVER SSSD + keytab.

AD is sensitive to ordering and clock skew; promotion steps reboot and wait
for AD Web Services before continuing.

---

## 7. Extending the lab

- **Add a user:** append to `data/users_<domain>.yml`, re-run `ad-objects`.
- **Add a misconfig:** add an entry to `data/vulns.yml` and, if it's a new
  class, a task in the matching `vuln-*` role. Re-run `reset-vulns.yml`.
- **Add a host:** add it to `data/machines.yml`, regenerate inventory, add any
  role bindings in `site.yml`.
- **Add a provider:** drop `providers/<name>/Vagrantfile` (see providers/README).

---

## 8. Beyond GOAD — the roadmap

Implemented in this scaffold:
- Per-vuln **toggles + difficulty tiers** (`enabled`, `difficulty`).
- **Attack-surface modes** (`lab` vs `evade`) that flip Defender/AMSI/WDigest.
- **Blue-team telemetry**: Sysmon install in `base` (opt-in log shipper hook).
- **CTF flags** per vuln (`flag:`) ready for a scoring engine.
- Modern paths GOAD-v1 under-covers: RBCD end-to-end, ESC10/ESC14, Certifried.

Proposed next (all role-level, no infra change):
- **Scoring/flag engine** in `mad.py` that validates captured flags → ties into
  the Upside-Down ROE narrative (chapter completion).
- **Per-chapter snapshot/restore** (`vagrant snapshot save/restore` wrappers).
- **Detection lab**: ship an ELK/Wazuh collector box; map each vuln to the
  event IDs it should generate (purple-team view).
- **Shadow Credentials** (msDS-KeyCredentialLink), **gMSA** readers,
  **ADIDNS**, **WSUS/SCCM-style** abuse as additional `vuln-*` roles.
- **CI**: GitHub Action that runs `ansible-playbook --syntax-check` + yamllint
  on every PR, and optionally a single-DC smoke build.

---

## 9. Security notes (read before running)

- **Isolate the network.** Every credential here is deliberately weak and the
  WinRM config is plaintext/basic. Keep the lab on a host-only / isolated net.
- **No committed keys.** The old repo tracked `id_rsa`; this edition generates
  the Linux keypair per deploy (Vagrant) and `.gitignore`s all key material.
- **Secrets → vault.** `group_vars/all.yml` ships Vagrant-default creds for
  bootstrap only. Move anything else to `ansible-vault`.

## 10. Known caveats / TODO

- SQL Express and Sysmon download URLs rotate — pin/pre-stage for air-gapped runs.
- ADCS template creation via ADSI is the pragmatic path; validate the published
  templates with `Certify.exe find /vulnerable` or `certipy find` after a build.
- Run `ansible-playbook playbooks/site.yml --syntax-check` once collections are
  installed; this scaffold is validated for YAML/Jinja structure, not executed.
