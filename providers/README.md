# Providers

Each subfolder is a self-contained way to stand up the **vanilla** boxes.
They all read the same `../../config.yml` (toggles, box names) and
`../../data/machines.yml` (names, IPs, sizing), so a machine only ever has
**one** IP definition across the whole project.

Providers never configure Active Directory — that is 100% Ansible's job.
This is the provider / provisioning split that makes MAD reproducible.

| Provider | Status | Notes |
|----------|--------|-------|
| `virtualbox/` | ✅ working | Free. Lab net `172.16.56.0/24`. Conflicts with Hyper-V/WSL2 on Windows (can be slow). |
| `vmware/`     | ✅ working | VMware Workstation/Fusion. **Coexists with Hyper-V/WSL2** — best pick on Windows with WSL. Needs the `vagrant-vmware-desktop` plugin + VMware Vagrant Utility. |
| `libvirt/`    | ✅ working | KVM/QEMU (Linux). Needs `vagrant-libvirt` + an isolated net `mad_lab_net`. |

Pick one with `mad.py` menu **[9]** (it auto-detects what's installed) or set
`provider:` in `config.yml`. All three read the same `machines.yml`, so IPs and
sizing are identical across providers.

### Changing the lab subnet (one place)
The lab uses `172.16.56.0/24` to avoid VirtualBox's default `192.168.56.0/24`
host-only adapter (otherwise VMware refuses to create its vmnet — "would collide
with another device"). If `172.16.56.x` also clashes on your machine, edit the
`prefix` and host `ip:`/`dns:` values in **`data/machines.yml`** and run menu
**[11]** (regenerate). The DC IPs used by Ansible are derived from that file, so
you only change it in one place.

### Adding a provider
1. Create `providers/<name>/Vagrantfile`.
2. Loop `data/machines.yml`, respect the `config.yml` component toggles.
3. Give each Windows host a static IP on an **isolated** network and WinRM.
4. That's it — `scripts/gen_inventory.py` already produces the Ansible
   inventory from the same `machines.yml`, independent of provider.
