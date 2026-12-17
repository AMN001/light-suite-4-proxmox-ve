<p align="center">
  <img src="docs/screenshots/social-preview.png" alt="Light Suite 4 Proxmox VE" width="820">
</p>

<h1 align="center">Light Suite 4 Proxmox VE</h1>

<p align="center">
  <b>A simple web dashboard for your single Proxmox VE home server</b><br>
  ZFS &amp; SMART · patch manager · snapshots &amp; rollback · hardware &amp; guest control
</p>

<p align="center">
  <b>English</b> · <a href="README.de.md">Deutsch</a> · <a href="README.es.md">Español</a>
</p>

<p align="center">
  <img alt="License: AGPL-3.0" src="https://img.shields.io/badge/license-AGPL--3.0-orange">
  <img alt="Proxmox VE 8+" src="https://img.shields.io/badge/Proxmox%20VE-8%2B-E57000">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-blue">
  <img alt="No dependencies" src="https://img.shields.io/badge/dependencies-none-brightgreen">
  <img alt="Languages" src="https://img.shields.io/badge/languages-DE%20%7C%20EN%20%7C%20ES-lightgrey">
</p>

---

## Why?

The Proxmox VE web interface is powerful, but many everyday homelab tasks take a lot of clicks or need the shell: checking ZFS and disk health, looking for updates in every container, taking a snapshot before a patch day, rolling back after a failed update.

**Light Suite 4 Proxmox VE** bundles exactly these tasks on one clear page. It is a **single Python file** that runs directly on the Proxmox host – no Docker, no database, no extra packages.

> Made for people at home who run **one** Proxmox server and want to make everyday tasks easier.

## Features

### ZFS & SMART
- Pool status, storage space with colored fill level, datasets & snapshots as a tree
- SMART table for all drives: health, temperature, power-on hours, wear, bad sectors
- Start a scrub (with confirmation)
- Manual snapshots of your data datasets – plus "Proxmox system before upgrade" if the host runs on ZFS

### Patch manager
- Checks the **host**, all **LXC containers** and **Linux VMs** (via QEMU Guest Agent) for updates
- Update LXCs **with an automatic snapshot beforehand** – only containers that actually have updates
- Optional nightly pre-check via cron, so the report is ready in the morning
- Host and Windows VMs are never rebooted automatically

### VM & LXC snapshots
- All snapshots at a glance, create single or **bulk snapshots** (e.g. before patch day)
- **Rollback** to the newest snapshot with confirmation and optional "start afterwards"
- Delete snapshots

### Hardware & control
- Start, reboot, shut down (with ACPI fallback) or force-stop VMs and containers
- CPU, RAM (incl. ZFS ARC), swap, load, uptime, highest temperature
- Temperatures & fans (lm-sensors), top CPU consumers mapped to their VM/LXC

### General
- Login with your Proxmox **root** account (checked against the Proxmox API)
- **HTTPS** with the existing Proxmox certificate, CSRF protection, login rate limiting
- **Self-check** at startup shows missing requirements and how to fix them
- Dark & light mode, **German / English / Spanish** (switch with one click on the flag)

## Screenshots

| | |
|:---:|:---:|
| <img src="docs/screenshots/snapshots.png" alt="VM & LXC snapshots"><br>VM & LXC snapshots with rollback | <img src="docs/screenshots/patch-manager.png" alt="Patch manager"><br>Patch manager |
| <img src="docs/screenshots/smart.png" alt="SMART values"><br>SMART values of all drives | <img src="docs/screenshots/hardware.png" alt="Hardware & control"><br>Hardware & control |
| <img src="docs/screenshots/zfs-storage.png" alt="ZFS storage"><br>ZFS storage space | <img src="docs/screenshots/light-mode.png" alt="Light mode"><br>Light mode |

<p align="center">
  <img src="docs/screenshots/languages.png" alt="German, English, Spanish" width="820">
</p>

<sub>Screenshots were taken with demo data.</sub>

## Requirements

- Proxmox VE **8 or newer** (single node; Python 3.11 is already included)
- Login as `root@pam` **without** two-factor authentication
- Recommended: `smartmontools` and `lm-sensors`

## Installation

Run all commands as **root on the Proxmox host** (*Node → Shell* in the Proxmox UI or via SSH):

```bash
# 1. Recommended packages
apt update
apt install -y smartmontools lm-sensors
sensors-detect --auto

# 2. Download the script
mkdir -p /opt/light-suite
wget -O /opt/light-suite/light_suite.py \
  https://raw.githubusercontent.com/AMN001/light-suite-4-proxmox-ve/main/light_suite.py
chmod 700 /opt/light-suite/light_suite.py

# 3. Install and start the service
wget -O /etc/systemd/system/light-suite.service \
  https://raw.githubusercontent.com/AMN001/light-suite-4-proxmox-ve/main/docs/light-suite.service
systemctl daemon-reload
systemctl enable --now light-suite
```

