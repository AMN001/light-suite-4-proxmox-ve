<p align="center">
  <img src="docs/screenshots/social-preview.png" alt="Light Suite 4 Proxmox VE" width="820">
</p>

<h1 align="center">Light Suite 4 Proxmox VE</h1>

<p align="center">
  <b>Ein einfaches Web-Dashboard für deinen Proxmox-VE-Server zu Hause</b><br>
  ZFS &amp; SMART · Patch-Manager · Snapshots &amp; Rollback · Hardware &amp; Gaststeuerung
</p>

<p align="center">
  <a href="README.md">English</a> · <b>Deutsch</b> · <a href="README.es.md">Español</a>
</p>

<p align="center">
  <img alt="Lizenz: AGPL-3.0" src="https://img.shields.io/badge/Lizenz-AGPL--3.0-orange">
  <img alt="Proxmox VE 8+" src="https://img.shields.io/badge/Proxmox%20VE-8%2B-E57000">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-blue">
  <img alt="Keine Abhängigkeiten" src="https://img.shields.io/badge/Abh%C3%A4ngigkeiten-keine-brightgreen">
  <img alt="Sprachen" src="https://img.shields.io/badge/Sprachen-DE%20%7C%20EN%20%7C%20ES-lightgrey">
</p>

---

## Warum?

Die Proxmox-VE-Oberfläche kann viel, aber viele Alltagsaufgaben im Homelab brauchen viele Klicks oder die Shell: ZFS und Festplatten prüfen, in jedem Container nach Updates schauen, vor dem Patch-Tag Snapshots anlegen, nach einem missglückten Update zurückspielen.

**Light Suite 4 Proxmox VE** bündelt genau diese Aufgaben auf einer übersichtlichen Seite. Es ist **eine einzige Python-Datei**, die direkt auf dem Proxmox-Host läuft – kein Docker, keine Datenbank, keine Zusatzpakete.

> Gedacht für alle, die zu Hause **einen** Proxmox-Server betreiben und sich den Alltag erleichtern wollen.

## Funktionen

### ZFS & SMART
- Pool-Status, Speicherplatz mit farbigem Füllstand, Datasets & Snapshots als Baum
- SMART-Tabelle aller Laufwerke: Zustand, Temperatur, Betriebsstunden, Verschleiß, defekte Sektoren
- Scrub starten (mit Rückfrage)
- Manuelle Snapshots der Daten-Datasets – plus „Proxmox-System vor Upgrade“, wenn der Host auf ZFS läuft

### Patch-Manager
- Prüft **Host**, alle **LXC-Container** und **Linux-VMs** (über den QEMU Guest Agent) auf Updates
- LXCs **mit automatischem Snapshot vorab** aktualisieren – nur Container, die wirklich Updates haben
- Optional nächtliche Vorabprüfung per Cron, damit der Bericht morgens bereitsteht
- Host und Windows-VMs werden nie automatisch neu gestartet

### VM- & LXC-Snapshots
- Alle Snapshots auf einen Blick, einzelne oder **Massen-Snapshots** (z. B. vor dem Patch-Tag)
- **Rollback** auf den neuesten Snapshot mit Rückfrage und optional „danach starten“
- Snapshots löschen

### Hardware & Steuerung
- VMs und Container starten, neu starten, herunterfahren (mit ACPI-Fallback) oder hart stoppen
- CPU, RAM (inkl. ZFS-ARC), Swap, Last, Laufzeit, höchste Temperatur
- Temperaturen & Lüfter (lm-sensors), Top-CPU-Verbraucher mit Zuordnung zur VM/LXC

### Allgemein
- Anmeldung mit dem Proxmox-**root**-Konto (Prüfung über die Proxmox-API)
- **HTTPS** mit dem vorhandenen Proxmox-Zertifikat, CSRF-Schutz, Sperre nach Fehlversuchen
- **Selbstprüfung** beim Start zeigt fehlende Voraussetzungen und deren Behebung
- Dunkel- & Hellmodus, **Deutsch / Englisch / Spanisch** (Umschalten mit einem Klick auf die Flagge)

