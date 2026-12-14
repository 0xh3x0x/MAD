# MAD — Reconciliation against the Notion build docs

This records what changed in the IaC scaffold after cross-checking the Notion
export (Credentials, Vulnerabilities, Final MindMAP, ADCS pages, ALT Attack
Paths, per-host pages). Where the notes disagreed with themselves (drafts),
the **authoritative source** chosen is noted.

## 1. Corrections to the first scaffold (my guesses → your real config)

| Area | First scaffold (guessed) | Real config (Notion) |
|------|--------------------------|----------------------|
| Kerberoast targets | svc.backup, svc.mssql | **svc.dustin** (`HTTP/cerebro.hawkins.mad`), **svc.mssql** (`MSSQLSvc/ARCADE-PC01.HAWKINS.MAD:1433`) |
| AS-REP target | nancy.wheeler | **will.byers** |
| svc.mssql domain | LAB | **HAWKINS** |
| karen.wheeler domain | LAB | **HAWKINS** |
| MSSQL vuln | linked server + appuser impersonate sa | **svc.mssql IMPERSONATE karen.wheeler**, xp_cmdshell/**xp_dirtree** coercion |
| HAWKINS ACL | single GenericAll → hidden "one" | **9-edge domino chain** (holly→Hellfire→max→Arcade_Users→will→GMSA→svc.dustin→steve→Linux Users; karen→eleven→vecna) |
| GMSA | — | **HawkinsGMSA$** read by will.byers; KCD to `ldap/vecna-dc01` |
| Shadow Credentials | — | **eleven GenericWrite → vecna** (msDS-KeyCredentialLink) |
| ADCS ESC set | 1,2,3,**6,10,14** + Certifried | **1,2,3,5,8** + Certifried (6/10/14 are Notion stubs → disabled) |
| ESC5 | missing | **CA-object ACL** → HAWKINS\Administrator (Issue&Manage + Manage CA) |
| ESC template names | MAD-ESC1/2/3 | **Starcourt-User-ESC1**, **Starcourt-ESC2**, **Starcourt-Enrollment-Agent** |
| CA name | STARCOURT-DC-CA (ok) | **STARCOURT-DC-CA** (notes drift: STARCOURT-DC01-CA) |
| STARCOURT host | STARCOURT-DC | **STARCOURT-DC03** (fits DC01/DC02/DC03) |
| LAB delegation | SeEnableDelegation on svc.mgmt | **svc.web**: SeEnableDelegationPrivilege **+ WriteProperty msDS-AllowedToDelegateTo on BRENNER-DC02$**; unconstrained delegation on LAB-SYSTEM01 |
| LAB web vuln | LFI + upload (classic ASP) | **RFI + upload**, IIS/PHP app-pool as **LAB\svc.web** |
| BYERS SeImpersonate | svc.mgmt (ok) | svc.mgmt + Remote Management Users; LLMNR task `copy \\ProjectZ\SecretFiles`; autologon **dr.ellis** |
| Coercion | — | **PrinterBug (Spooler) + PetitPotam** enabled |
| Users | ~12 invented | **real roster** with real passwords (all three domains) |

## 2. Naming drift in the notes — decisions made

Your notes were written over time and drift between drafts. Canonical picks:

- **Domain names:** `HAWKINS.MAD`, `LAB.HAWKINS.MAD`, `STARCOURT.MAD`
  (authoritative: Credentials page + CROSS-Domain Trust page). Ignored the
  older `HAWKINS.LOCAL` / `LABS` / `LABS.HAWKINS.LOCAL` seen in early setup
  scripts.
- **svc.dustin vs svc_dustin:** used `svc.dustin` (MindMAP), alias `svc_dustin`.
  Password `ilovedustin!!` (Credentials page) — a setup script used
  `danddgame!`; pick one and delete the other.
- **dustin.henderson vs dustin.handerson:** used `dustin.henderson`
  (Credentials), alias `dustin.handerson` (GPO page).
- **MSSQL host name:** MindMAP Segment C calls it `WHEELER-LAPTOP`; everywhere
  else it's **ARCADE-PC01**. Used ARCADE-PC01.
- **svc.web vs web.svc:** used `svc.web` (grants reference it), alias `web.svc`.
  ⚠️ **No password for svc.web in the Credentials page** — I set a placeholder
  (`WebSvc@Lab1983!`) in `data/users_lab.yml`. Replace with the real one.
- **IPs:** your notes show conflicting IPs (VECNA .110/.10/.100, ARCADE
  .120/.146). For a fresh IaC build I kept the clean host-only scheme in
  `data/machines.yml` (`.110/.115/.120/.125/.130/.135/.155`). Change there if
  you want to match the running env (e.g. ARCADE .146) — it's the single source.

## 3. What's implemented vs backlog

**Implemented (enabled: true in `data/vulns.yml`, with a role):**
the full HAWKINS ACL chain, GMSA read + KCD, Kerberoast/AS-REP, MSSQL
impersonation + xp_dirtree, karen RDP-session (tscon) + WDigest, Linux keytab,
LAB unconstrained delegation, svc.web SeEnableDelegation + KCD-write on the DC,
IIS web vuln, SeImpersonate, LLMNR victim, SMB-signing-off, PrinterBug/PetitPotam,
both trusts, ADCS ESC1/2/3/5/8 + Certifried.

**Backlog (enabled: false — documented but not built, or my stubs):**
GPO abuse (needs a `vuln-gpo` role), WSUS, LAPS, Zerologon, Defender exclusions,
ADCS ESC6/10/14. The GPO-abuse path is fully documented in your ALT Attack
Paths — it's the best next role to add.

## 4. Things to double-check on a real build

- **svc.web password** (placeholder — see §2).
- **ESC5 CA ACL** is applied via PSPKI `Set-CertificationAuthorityAcl`; if PSPKI
  isn't present the task logs and skips — set it in `certsrv.msc → Security`.
- **ESC1 bridge** (`HAWKINS\Domain Admins` enroll on Starcourt-User-ESC1) is
  emitted only if the `bridge` param is present on `STAR-ESC1` (it is).
- **Web app**: the role ships the themed **Hawkins National Laboratory** PHP
  portal (`roles/vuln-host/files/hawkins-lab/`) with **RFI** (the `?page=` router
  in `index.php`) and **unrestricted upload** (`upload.php` -> `/uploads/`). It is
  deployed on IIS via FastCGI/PHP and the DefaultAppPool runs as `LAB\svc.web`
  (`webapp.yml`), so a dropped script executes in the service-account context.
- Validate the ADCS templates post-build with `certipy find -vulnerable`.