Then open **`https://<proxmox-ip>:8888`** in your browser and log in with `root` and the root password.
The certificate warning is normal – it is the same certificate as the Proxmox UI on port 8006.

**Optional – check for updates every night at 3:30 (only checks, installs nothing):**

```bash
echo '30 3 * * * root /usr/bin/python3 /opt/light-suite/light_suite.py --refresh-cache >/dev/null 2>&1' > /etc/cron.d/light-suite
```

### Linux VMs in the patch manager

Linux VMs (Debian/Ubuntu) are only **checked** – install updates inside the VM. This requires the QEMU Guest Agent:

1. In the VM: `apt install -y qemu-guest-agent && systemctl enable --now qemu-guest-agent`
2. In Proxmox: *VM → Options → QEMU Guest Agent* → **Yes**
3. Shut the VM down completely and start it again

## Update

```bash
wget -O /opt/light-suite/light_suite.py \
  https://raw.githubusercontent.com/AMN001/light-suite-4-proxmox-ve/main/light_suite.py
systemctl restart light-suite
```

## Uninstall

```bash
systemctl disable --now light-suite
rm -f /etc/systemd/system/light-suite.service /etc/cron.d/light-suite
rm -rf /opt/light-suite /var/tmp/light_suite_cache.json
systemctl daemon-reload
```

## Security notes

- **Do not expose it to the internet.** Use port 8888 only in your home network or via VPN – no port forwarding on your router.
- If the Proxmox firewall is active, allow TCP port 8888 from your home network (*Datacenter → Firewall*).
- Two-factor authentication for root is not supported.
- A snapshot is **not a backup**. Keep regular backups (e.g. Proxmox Backup Server or vzdump).

## Notifications: let the system tell you

Light Suite is for the moment when you want to look or act yourself. For everything else, the host should notify you on its own. Proxmox VE already includes everything needed for that, so please set it up as well:

| Tool | Reports | Where |
|---|---|---|
| **Proxmox VE notifications** | Backups, available updates and all mails to `root` | *Datacenter → Notifications* |
| **ZED** (ZFS Event Daemon) | Degraded pools, faulty disks, scrub errors | `/etc/zfs/zed.d/zed.rc` |
| **smartd** (smartmontools) | Failing SMART values of your drives | `/etc/smartd.conf` |

1. **Proxmox VE notifications:** Under *Datacenter → Notifications*, check the default target or add your own (mail via SMTP, Gotify or webhook, e.g. ntfy or Discord) and use **Test**. Messages from ZED and smartd go to the local `root` user and are forwarded through the same system ([Proxmox VE docs](https://pve.proxmox.com/pve-docs/chapter-notifications.html)).
2. **Check ZED and smartd:**

```bash
# 1. ZED: report ZFS errors to root
grep -E '^ZED_EMAIL_ADDR|^ZED_NOTIFY_VERBOSE' /etc/zfs/zed.d/zed.rc
#    expected: ZED_EMAIL_ADDR="root"  (otherwise set it, then:)
systemctl restart zfs-zed

# 2. smartd: report drive errors to root
grep -v '^#' /etc/smartd.conf | grep DEVICESCAN
#    expected: DEVICESCAN ... -m root ...
systemctl enable --now smartd
```

Details: [ZFS e-mail notification](https://pve.proxmox.com/pve-docs/chapter-sysadmin.html#_configure_e_mail_notification) in the Proxmox VE documentation.

## FAQ

**Does it work in a cluster?** 
It only shows the guests of the node it runs on. It is designed for a single server.

**Does it change anything on my system on its own?** 
No. Everything happens only after you click – risky actions ask for confirmation first. The nightly cron job only checks for updates.

**Something is missing or not working?** 
Look at the self-check box at the top of the page. If that doesn't help, please open an [issue](../../issues).

## Trademark notice

Light Suite 4 Proxmox VE is an independent community project. It is not affiliated with, endorsed or sponsored by Proxmox Server Solutions GmbH. Proxmox® is a registered trademark of Proxmox Server Solutions GmbH. The name "Proxmox VE" is used here only to describe compatibility.

## License

Free of charge and open source under the **GNU AGPL-3.0** with additional terms according to Section 7 – see [LICENSE](LICENSE) and the header of `light_suite.py`.

- You may use, modify and share the script.
- Modified versions must stay open source under the same license.
- The footer "© 2026 by AMN - Moreno IT-SUPPORT" must remain visible and unchanged.

Provided **"as is", without any warranty**. Use at your own risk.

---

<p align="center">© 2026 by AMN - Moreno IT-SUPPORT</p>