## Screenshots

| | |
|:---:|:---:|
| <img src="docs/screenshots/snapshots-de.png" alt="VM- & LXC-Snapshots"><br>VM- & LXC-Snapshots mit Rollback | <img src="docs/screenshots/patch-manager.png" alt="Patch-Manager"><br>Patch-Manager |
| <img src="docs/screenshots/smart.png" alt="SMART-Werte"><br>SMART-Werte aller Laufwerke | <img src="docs/screenshots/hardware.png" alt="Hardware & Steuerung"><br>Hardware & Steuerung |
| <img src="docs/screenshots/zfs-storage.png" alt="ZFS-Speicherplatz"><br>ZFS-Speicherplatz | <img src="docs/screenshots/light-mode.png" alt="Hellmodus"><br>Hellmodus |

<p align="center">
  <img src="docs/screenshots/languages.png" alt="Deutsch, Englisch, Spanisch" width="820">
</p>

<sub>Die Screenshots wurden mit Beispieldaten erstellt.</sub>

## Voraussetzungen

- Proxmox VE **8 oder neuer** (Einzelserver; Python 3.11 ist bereits enthalten)
- Anmeldung als `root@pam` **ohne** Zwei-Faktor-Anmeldung
- Empfohlen: `smartmontools` und `lm-sensors`

## Installation

Alle Befehle als **root auf dem Proxmox-Host** ausführen (*Knoten → Shell* in der Proxmox-Oberfläche oder per SSH):

```bash
# 1. Empfohlene Pakete
apt update
apt install -y smartmontools lm-sensors
sensors-detect --auto

# 2. Script herunterladen
mkdir -p /opt/light-suite
wget -O /opt/light-suite/light_suite.py \
  https://raw.githubusercontent.com/AMN001/light-suite-4-proxmox-ve/main/light_suite.py
chmod 700 /opt/light-suite/light_suite.py

# 3. Dienst einrichten und starten
wget -O /etc/systemd/system/light-suite.service \
  https://raw.githubusercontent.com/AMN001/light-suite-4-proxmox-ve/main/docs/light-suite.service
systemctl daemon-reload
systemctl enable --now light-suite
```

Danach im Browser **`https://<IP-des-Proxmox>:8888`** öffnen und mit `root` und dem root-Passwort anmelden.
Die Zertifikatswarnung ist normal – es ist dasselbe Zertifikat wie bei der Proxmox-Oberfläche auf Port 8006.

**Optional – jede Nacht um 3:30 Uhr nach Updates suchen (nur Prüfung, es wird nichts installiert):**

```bash
echo '30 3 * * * root /usr/bin/python3 /opt/light-suite/light_suite.py --refresh-cache >/dev/null 2>&1' > /etc/cron.d/light-suite
```

### Linux-VMs im Patch-Manager

Linux-VMs (Debian/Ubuntu) werden nur **geprüft** – Updates bitte in der VM selbst installieren.
Voraussetzung ist der QEMU Guest Agent:

1. In der VM: `apt install -y qemu-guest-agent && systemctl enable --now qemu-guest-agent`
2. In Proxmox: *VM → Optionen → QEMU Guest Agent* → **Ja**
3. VM einmal komplett herunterfahren und wieder starten

## Aktualisieren

```bash
wget -O /opt/light-suite/light_suite.py \
  https://raw.githubusercontent.com/AMN001/light-suite-4-proxmox-ve/main/light_suite.py
systemctl restart light-suite
```

## Deinstallieren

```bash
systemctl disable --now light-suite
rm -f /etc/systemd/system/light-suite.service /etc/cron.d/light-suite
rm -rf /opt/light-suite /var/tmp/light_suite_cache.json
systemctl daemon-reload
```

## Sicherheitshinweise

- **Nicht ins Internet freigeben.** Port 8888 nur im Heimnetz oder über VPN nutzen – keine Portfreigabe im Router.
- Ist die Proxmox-Firewall aktiv, TCP-Port 8888 aus dem Heimnetz erlauben (*Rechenzentrum → Firewall*).
- Zwei-Faktor-Anmeldung für root wird nicht unterstützt.
- Ein Snapshot ist **kein Backup**. Regelmäßige Backups (z. B. Proxmox Backup Server oder vzdump) bleiben Pflicht.

## Benachrichtigungen: das System melden lassen

Die Light Suite ist für den Moment gedacht, in dem du selbst nachsehen oder handeln willst. Für alles andere sollte sich der Host von selbst melden. Proxmox VE bringt dafür schon alles mit, bitte richte es zusätzlich ein:

| Werkzeug | Meldet | Wo |
|---|---|---|
| **Proxmox-VE-Benachrichtigungen** | Backups, verfügbare Updates und alle Mails an `root` | *Rechenzentrum → Benachrichtigungen* |
| **ZED** (ZFS Event Daemon) | Degradierte Pools, defekte Platten, Scrub-Fehler | `/etc/zfs/zed.d/zed.rc` |
| **smartd** (smartmontools) | Schlechter werdende SMART-Werte der Laufwerke | `/etc/smartd.conf` |

1. **Proxmox-VE-Benachrichtigungen:** Unter *Rechenzentrum → Benachrichtigungen* das Standardziel prüfen oder ein eigenes anlegen (Mail per SMTP, Gotify oder Webhook, z. B. ntfy oder Discord) und mit **Test** ausprobieren. Meldungen von ZED und smartd gehen an den lokalen Benutzer `root` und werden über dasselbe System weitergeleitet ([Proxmox-VE-Doku](https://pve.proxmox.com/pve-docs/chapter-notifications.html)).
2. **ZED und smartd prüfen:**

```bash
# 1. ZED: ZFS-Fehler an root melden
grep -E '^ZED_EMAIL_ADDR|^ZED_NOTIFY_VERBOSE' /etc/zfs/zed.d/zed.rc
#    erwartet: ZED_EMAIL_ADDR="root"  (sonst eintragen und:)
systemctl restart zfs-zed

# 2. smartd: Laufwerksfehler an root melden
grep -v '^#' /etc/smartd.conf | grep DEVICESCAN
#    erwartet: DEVICESCAN ... -m root ...
systemctl enable --now smartd
```

Details: [ZFS-E-Mail-Benachrichtigung](https://pve.proxmox.com/pve-docs/chapter-sysadmin.html#_configure_e_mail_notification) in der Proxmox-VE-Dokumentation.


## Häufige Fragen

**Funktioniert es im Cluster?** 
Es zeigt nur die Gäste des Knotens, auf dem es läuft. Gedacht ist es für einen einzelnen Server.

**Ändert das Tool etwas von selbst?**
Nein. Alles passiert erst nach deinem Klick – riskante Aktionen fragen vorher nach. Der nächtliche Cron-Job sucht nur nach Updates.

**Etwas fehlt oder funktioniert nicht?** 
Schau zuerst in den Kasten „Selbstprüfung“ oben auf der Seite. Hilft das nicht, eröffne bitte ein [Issue](../../issues).

## Markenhinweis

Light Suite 4 Proxmox VE ist ein unabhängiges Community-Projekt. Es steht in keiner Verbindung zur Proxmox Server Solutions GmbH und wird von ihr weder unterstützt noch gesponsert. Proxmox® ist eine eingetragene Marke der Proxmox Server Solutions GmbH. Der Name „Proxmox VE“ wird hier nur verwendet, um die Kompatibilität zu beschreiben.

## Lizenz

Kostenlos und quelloffen unter der **GNU AGPL-3.0** mit Zusatzbedingungen nach § 7 – siehe [LICENSE](LICENSE) und den Kopf von `light_suite.py`.

- Du darfst das Script nutzen, ändern und weitergeben.
- Geänderte Versionen müssen unter derselben Lizenz offen bleiben.
- Der Footer „© 2026 by AMN - Moreno IT-SUPPORT“ muss sichtbar und unverändert bleiben.

Bereitgestellt **„wie es ist“, ohne jede Gewährleistung**. Nutzung auf eigenes Risiko.

---

<p align="center">© 2026 by AMN - Moreno IT-SUPPORT</p>
