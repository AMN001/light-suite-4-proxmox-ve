#!/usr/bin/env python3
#
# Light Suite 4 Proxmox VE
# Copyright (C) 2026 AMN - Moreno IT-SUPPORT
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, version 3.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
#
# ADDITIONAL TERMS (Section 7 b and c of the AGPL-3.0):
# 1. Every version of this program, modified or not, must display the author
#    attribution "© 2026 by AMN - Moreno IT-SUPPORT" visibly, legibly and with
#    unaltered wording on every page of its user interface, including the
#    login page. The contact link on "AMN" must be kept functional. The
#    attribution must not be removed, obscured, hidden or replaced.
# 2. Modified versions must be clearly marked as such and must not be
#    represented as the original version by AMN - Moreno IT-SUPPORT.
#
#
# NOTICE: 
# This script is provided free of charge. It is provided "as is",
# without warranty of any kind – no guarantee of functionality, freedom from
# errors or fitness for a particular purpose. Use at your own risk. No
# liability is accepted for damage, data loss or downtime, to the extent
# permitted by applicable law. Always create a backup before making changes
# to your system – a snapshot is not a backup.
#
#
# HINWEIS: 
# Dieses Script wird kostenlos zur Verfügung gestellt. Es wird ohne
# jede Gewährleistung bereitgestellt, so wie es ist – ohne Garantie auf
# Funktion, Fehlerfreiheit oder Eignung für einen bestimmten Zweck. Die Nutzung
# erfolgt auf eigenes Risiko. Für Schäden, Datenverlust oder Ausfälle wird
# keine Haftung übernommen, soweit gesetzlich zulässig. Vor Änderungen am
# System immer ein Backup anlegen – ein Snapshot ersetzt kein Backup.
#
#
# AMN - LIGHT-SUITE-4-PROXMOX-VE v1.0.2   20261221
#
#
# TRADEMARK: Independent community project – not affiliated with, endorsed or
# sponsored by Proxmox Server Solutions GmbH. Proxmox® is a registered
# trademark of Proxmox Server Solutions GmbH in the EU, the U.S. and other
# countries; it is used here only to describe compatibility.
#
# SPDX-License-Identifier: AGPL-3.0-only
import http.server
import socketserver
import subprocess
import urllib.parse
import urllib.request
import urllib.error
import html
import os
import sys
import glob
import secrets
import ssl
import hmac
import logging
import tempfile
import time
import json
import threading
import re
from datetime import datetime
#
##
_path_dirs = os.environ.get("PATH", "").split(os.pathsep)
for _d in ("/usr/local/sbin", "/usr/local/bin", "/usr/sbin", "/usr/bin", "/sbin", "/bin"):
    if _d not in _path_dirs:
        _path_dirs.append(_d)
os.environ["PATH"] = os.pathsep.join(d for d in _path_dirs if d)
##
#
PORT = 8888
SESSION_TTL = 3600 * 2
SESSIONS = {}
#
CACHE_FILE = "/var/tmp/light_suite_cache.json"
CACHE_LOCK = threading.RLock()
BIND_ADDR = "0.0.0.0"
#
ALLOWED_USERS = {"root@pam"}
#
PVE_API_TICKET_URL = "https://127.0.0.1:8006/api2/json/access/ticket"
#
TLS_CERT_CANDIDATES = [
    ("/etc/pve/local/pveproxy-ssl.pem", "/etc/pve/local/pveproxy-ssl.key"),
    ("/etc/pve/local/pve-ssl.pem", "/etc/pve/local/pve-ssl.key"),
]
#
USE_TLS = False
#
LOGIN_MAX_FAILS = 5
LOGIN_BLOCK_SECONDS = 300
LOGIN_FAILS = {}
LOGIN_LOCK = threading.Lock()
#
SESSION_LOCK = threading.Lock()
#
MAX_POST_BYTES = 64 * 1024
#
APT_UPDATE_TIMEOUT = 300
UPGRADE_TIMEOUT = 1800
#
SHUTDOWN_TIMEOUT = 180
#
ROLLBACK_TIMEOUT = 900
#
FORCE_STOP_AFTER_TIMEOUT = False
#
LOCAL_NODE = os.uname().nodename.split(".")[0]
#
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
#
LOG = logging.getLogger("light-suite")
#
LANGS = ("de", "en", "es")
DEFAULT_LANG = "de"
LANG_COOKIE = "pls_lang"
LANG_NAMES = {"de": "Deutsch", "en": "English", "es": "Español"}
JS_LOCALES = {"de": "de-DE", "en": "en-GB", "es": "es-ES"}
I18N_OPEN, I18N_CLOSE, I18N_SEP = "\u27e6", "\u27e7", "\u241f"
I18N_RE = re.compile("\u27e6([^\u27e6\u27e7]*)\u27e7")
I18N_JS_RE = re.compile("\u27ea([^\u27ea\u27eb]*)\u27eb")
I18N_HTML_KEY_RE = re.compile(r"<|&[#\w]+;")
_I18N_TL = threading.local()
#
def cur_lang():
    return getattr(_I18N_TL, "lang", DEFAULT_LANG)

def set_lang(lang):
    _I18N_TL.lang = lang if lang in LANGS else DEFAULT_LANG
#
def T(template, *args):
    return I18N_OPEN + I18N_SEP.join([template] + [str(a) for a in args]) + I18N_CLOSE
#
def _tr_lookup(tpl, lang, html_mode):
    if lang == DEFAULT_LANG or lang not in LANGS:
        return tpl
    idx = LANGS.index(lang) - 1
    entry = TRANSLATIONS_INDEX.get(_i18n_norm(tpl))
    if entry:
        s = entry[idx]
        return html.escape(s) if html_mode and not I18N_HTML_KEY_RE.search(tpl) else s
    
    entry = TRANSLATIONS_INDEX.get(_i18n_norm(html.unescape(tpl)))
    if entry:
        return html.escape(entry[idx]) if html_mode else entry[idx]
    return tpl


def translate_text(text, lang=None, html_mode=False):
    if not isinstance(text, str) or I18N_OPEN not in text:
        return text
    lang = lang or cur_lang()

    def repl(m):
        parts = m.group(1).split(I18N_SEP)
        out = _tr_lookup(parts[0], lang, html_mode)
        if len(parts) > 1:
            try:
                out = out.format(*parts[1:])
            except (IndexError, KeyError, ValueError):
                pass
        return out

    for _ in range(6):
        new = I18N_RE.sub(repl, text)
        if new == text:
            break
        text = new
    return text

def translate_js(text, lang=None):
    lang = lang or cur_lang()

    def repl(m):
        s = _tr_lookup(m.group(1), lang, False)
        return (json.dumps(s)[1:-1].replace("'", "\\u0027").replace("<", "\\u003c")
                .replace(">", "\\u003e").replace("&", "\\u0026"))

    return I18N_JS_RE.sub(repl, text)

#
def tr_de(text):
    return translate_text(text, DEFAULT_LANG, False)

#
def dec(text):
    return text if cur_lang() == "en" else text.replace(".", ",")

#
JOB_STATE = {
    "job_id": 0,
    "type": "",
    "running": False,
    "title": "",
    "progress": "",
    "output": "",
    "done": False
}
JOB_LOCK = threading.Lock()

def load_cache():
    with CACHE_LOCK:
        if os.path.exists(CACHE_FILE):
            try:
                with open(CACHE_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
    #
    return {"guests": [], "snapshots": [], "patch_report": "", "patch_time": T("Noch nie geprüft"), "snap_time": T("Noch nie aktualisiert")}

def save_cache(data):
    with CACHE_LOCK:
        #
        tmp = None
        try:
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(CACHE_FILE) or ".", prefix=".light_suite_", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, CACHE_FILE)
        except Exception as e:
            LOG.warning("Cache konnte nicht gespeichert werden: %s", e)
            if tmp and os.path.exists(tmp):
                try:
                    os.unlink(tmp)
                except Exception:
                    pass

# 
def update_cache(changes):
    with CACHE_LOCK:
        cache = load_cache()
        cache.update(changes)
        save_cache(cache)
        return cache

def ensure_carlito_font():
    #
    #
    font_dirs = ["/usr/share/fonts", "/usr/local/share/fonts"]
    found = []
    for d in font_dirs:
        if os.path.exists(d):
            found.extend(glob.glob(os.path.join(d, "**", "*Carlito*.ttf"), recursive=True))
    font_map = {}
    for path in found:
        name = os.path.basename(path).lower()
        if "bolditalic" in name:
            font_map["bolditalic"] = path
        elif "bold" in name:
            font_map["bold"] = path
        elif "italic" in name:
            font_map["italic"] = path
        elif "regular" in name:
            font_map["regular"] = path
    return font_map

CARLITO_FONTS = ensure_carlito_font()

#
def check_pam_auth(username, password):
    if not username or not password:
        return False, username
    if "@" not in username:
        username += "@pam"
    #
    if username not in ALLOWED_USERS:
        return False, username
    data = urllib.parse.urlencode({"username": username, "password": password}).encode("utf-8")
    #
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        req = urllib.request.Request(PVE_API_TICKET_URL, data=data, method="POST")
        with urllib.request.urlopen(req, context=ctx, timeout=15) as r:
            body = json.loads(r.read().decode("utf-8"))
        d = body.get("data") or {}
        #
        if d.get("NeedTFA") or not d.get("ticket"):
            return False, username
        return True, username
    except Exception:
        return False, username

# 
def login_block_remaining(ip):
    with LOGIN_LOCK:
        entry = LOGIN_FAILS.get(ip)
        if entry and entry["until"] > time.time():
            return int(entry["until"] - time.time()) + 1
        return 0

# 
def register_login_fail(ip):
    with LOGIN_LOCK:
        now = time.time()
        entry = LOGIN_FAILS.setdefault(ip, {"count": 0, "until": 0})
        if entry["until"] and entry["until"] <= now:
            entry["count"] = 0
            entry["until"] = 0
        entry["count"] += 1
        if entry["count"] >= LOGIN_MAX_FAILS:
            entry["until"] = now + LOGIN_BLOCK_SECONDS

# 
def reset_login_fails(ip):
    with LOGIN_LOCK:
        LOGIN_FAILS.pop(ip, None)

#
def create_session(user):
    token = secrets.token_hex(32)
    with SESSION_LOCK:
        now = time.time()
        #
        for t in [t for t, s in SESSIONS.items() if s["expires"] < now]:
            del SESSIONS[t]
        SESSIONS[token] = {"user": user, "expires": now + SESSION_TTL, "csrf": secrets.token_hex(32), "flash": ""}
    return token

def get_session(token):
    if not token:
        return None
    with SESSION_LOCK:
        sess = SESSIONS.get(token)
        if not sess:
            return None
        if sess["expires"] < time.time():
            SESSIONS.pop(token, None)
            return None
        sess["expires"] = time.time() + SESSION_TTL
        return sess

def destroy_session(token):
    with SESSION_LOCK:
        SESSIONS.pop(token, None)

def set_flash(token, content):
    with SESSION_LOCK:
        if token in SESSIONS:
            SESSIONS[token]["flash"] = content

def pop_flash(token):
    with SESSION_LOCK:
        sess = SESSIONS.get(token)
        if not sess:
            return ""
        content = sess.get("flash", "")
        sess["flash"] = ""
        return content

#
def run_cmd(cmd, timeout=60, input=None):
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, input=input)
        out = (res.stdout or "") + (res.stderr or "")
        return res.returncode, out.strip()
    except subprocess.TimeoutExpired:
        #
        #
        return 124, T("Zeitüberschreitung nach {0} s: {1}", timeout, " ".join(cmd))
    except Exception as e:
        return 1, str(e)

# 
def pvesh_json(path, extra=None, timeout=20):
    cmd = ["pvesh", "get", path, "--output-format", "json"] + (extra or [])
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if res.returncode != 0:
            return None
        return json.loads(res.stdout or "null")
    except Exception:
        return None

# 
def clean_tag(value, max_len=20):
    return "".join(c for c in value if c.isascii() and (c.isalnum() or c in "-_"))[:max_len]

#
def get_pools():
    rc, out = run_cmd(["zpool", "list", "-H", "-o", "name"], timeout=10)
    return [line.strip() for line in out.splitlines() if line.strip()] if rc == 0 else []

def get_datasets():
    rc, out = run_cmd(["zfs", "list", "-H", "-o", "name"], timeout=10)
    return [line.strip() for line in out.splitlines() if line.strip()] if rc == 0 else []

#
def get_pve_zfs_storage_paths():
    paths = []
    current_type = None
    try:
        with open("/etc/pve/storage.cfg", encoding="utf-8") as f:
            for line in f:
                if not line.strip() or line.lstrip().startswith("#"):
                    continue
                if not line[0].isspace():
                    current_type = line.split(":", 1)[0].strip()
                    continue
                parts = line.split()
                if current_type == "zfspool" and len(parts) >= 2 and parts[0] == "pool":
                    paths.append(parts[1].strip().rstrip("/"))
    except Exception:
        pass
    return paths

#
def get_host_root_dataset():
    rc, out = run_cmd(["findmnt", "-n", "-o", "SOURCE,FSTYPE", "/"], timeout=5)
    parts = out.split()
    if rc == 0 and len(parts) >= 2 and parts[1] == "zfs":
        return parts[0]
    return None

#
GUEST_DISK_RE = re.compile(r"^(vm|base|subvol|basevol)-\d+-(disk-\d+|state-.+|cloudinit)$")

#
def get_snapshot_datasets():
    rc, out = run_cmd(["zfs", "list", "-H", "-o", "name,type"], timeout=10)
    if rc != 0:
        return [], None, 0
    pve_paths = get_pve_zfs_storage_paths()
    host_root = get_host_root_dataset()
    data, hidden = [], 0
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        name, typ = parts[0].strip(), parts[1].strip()
        if name == host_root:
            continue
        base = name.rsplit("/", 1)[-1]
        rest = name.split("/", 1)[1] if "/" in name else ""
        excluded = (
            typ != "filesystem"                                   
            or not rest                                           
            or GUEST_DISK_RE.match(base) is not None              
            or name in pve_paths                                  
            or rest == "ROOT" or rest.startswith("ROOT/")         
        )
        if excluded:
            hidden += 1
        else:
            data.append(name)
    return data, host_root, hidden

def get_manual_zfs_snapshots():
    rc, out = run_cmd(["zfs", "list", "-H", "-t", "snapshot", "-o", "name"], timeout=10)
    return [line.strip() for line in out.splitlines() if "@manual_" in line] if rc == 0 else []

def run_scrub_all():
    pools = get_pools()
    #
    if not pools:
        return T("Keine ZFS-Pools gefunden.")
    msgs = []
    for p in pools:
        rc, out = run_cmd(["zpool", "scrub", p], timeout=15)
        msgs.append(T("Scrub für '{0}' erfolgreich gestartet.", p) if rc == 0 else T("Hinweis zu '{0}': {1}", p, out))
    return "\n".join(msgs)

def get_smart_info():
    rc, devs = run_cmd(["lsblk", "-dn", "-o", "NAME,TYPE"], timeout=10)
    #
    if rc != 0:
        return T("SMART-Fehler: {0}", devs)
    disks = [f"/dev/{line.split()[0]}" for line in devs.splitlines() if "disk" in line]
    if not disks:
        return T("Keine physischen Laufwerke gefunden.")
    result = []
    for d in disks:
        _, info = run_cmd(["smartctl", "-H", "-A", d], timeout=15)
        lines = [l for l in info.splitlines() if any(k in l for k in ["Model", "Serial", "overall-health", "Temperature", "Wear_Leveling", "Media_Wearout", "Percentage Used", "Reallocated_Sector"])]
        result.append(f"=== {d} ===\n" + ("\n".join(lines) if lines else T("Keine SMART-Details verfügbar.")))
    return "\n\n".join(result)

def fmt_bytes(value, digits=2):
    try:
        n = float(value)
    except (TypeError, ValueError):
        return "–"
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if n < 1024 or unit == "PB":

            return dec(f"{n:.0f} {unit}" if unit == "B" else f"{n:.{digits}f} {unit}")
        n /= 1024


def usage_bar(percent):
    try:
        p = max(0.0, min(100.0, float(percent)))
    except (TypeError, ValueError):
        return "–"
    cls = "crit" if p >= 90 else ("warn" if p >= 80 else "ok")

    return (f'<div class="usage"><div class="usage-bar"><div class="usage-fill {cls}" style="width:{p:.0f}%"></div></div>'
            f'<span class="num">{p:.0f} %</span></div>')

#
def state_badge(text, good):
    return f'<span class="badge {"run" if good else "bad"}">{html.escape(text)}</span>'

#
def raw_details(text):
    
    return f'<details class="raw"><summary>⟦Rohausgabe anzeigen⟧</summary><pre>{html.escape(text or T("Keine Ausgabe."))}</pre></details>'

#
def zpool_space_html():
    rc, out = run_cmd(["zpool", "list", "-H", "-p", "-o", "name,size,alloc,free,frag,cap,dedup,health"], timeout=10)
    _, raw = run_cmd(["zpool", "list"], timeout=10)
    #
    if rc != 0:
        return f"<pre>{html.escape(out or T('Keine Ausgabe.'))}</pre>"
    rows = ""
    for line in out.splitlines():
        f = line.split("\t")
        if len(f) < 8:
            continue
        name, size, alloc, free, frag, cap, dedup, health = f[:8]
        frag_txt = f"{frag} %" if frag.replace(".", "").isdigit() else "–"
        rows += f"""
            <tr>
              <td><strong>{html.escape(name)}</strong></td>
              <td class="num">{fmt_bytes(size)}</td>
              <td class="num">{fmt_bytes(alloc)}</td>
              <td class="num">{fmt_bytes(free)}</td>
              <td>{usage_bar(cap)}</td>
              <td class="num">{html.escape(frag_txt)}</td>
              <td class="num">{html.escape(dec(dedup))}x</td>
              <td>{state_badge(health, health == "ONLINE")}</td>
            </tr>"""
    if not rows:
        rows = '<tr><td colspan="8">⟦Keine ZFS-Pools gefunden.⟧</td></tr>'
    return f"""
        <table>
          <thead><tr><th>Pool</th><th class="num">⟦Größe⟧</th><th class="num">⟦Belegt⟧</th><th class="num">⟦Frei⟧</th>
          <th>⟦Füllstand⟧</th><th class="num">⟦Fragmentierung⟧</th><th class="num">Dedup</th><th>⟦Zustand⟧</th></tr></thead>
          <tbody>{rows}</tbody>
        </table>
        <div class="meta-bar"><span>⟦Füllstand: grün &lt; 80 % · orange ab 80 % · rot ab 90 %. ZFS sollte nicht über 80 % gefüllt werden.⟧</span></div>
        {raw_details(raw)}"""

#
def zfs_datasets_html():
    rc, out = run_cmd(["zfs", "list", "-H", "-p", "-t", "filesystem,volume,snapshot", "-o", "name,type,used,avail,refer,mountpoint"], timeout=15)
    _, raw = run_cmd(["zfs", "list", "-t", "filesystem,volume,snapshot"], timeout=15)
    #
    if rc != 0:
        return f"<pre>{html.escape(out or T('Keine Ausgabe.'))}</pre>"
    type_names = {"filesystem": "Dataset", "volume": "Volume", "snapshot": "Snapshot"}
    rows = ""
    for line in out.splitlines():
        f = line.split("\t")
        if len(f) < 6:
            continue
        name, typ, used, avail, refer, mnt = f[:6]
        depth = name.split("@")[0].count("/") + (1 if typ == "snapshot" else 0)
        short = name.split("@", 1)[1] if typ == "snapshot" else name.rsplit("/", 1)[-1]
        prefix = "@" if typ == "snapshot" else ""
        mnt_txt = "–" if mnt in ("-", "none", "legacy") and typ != "filesystem" else mnt
        rows += f"""
            <tr class="{'snaprow' if typ == 'snapshot' else ''}">
              <td style="padding-left:{14 + depth * 20}px" title="{html.escape(name)}">{html.escape(prefix + short)}</td>
              <td><span class="badge type t-{typ}">{type_names.get(typ, html.escape(typ))}</span></td>
              <td class="num">{fmt_bytes(used)}</td>
              <td class="num">{fmt_bytes(avail) if avail != "-" else "–"}</td>
              <td class="num">{fmt_bytes(refer)}</td>
              <td class="mono">{html.escape(mnt_txt)}</td>
            </tr>"""
    if not rows:
        rows = '<tr><td colspan="6">⟦Keine Datasets gefunden.⟧</td></tr>'
    return f"""
        <table>
          <thead><tr><th>⟦Name⟧</th><th>⟦Typ⟧</th><th class="num">⟦Belegt⟧</th><th class="num">⟦Verfügbar⟧</th>
          <th class="num">⟦Referenziert⟧</th><th>⟦Einhängepunkt⟧</th></tr></thead>
          <tbody>{rows}</tbody>
        </table>
        <div class="meta-bar"><span>⟦Belegt = inkl. Unter-Datasets und Snapshots · Referenziert = Daten, die nur dieses Dataset sieht. Den vollen Namen zeigt der Tooltip.⟧</span></div>
        {raw_details(raw)}"""

# 
def smart_html():
    rc, devs = run_cmd(["lsblk", "-dn", "-o", "NAME,TYPE"], timeout=10)
    #
    if rc != 0:
        return f"<pre>{html.escape(T('SMART-Fehler: {0}', devs))}</pre>"
    disks = [f"/dev/{line.split()[0]}" for line in devs.splitlines() if line.split()[-1:] == ["disk"]]
    if not disks:
        return "<pre>⟦Keine physischen Laufwerke gefunden.⟧</pre>"
    rows = ""
    raw_parts = []
    for d in disks:
        try:
            res = subprocess.run(["smartctl", "-j", "-i", "-H", "-A", d], capture_output=True, text=True, timeout=20)
            data = json.loads(res.stdout or "{}")
        except Exception:
            data = {}
        _, raw = run_cmd(["smartctl", "-H", "-A", "-i", d], timeout=20)
        raw_parts.append(f"=== {d} ===\n{raw}")

        model = data.get("model_name") or data.get("model_family") or "–"
        serial = data.get("serial_number") or "–"
        passed = (data.get("smart_status") or {}).get("passed")
        health = state_badge("OK", True) if passed is True else (state_badge(T("FEHLER"), False) if passed is False else "–")
        temp = (data.get("temperature") or {}).get("current")
        if isinstance(temp, (int, float)):
            tcls = "crit" if temp >= 60 else ("warn" if temp >= 50 else "")
            temp_txt = f'<span class="{tcls}">{temp} °C</span>'
        else:
            temp_txt = "–"
        hours = (data.get("power_on_time") or {}).get("hours")
        #
        hours_txt = (f"{hours:,} h" if cur_lang() == "en" else f"{hours:,} h".replace(",", ".")) if isinstance(hours, int) else "–"

        attrs = {a.get("id"): a for a in ((data.get("ata_smart_attributes") or {}).get("table") or [])}
        nvme = data.get("nvme_smart_health_information_log") or {}
        if "percentage_used" in nvme:
            wear_txt = T("{0} % verbraucht", nvme['percentage_used'])
        elif 177 in attrs or 233 in attrs or 231 in attrs:
            a = attrs.get(177) or attrs.get(233) or attrs.get(231)
            wear_txt = T("{0} % Rest", a.get('value'))
        else:
            wear_txt = "–"
        realloc = None
        if 5 in attrs:
            realloc = (attrs[5].get("raw") or {}).get("value")
        elif "media_errors" in nvme:
            realloc = nvme.get("media_errors")
        if isinstance(realloc, int):
            realloc_txt = f'<span class="{"crit" if realloc > 0 else ""}">{realloc}</span>'
        else:
            realloc_txt = "–"
        kind = "NVMe" if nvme else ("SSD" if data.get("rotation_rate") == 0 else ("HDD" if data.get("rotation_rate") else "–"))

        rows += f"""
            <tr>
              <td class="mono"><strong>{html.escape(d)}</strong></td>
              <td>{html.escape(kind)}</td>
              <td>{html.escape(model)}</td>
              <td class="mono">{html.escape(serial)}</td>
              <td>{health}</td>
              <td class="num">{temp_txt}</td>
              <td class="num">{hours_txt}</td>
              <td class="num">{html.escape(wear_txt)}</td>
              <td class="num">{realloc_txt}</td>
            </tr>"""
    return f"""
        <table>
          <thead><tr><th>⟦Gerät⟧</th><th>⟦Art⟧</th><th>⟦Modell⟧</th><th>⟦Seriennummer⟧</th><th>⟦Zustand⟧</th>
          <th class="num">⟦Temperatur⟧</th><th class="num">⟦Betriebsstunden⟧</th><th class="num">⟦Verschleiß⟧</th><th class="num">⟦Defekte Sektoren⟧</th></tr></thead>
          <tbody>{rows}</tbody>
        </table>
        <div class="meta-bar"><span>⟦Temperatur: orange ab 50 °C, rot ab 60 °C · Defekte Sektoren = neu zugewiesene Sektoren (HDD/SSD) bzw. Medienfehler (NVMe); alles über 0 beobachten.⟧</span></div>
        {raw_details(chr(10).join(raw_parts))}"""

# 
def fetch_pve_guests_live():
    #
    data = pvesh_json("/cluster/resources", extra=["--type", "vm"])
    if isinstance(data, list):
        guests = []
        for r in data:
            #
            if r.get("node") != LOCAL_NODE:
                continue
            #
            if r.get("template"):
                continue
            gtype = r.get("type")
            if gtype not in ("lxc", "qemu") or r.get("vmid") is None:
                continue
            vmid = str(r["vmid"])
            guests.append({"type": gtype, "vmid": vmid, "name": r.get("name") or f"{gtype}-{vmid}", "status": r.get("status", "unknown")})
        return sorted(guests, key=lambda x: int(x["vmid"]))

    # 
    guests = []
    rc, out = run_cmd(["pct", "list"], timeout=8)
    if rc == 0:
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 3 and parts[0].isdigit():
                guests.append({"type": "lxc", "vmid": parts[0], "status": parts[1], "name": parts[-1]})
    rc, out = run_cmd(["qm", "list"], timeout=8)
    if rc == 0:
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 3 and parts[0].isdigit():
                guests.append({"type": "qemu", "vmid": parts[0], "name": parts[1], "status": parts[2]})
    return sorted(guests, key=lambda x: int(x["vmid"]))

# 
def find_guest(gtype, vmid):
    if gtype not in ("lxc", "qemu") or not vmid.isdigit():
        return None
    for g in fetch_pve_guests_live():
        if g["type"] == gtype and g["vmid"] == vmid:
            return g
    return None

#
def fetch_guest_snapshots(g):
    data = pvesh_json(f"/nodes/{LOCAL_NODE}/{g['type']}/{g['vmid']}/snapshot")
    snaps = []
    if isinstance(data, list):
        for s in data:
            name = s.get("name", "")
            #
            if not name or name == "current":
                continue
            info = []
            snaptime = int(s.get("snaptime") or 0)
            if snaptime:
                info.append(datetime.fromtimestamp(snaptime).strftime("%d.%m.%Y %H:%M"))
            desc = (s.get("description") or "").strip()
            if desc:
                info.append(desc)
            if s.get("vmstate"):
                #
                info.append(T("(inkl. RAM)"))
            snaps.append({"type": g["type"], "vmid": g["vmid"], "guest_name": g["name"], "snap": name, "info": " – ".join(info), "snaptime": snaptime})
        return sorted(snaps, key=lambda x: x["snaptime"])

    #
    cmd = ["pct", "listsnapshot", g["vmid"]] if g["type"] == "lxc" else ["qm", "listsnapshot", g["vmid"]]
    rc, out = run_cmd(cmd, timeout=8)
    if rc == 0:
        for line in out.splitlines():
            parts = line.strip().lstrip("`-> ").strip().split()
            if not parts or parts[0] == "current":
                continue
            snaps.append({"type": g["type"], "vmid": g["vmid"], "guest_name": g["name"], "snap": parts[0], "info": " ".join(parts[1:]), "snaptime": 0})
    return snaps

def refresh_snapshots_cache():
    guests = fetch_pve_guests_live()
    snaps = []
    for g in guests:
        snaps.extend(fetch_guest_snapshots(g))
    #
    return update_cache({
        "guests": guests,
        "snapshots": snaps,
        "snap_time": datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    })

#
def set_job(running, title="", progress="", output="", done=False):
    with JOB_LOCK:
        JOB_STATE["running"] = running
        JOB_STATE["title"] = title
        JOB_STATE["progress"] = progress
        JOB_STATE["output"] = output
        JOB_STATE["done"] = done

#
def try_start_job(jtype, title):
    with JOB_LOCK:
        if JOB_STATE["running"]:
            return None
        JOB_STATE["job_id"] += 1
        #
        JOB_STATE.update({"type": jtype, "running": True, "title": title, "progress": T("Starte..."), "output": "", "done": False})
        return JOB_STATE["job_id"]

#
def run_job(func, *args):
    try:
        func(*args)
    except Exception as e:
        LOG.exception("Hintergrund-Job fehlgeschlagen")
        with JOB_LOCK:
            out = JOB_STATE["output"]
        #
        set_job(False, T("Job abgebrochen"), T("Fehler: {0}", e), out, True)

#
def qm_guest_exec(vmid, args, timeout=60):
    rc, out = run_cmd(["qm", "guest", "exec", vmid, "--timeout", str(timeout), "--"] + args, timeout=timeout + 30)
    try:
        data = json.loads(out[out.index("{"):]) if "{" in out else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return (rc or 1), "", out
    if not data.get("exited"):
        #
        return 124, "", T("Zeitüberschreitung nach {0} s in der VM", timeout)
    return int(data.get("exitcode", 1)), data.get("out-data", ""), data.get("err-data", "")

# 
def qemu_ostype(vmid):
    rc, out = run_cmd(["qm", "config", vmid], timeout=15)
    if rc == 0:
        for line in out.splitlines():
            if line.startswith("ostype:"):
                return line.split(":", 1)[1].strip()
    return ""

# 
def check_vm_updates(g):
    head = f"\n=== VM {g['vmid']} ({g['name']}) ==="
    #
    if g["status"] != "running":
        return head + "\n" + T("Status: gestoppt (übersprungen)")
    ost = qemu_ostype(g["vmid"])
    if ost.startswith("win"):
        return head + "\n" + T("Windows-VM (übersprungen – Updates über Windows Update)")
    if ost != "l26":
        return head + "\n" + T("Betriebssystem '{0}' (übersprungen – nur Linux-VMs werden geprüft)", ost or T("unbekannt"))
    if not qemu_agent_enabled(g["vmid"]):
        return head + "\n" + T("QEMU Guest Agent in den VM-Optionen nicht aktiviert (übersprungen)")
    if not qemu_agent_alive(g["vmid"]):
        return head + "\n" + T("QEMU Guest Agent antwortet nicht – in der VM installieren/starten: apt install qemu-guest-agent (übersprungen)")
    rc_t, _, _ = qm_guest_exec(g["vmid"], ["test", "-x", "/usr/bin/apt-get"], timeout=20)
    if rc_t != 0:
        return head + "\n" + T("Kein apt gefunden (übersprungen – nur Debian/Ubuntu werden geprüft)")
    rc_u, _, err_u = qm_guest_exec(g["vmid"], ["apt-get", "update"], timeout=APT_UPDATE_TIMEOUT)
    _, upg, _ = qm_guest_exec(g["vmid"], ["apt", "list", "--upgradable"], timeout=60)
    pkgs = [l for l in upg.splitlines() if "/" in l]
    rc_rb, _, _ = qm_guest_exec(g["vmid"], ["test", "-f", "/var/run/reboot-required"], timeout=20)
    rb_txt = T("JA (Neustart nötig!)") if rc_rb == 0 else T("Nein")
    lines = [head + "\n" + T("Offene Pakete: {0} | Reboot nötig: {1} | nur Anzeige – Installation in der VM", len(pkgs), rb_txt)]
    if rc_u != 0:
        lines.append("  ! " + T("apt-get update fehlgeschlagen: {0}", (err_u or "")[-300:]))
    if pkgs:
        lines.append("\n".join("  - " + p.split("/")[0] for p in pkgs))
    return "\n".join(lines)

def worker_check_updates():
    #
    set_job(True, T("Suche nach Updates..."), T("Prüfe Proxmox Host (apt-get update)..."), "", False)
    report = []
    #
    rc_h, out_h = run_cmd(["apt-get", "update"], timeout=APT_UPDATE_TIMEOUT)
    _, host_upg = run_cmd(["apt", "list", "--upgradable"], timeout=60)
    host_pkgs = [l for l in host_upg.splitlines() if "/" in l]
    reboot_host = T("JA (Neustart erforderlich!)") if os.path.exists("/var/run/reboot-required") else T("Nein")
    report.append("=== PROXMOX HOST ===\n" + T("Offene Pakete: {0} | Reboot nötig: {1}", len(host_pkgs), reboot_host))
    if rc_h != 0:
        report.append("  ! " + T("apt-get update fehlgeschlagen: {0}", out_h[-300:]))
    if host_pkgs:
        report.append("\n".join("  - " + p.split("/")[0] for p in host_pkgs))

    guests = fetch_pve_guests_live()
    lxcs = [g for g in guests if g["type"] == "lxc"]
    for idx, g in enumerate(lxcs, 1):
        set_job(True, T("Suche nach Updates..."), T("Prüfe LXC {0} ({1}) [{2}/{3}]...", g['vmid'], g['name'], idx, len(lxcs)), "\n".join(report), False)
        if g["status"] != "running":
            report.append(f"\n=== LXC {g['vmid']} ({g['name']}) ===\n" + T("Status: gestoppt (übersprungen)"))
            continue
        rc_u, out_u = run_cmd(["pct", "exec", g["vmid"], "--", "apt-get", "update"], timeout=APT_UPDATE_TIMEOUT)
        _, upg = run_cmd(["pct", "exec", g["vmid"], "--", "apt", "list", "--upgradable"], timeout=60)
        pkgs = [l for l in upg.splitlines() if "/" in l]
        rc_rb, _ = run_cmd(["pct", "exec", g["vmid"], "--", "test", "-f", "/var/run/reboot-required"], timeout=10)
        rb_txt = T("JA (Neustart nötig!)") if rc_rb == 0 else T("Nein")
        report.append(f"\n=== LXC {g['vmid']} ({g['name']}) ===\n" + T("Offene Pakete: {0} | Reboot nötig: {1}", len(pkgs), rb_txt))
        if rc_u != 0:
            report.append("  ! " + T("apt-get update fehlgeschlagen: {0}", out_u[-300:]))
        if pkgs:
            report.append("\n".join("  - " + p.split("/")[0] for p in pkgs))

    #
    vms = [g for g in guests if g["type"] == "qemu"]
    for idx, g in enumerate(vms, 1):
        set_job(True, T("Suche nach Updates..."), T("Prüfe VM {0} ({1}) [{2}/{3}]...", g['vmid'], g['name'], idx, len(vms)), "\n".join(report), False)
        report.append(check_vm_updates(g))

    final_text = "\n".join(report)
    #
    update_cache({"patch_report": final_text, "patch_time": datetime.now().strftime("%d.%m.%Y %H:%M:%S")})
    set_job(False, T("Update-Prüfung abgeschlossen"), T("Fertig!"), final_text, True)

def worker_upgrade_lxcs(with_snap=False):
    #
    set_job(True, T("Aktualisiere LXC-Container..."), T("Initialisiere..."), "", False)
    logs = []
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    lxcs = [g for g in fetch_pve_guests_live() if g["type"] == "lxc"]
    #
    upgrade_cmd = ("export DEBIAN_FRONTEND=noninteractive && apt-get update && "
                   "apt-get -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold upgrade -y")
    for idx, g in enumerate(lxcs, 1):
        if g["status"] != "running":
            logs.append(T("LXC {0} ({1}): Gestoppt, übersprungen.", g['vmid'], g['name']))
            continue
        #
        set_job(True, T("Aktualisiere LXC-Container..."), T("Prüfe Updates in LXC {0} ({1}) [{2}/{3}]...", g['vmid'], g['name'], idx, len(lxcs)), "\n\n".join(logs), False)
        rc_c, out_c = run_cmd(["pct", "exec", g["vmid"], "--", "bash", "-c",
                               "export DEBIAN_FRONTEND=noninteractive && apt-get update -qq && apt-get -s upgrade"], timeout=APT_UPDATE_TIMEOUT)
        if rc_c != 0:
            logs.append(T("LXC {0} ({1}): Update-Prüfung fehlgeschlagen, übersprungen.", g['vmid'], g['name']) + "\n" + out_c[-300:])
            continue
        pending = sum(1 for l in out_c.splitlines() if l.startswith("Inst "))
        if pending == 0:
            logs.append(T("LXC {0} ({1}): Keine Updates – übersprungen (kein Snapshot).", g['vmid'], g['name']))
            continue
        logs.append(T("LXC {0} ({1}): {2} Paket(e) werden aktualisiert.", g['vmid'], g['name'], pending))
        if with_snap:
            set_job(True, T("Aktualisiere LXC-Container..."), T("Erstelle Snapshot für LXC {0} ({1}) [{2}/{3}]...", g['vmid'], g['name'], idx, len(lxcs)), "\n\n".join(logs), False)
            snap_name = f"pre_patch_{ts}"
            rc_s, out_s = run_cmd(["pct", "snapshot", g["vmid"], snap_name, "--description", "Auto-Snapshot vor Patch"], timeout=120)
            logs.append(f"LXC {g['vmid']}: Snapshot '{snap_name}' -> {'OK' if rc_s == 0 else out_s}")
            #
            if rc_s != 0:
                logs.append(T("LXC {0} ({1}): Update übersprungen, da kein Snapshot erstellt werden konnte.", g['vmid'], g['name']))
                continue
        set_job(True, T("Aktualisiere LXC-Container..."), T("Installiere Updates in LXC {0} ({1}) [{2}/{3}]...", g['vmid'], g['name'], idx, len(lxcs)), "\n\n".join(logs), False)
        #
        rc_u, out_u = run_cmd(["pct", "exec", g["vmid"], "--", "bash", "-c", upgrade_cmd], timeout=UPGRADE_TIMEOUT)
        logs.append("=== " + (T("LXC {0} ({1}) Update erfolgreich", g['vmid'], g['name']) if rc_u == 0
                              else T("LXC {0} ({1}) Update mit Fehlern", g['vmid'], g['name'])) + " ===\n" + out_u[-800:])
        LOG.info("LXC %s Update rc=%s", g["vmid"], rc_u)

    final_text = "\n\n".join(logs) if logs else T("Keine laufenden LXC-Container gefunden.")
    if with_snap:
        refresh_snapshots_cache()
    set_job(False, T("LXC-Updates abgeschlossen"), T("Fertig!"), final_text, True)

def worker_snap_all(tag):
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    snap_name = f"Wartung_{ts}" + (f"_{tag}" if tag else "")
    guests = fetch_pve_guests_live()
    logs = []
    for idx, g in enumerate(guests, 1):
        #
        set_job(True, T("Massen-Snapshot '{0}'...", snap_name), T("Sichere {0} {1} ({2}) [{3}/{4}]...", g['type'].upper(), g['vmid'], g['name'], idx, len(guests)), "\n".join(logs), False)
        cmd = ["pct", "snapshot", g["vmid"], snap_name] if g["type"] == "lxc" else ["qm", "snapshot", g["vmid"], snap_name]
        rc, out = run_cmd(cmd, timeout=300)
        logs.append(f"{g['type'].upper()} {g['vmid']} ({g['name']}): {'OK' if rc == 0 else out}")
    set_job(True, T("Massen-Snapshot '{0}'...", snap_name), T("Aktualisiere JSON-Cache..."), "\n".join(logs), False)
    refresh_snapshots_cache()
    set_job(False, T("Massen-Snapshot '{0}' abgeschlossen", snap_name), T("Fertig!"), "\n".join(logs), True)

#
def newest_snapshot_name(snaps):
    if not snaps:
        return None
    #
    if not any(x.get("snaptime") for x in snaps):
        return snaps[-1]["snap"]
    return max(snaps, key=lambda x: x.get("snaptime") or 0)["snap"]

#
def worker_guest_rollback(g, sname, start_after):
    #
    title = T("Rollback: {0} {1} ({2}) auf '{3}'", g['type'].upper(), g['vmid'], g['name'], sname)
    tool = "pct" if g["type"] == "lxc" else "qm"
    logs = []
    set_job(True, title, T("Prüfe Status..."), "", False)
    before = guest_status(g)
    logs.append(T("Status vorher: {0}", before))

    set_job(True, title, T("Spiele Snapshot zurück (laufender Gast wird dafür gestoppt)..."), "\n".join(logs), False)
    rc, out = run_cmd([tool, "rollback", g["vmid"], sname], timeout=ROLLBACK_TIMEOUT)
    if rc != 0:
        logs.append(T("Rollback fehlgeschlagen: {0}", out))
        refresh_snapshots_cache()
        set_job(False, title + " – " + T("fehlgeschlagen"), T("Abgebrochen."), "\n".join(logs), True)
        return
    logs.append(T("Rollback erfolgreich."))

    #
    if start_after:
        if guest_status(g) == "running":
            logs.append(T("Gast läuft bereits (Snapshot enthielt den RAM-Zustand)."))
        else:
            set_job(True, title, T("Starte Gast..."), "\n".join(logs), False)
            rc, out = run_cmd([tool, "start", g["vmid"]], timeout=120)
            logs.append(T("Gast gestartet.") if rc == 0 else T("Start fehlgeschlagen: {0}", out))
    else:
        logs.append(T("Status jetzt: {0} (Start nicht gewünscht).", guest_status(g)))

    set_job(True, title, T("Aktualisiere JSON-Cache..."), "\n".join(logs), False)
    refresh_snapshots_cache()
    set_job(False, title + " – " + T("abgeschlossen"), T("Fertig!"), "\n".join(logs), True)

#
def guest_status(g):
    tool = "pct" if g["type"] == "lxc" else "qm"
    rc, out = run_cmd([tool, "status", g["vmid"]], timeout=15)
    if rc == 0 and ":" in out:
        return out.split(":", 1)[1].strip().split()[0]
    return "unknown"

#
def qemu_agent_enabled(vmid):
    rc, out = run_cmd(["qm", "config", vmid], timeout=15)
    if rc != 0:
        return False
    for line in out.splitlines():
        if line.startswith("agent:"):
            val = line.split(":", 1)[1].strip()
            return val.startswith("1") or "enabled=1" in val
    return False

#
def qemu_agent_alive(vmid):
    rc, _ = run_cmd(["qm", "guest", "cmd", vmid, "ping"], timeout=15)
    return rc == 0

#
def wait_for_status(g, wanted, timeout, title, logs):
    end = time.time() + timeout
    while time.time() < end:
        if guest_status(g) == wanted:
            return True
        remaining = int(end - time.time())
        #
        set_job(True, title, T("Warte auf {0} {1} ({2}) – noch max. {3} s...", g['type'].upper(), g['vmid'], g['name'], remaining), "\n".join(logs), False)
        time.sleep(3)
    return guest_status(g) == wanted

#
def qemu_acpi_powerdown(vmid):
    return run_cmd(["qm", "monitor", vmid], timeout=20, input="system_powerdown\n")

#
def worker_guest_power(g, op):
    #
    label = {"shutdown": T("Herunterfahren"), "reboot": T("Neustart"), "stop": T("Hart stoppen")}[op]
    title = f"{label}: {g['type'].upper()} {g['vmid']} ({g['name']})"
    tool = "pct" if g["type"] == "lxc" else "qm"
    logs = []
    set_job(True, title, T("Prüfe Status..."), "", False)

    if op == "stop":
        rc, out = run_cmd([tool, "stop", g["vmid"]], timeout=120)
        logs.append(T("Hart gestoppt.") if rc == 0 else T("Fehler: {0}", out))
        set_job(False, title + " – " + T("abgeschlossen"), T("Fertig!"), "\n".join(logs), True)
        return

    use_acpi = False
    if g["type"] == "qemu" and qemu_agent_enabled(g["vmid"]):
        set_job(True, title, T("Prüfe QEMU Guest Agent..."), "", False)
        if qemu_agent_alive(g["vmid"]):
            logs.append(T("Guest Agent antwortet – Befehl wird über den Agent gesendet."))
        else:
            use_acpi = True
            logs.append(T("Guest Agent ist aktiviert, antwortet aber nicht – sende stattdessen ACPI-Signal."))

    #
    if use_acpi:
        rc, out = qemu_acpi_powerdown(g["vmid"])
        if rc != 0:
            logs.append(T("ACPI-Signal fehlgeschlagen: {0}", out))
    elif op == "reboot":
        set_job(True, title, T("Neustart läuft..."), "\n".join(logs), False)
        rc, out = run_cmd([tool, "reboot", g["vmid"], "--timeout", str(SHUTDOWN_TIMEOUT)], timeout=SHUTDOWN_TIMEOUT + 60)
        logs.append(T("Neustart erfolgreich.") if rc == 0 else T("Neustart fehlgeschlagen: {0}", out))
        set_job(False, title + " – " + T("abgeschlossen"), T("Fertig!"), "\n".join(logs), True)
        return
    else:
        set_job(True, title, T("Fahre herunter..."), "\n".join(logs), False)
        rc, out = run_cmd([tool, "shutdown", g["vmid"], "--timeout", str(SHUTDOWN_TIMEOUT)], timeout=SHUTDOWN_TIMEOUT + 60)
        if rc != 0:
            logs.append(T("Herunterfahren meldet: {0}", out))

    #
    stopped = wait_for_status(g, "stopped", SHUTDOWN_TIMEOUT if use_acpi else 10, title, logs)
    if not stopped:
        if FORCE_STOP_AFTER_TIMEOUT:
            logs.append(T("Nach {0} s noch nicht aus – stoppe hart.", SHUTDOWN_TIMEOUT))
            rc, out = run_cmd([tool, "stop", g["vmid"]], timeout=120)
            stopped = rc == 0
            if not stopped:
                logs.append(T("Hartes Stoppen fehlgeschlagen: {0}", out))
        else:
            logs.append(T("Gast reagiert nicht und läuft noch (keine Reaktion auf das Signal innerhalb von {0} s).\n"
                          "Mögliche Ursachen: Betriebssystem hängt, ACPI-Abschaltung im Gast deaktiviert oder Windows-Dialog offen.\n"
                          "Lösung: im Reiter 'Hardware & Steuerung' auf 'Stopp erzwingen' klicken.", SHUTDOWN_TIMEOUT))
    if stopped:
        logs.append(T("Gast ist ausgeschaltet."))

    #
    if op == "reboot" and stopped:
        set_job(True, title, T("Starte wieder..."), "\n".join(logs), False)
        rc, out = run_cmd([tool, "start", g["vmid"]], timeout=120)
        logs.append(T("Wieder gestartet.") if rc == 0 else T("Start fehlgeschlagen: {0}", out))

    #
    LOG.info("%s %s: %s", op, g["vmid"], tr_de(logs[-1]) if logs else "")
    set_job(False, title + " – " + T("abgeschlossen"), T("Fertig!"), "\n".join(logs), True)

#
def fmt_duration(seconds):
    s = int(seconds)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    parts = []
    #
    if d:
        parts.append(T("{0} Tag", d) if d == 1 else T("{0} Tage", d))
    if d or h:
        parts.append(T("{0} Std.", h))
    parts.append(T("{0} Min.", m))
    return " ".join(parts)

#
def fmt_num(value, digits=1):
    #
    return dec(f"{value:.{digits}f}")

#
def read_meminfo():
    info = {}
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                key, val = line.split(":", 1)
                info[key] = int(val.split()[0]) * 1024
    except Exception:
        pass
    return info

#
def read_zfs_arc():
    arc = {}
    try:
        with open("/proc/spl/kstat/zfs/arcstats") as f:
            for line in f:
                parts = line.split()
                if len(parts) == 3 and parts[0] in ("size", "c_max"):
                    arc[parts[0]] = int(parts[2])
    except Exception:
        pass
    return arc

#
def proc_guest_label(pid, names):
    try:
        with open(f"/proc/{pid}/cgroup") as f:
            cg = f.read()
        m = re.search(r"qemu\.slice/(\d+)\.scope", cg)
        if m:
            vmid = m.group(1)
            return f"VM {vmid}" + (f" – {names[vmid]}" if vmid in names else "")
        m = re.search(r"lxc(?:\.payload)?[/.](\d+)", cg)
        if m:
            vmid = m.group(1)
            return f"LXC {vmid}" + (f" – {names[vmid]}" if vmid in names else "")
    except Exception:
        pass
    return ""

#
def top_snapshot(limit=12):
    rc, out = run_cmd(["env", "LC_ALL=C", "top", "-b", "-n", "2", "-d", "0.7", "-w", "512", "-o", "%CPU"], timeout=15)
    if rc != 0:
        return None, []
    blocks = out.split("\ntop - ")
    last = blocks[-1]
    cpu_usage = None
    m = re.search(r"%Cpu\(s\):.*?([\d.]+)\s*id", last)
    if m:
        cpu_usage = max(0.0, 100.0 - float(m.group(1)))
    procs = []
    in_table = False
    for line in last.splitlines():
        if line.strip().startswith("PID"):
            in_table = True
            continue
        if not in_table or not line.strip():
            continue
        f = line.split(None, 11)
        if len(f) < 12:
            continue
        res = f[5].lower()
        mult = {"m": 1024 ** 2, "g": 1024 ** 3, "t": 1024 ** 4}.get(res[-1:], None)
        try:
            res_bytes = float(res[:-1]) * mult if mult else float(res) * 1024
            procs.append({"pid": f[0], "user": f[1], "cpu": float(f[8]), "mem": float(f[9]), "res": res_bytes, "cmd": f[11]})
        except ValueError:
            continue
        if len(procs) >= limit:
            break
    return cpu_usage, procs

#
def read_sensors():
    temps, fans = [], []
    rc, out = run_cmd(["sensors", "-j"], timeout=10)
    data = None
    if rc == 0:
        try:
            data = json.loads(out[out.find("{"):])
        except Exception:
            data = None
    if isinstance(data, dict):
        for chip, feats in data.items():
            if not isinstance(feats, dict):
                continue
            adapter = feats.get("Adapter", "")
            for label, vals in feats.items():
                if not isinstance(vals, dict):
                    continue
                for key, val in vals.items():
                    if key.startswith("temp") and key.endswith("_input"):
                        base = key[:-6]
                        temps.append({"chip": chip, "adapter": adapter, "label": label, "value": float(val),
                                      "max": vals.get(base + "_max"), "crit": vals.get(base + "_crit")})
                    elif key.startswith("fan") and key.endswith("_input"):
                        fans.append({"chip": chip, "label": label, "value": float(val), "min": vals.get(key[:-6] + "_min")})
        return temps, fans, True
    for tz in sorted(glob.glob("/sys/class/thermal/thermal_zone*")):
        try:
            with open(os.path.join(tz, "type")) as f: t_name = f.read().strip()
            with open(os.path.join(tz, "temp")) as f: t_val = int(f.read().strip()) / 1000.0
            temps.append({"chip": os.path.basename(tz), "adapter": "Thermal Zone", "label": t_name, "value": t_val, "max": None, "crit": None})
        except Exception:
            pass
    return temps, fans, False

#
def sensor_part(chip, adapter):
    c = chip.lower()
    #
    for prefix, name in (("coretemp", "CPU (Intel)"), ("k10temp", "CPU (AMD)"), ("zenpower", "CPU (AMD)"),
                         ("nvme", "NVMe-SSD"), ("drivetemp", T("Festplatte")), ("pch_", T("Chipsatz")),
                         ("acpitz", "Mainboard (ACPI)"), ("nct", "Mainboard"), ("it87", "Mainboard"),
                         ("asus", "Mainboard"), ("amdgpu", T("Grafikkarte")), ("nouveau", T("Grafikkarte")),
                         ("iwlwifi", T("WLAN")), ("x86_pkg_temp", T("CPU-Paket")), ("thermal_zone", "Thermal Zone")):
        if c.startswith(prefix):
            return name
    return adapter or "–"

#
def temp_class(t):
    warn = t["max"] if isinstance(t.get("max"), (int, float)) and 0 < t["max"] < 150 else 70
    crit = t["crit"] if isinstance(t.get("crit"), (int, float)) and 0 < t["crit"] < 150 else 85
    if t["value"] >= crit:
        return "crit"
    if t["value"] >= warn:
        return "warn"
    return ""

#
def kpi(label, value, sub="", bar=None):
    bar_html = usage_bar(bar) if bar is not None else ""
    #
    sub_html = f'<div class="kpi-sub" title="{html.escape(re.sub("<[^>]+>", "", sub))}">{sub}</div>' if sub else ""
    return f'<div class="kpi"><div class="kpi-label">{html.escape(label)}</div><div class="kpi-value">{value}</div>{bar_html}{sub_html}</div>'

def get_hardware_html(guests=None):
    names = {g["vmid"]: g["name"] for g in (guests or [])}
    cores = os.cpu_count() or 1

    #
    try:
        with open("/proc/uptime") as f:
            uptime_s = float(f.read().split()[0])
    except Exception:
        uptime_s = 0
    try:
        load1, load5, load15 = os.getloadavg()
    except OSError:
        load1 = load5 = load15 = 0.0
    cpu_model = "–"
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    cpu_model = line.split(":", 1)[1].strip()
                    break
    except Exception:
        pass
    rc_v, pvever = run_cmd(["pveversion"], timeout=10)
    cpu_usage, procs = top_snapshot()

    mem = read_meminfo()
    arc = read_zfs_arc()
    total = mem.get("MemTotal", 0)
    avail = mem.get("MemAvailable", 0)
    cache = mem.get("Buffers", 0) + mem.get("Cached", 0) + mem.get("SReclaimable", 0)
    used = max(0, total - avail)
    arc_size = arc.get("size", 0)
    swap_total = mem.get("SwapTotal", 0)
    swap_used = max(0, swap_total - mem.get("SwapFree", 0))
    mem_pct = used / total * 100 if total else 0
    swap_pct = swap_used / swap_total * 100 if swap_total else 0

    temps, fans, have_sensors = read_sensors()
    hottest = max(temps, key=lambda t: t["value"]) if temps else None

    load_cls = "crit" if load1 / cores >= 1.5 else ("warn" if load1 / cores >= 1.0 else "")
    #
    of_txt = T("von")
    cards = [
        kpi(T("CPU-Auslastung"), f"{fmt_num(cpu_usage)} %" if cpu_usage is not None else "–",
            f"{cores} Threads", cpu_usage if cpu_usage is not None else None),
        #
        kpi(T("Arbeitsspeicher"), f'{fmt_bytes(used, 1)} <span class="kpi-of">{of_txt} {fmt_bytes(total, 1)}</span>',
            T("davon ZFS-Cache: {0}", fmt_bytes(arc_size, 1)) if arc_size else T("verfügbar: {0}", fmt_bytes(avail, 1)), mem_pct),
        kpi("Swap", f'{fmt_bytes(swap_used, 1)} <span class="kpi-of">{of_txt} {fmt_bytes(swap_total, 1)}</span>' if swap_total else T("nicht eingerichtet"),
            "", swap_pct if swap_total else None),
        kpi(T("Last (1 / 5 / 15 Min.)"), f'<span class="{load_cls}">{fmt_num(load1, 2)}</span> / {fmt_num(load5, 2)} / {fmt_num(load15, 2)}',
            T("gut: unter {0} ({0} Threads)", cores)),
        kpi(T("Laufzeit"), html.escape(fmt_duration(uptime_s)),
            T("seit {0}", datetime.fromtimestamp(time.time() - uptime_s).strftime("%d.%m.%Y %H:%M"))),
        kpi(T("Höchste Temperatur"),
            f'<span class="{temp_class(hottest)}">{fmt_num(hottest["value"])} °C</span>' if hottest else "–",
            html.escape(f'{hottest["chip"]} · {hottest["label"]}') if hottest else ""),
    ]

    #
    mem_rows = f"""
        <tr><td><strong>RAM</strong></td><td class="num">{fmt_bytes(total)}</td><td class="num">{fmt_bytes(used)}</td>
            <td class="num">{fmt_bytes(mem.get("MemFree", 0))}</td><td class="num">{fmt_bytes(cache)}</td>
            <td class="num">{fmt_bytes(avail)}</td><td>{usage_bar(mem_pct)}</td></tr>"""
    if arc_size:
        mem_rows += f"""
        <tr class="snaprow"><td style="padding-left:34px">⟦davon ZFS-ARC-Cache⟧</td><td class="num">max. {fmt_bytes(arc.get("c_max", 0))}</td>
            <td class="num">{fmt_bytes(arc_size)}</td><td class="num">–</td><td class="num">–</td><td class="num">–</td>
            <td>{usage_bar(arc_size / arc["c_max"] * 100) if arc.get("c_max") else "–"}</td></tr>"""
    if swap_total:
        mem_rows += f"""
        <tr><td><strong>Swap</strong></td><td class="num">{fmt_bytes(swap_total)}</td><td class="num">{fmt_bytes(swap_used)}</td>
            <td class="num">{fmt_bytes(mem.get("SwapFree", 0))}</td><td class="num">–</td><td class="num">–</td><td>{usage_bar(swap_pct)}</td></tr>"""

    #
    temp_rows = ""
    for t in temps:
        limit = []
        if isinstance(t.get("max"), (int, float)) and 0 < t["max"] < 150:
            #
            limit.append(T("Warnung {0} °C", fmt_num(t["max"], 0)))
        if isinstance(t.get("crit"), (int, float)) and 0 < t["crit"] < 150:
            limit.append(T("kritisch {0} °C", fmt_num(t["crit"], 0)))
        temp_rows += f"""
            <tr><td class="mono">{html.escape(t["chip"])}</td><td>{html.escape(sensor_part(t["chip"], t["adapter"]))}</td><td>{html.escape(t["label"])}</td>
                <td class="num"><span class="{temp_class(t)}">{fmt_num(t["value"])} °C</span></td>
                <td class="num">{html.escape(" · ".join(limit)) or "–"}</td></tr>"""
    for fan in fans:
        stopped = fan["value"] <= 0
        temp_rows += f"""
            <tr><td class="mono">{html.escape(fan["chip"])}</td><td>⟦Lüfter⟧</td><td>{html.escape(fan["label"])}</td>
                <td class="num"><span class="{"warn" if stopped else ""}">{fmt_num(fan["value"], 0)} ⟦U/min⟧</span></td>
                <td class="num">{f'min. {fmt_num(fan["min"], 0)} ⟦U/min⟧' if isinstance(fan.get("min"), (int, float)) and fan["min"] > 0 else "–"}</td></tr>"""
    #
    if not temp_rows:
        temp_rows = '<tr><td colspan="5">⟦Keine Sensordaten verfügbar.⟧</td></tr>'
    sensors_hint = "" if have_sensors else ('<div class="meta-bar"><span>⟦Für mehr Sensoren (CPU-Kerne, Mainboard, Lüfter): '
                                            '<code>apt install lm-sensors</code> und danach <code>sensors-detect</code> ausführen.⟧</span></div>')

    #
    proc_rows = ""
    for pr in procs:
        guest = proc_guest_label(pr["pid"], names)
        guest_html = f' <span class="badge type">{html.escape(guest)}</span>' if guest else ""
        cpu_cls = "crit" if pr["cpu"] >= 90 * cores else ("warn" if pr["cpu"] >= 100 else "")
        proc_rows += f"""
            <tr><td class="num mono">{html.escape(pr["pid"])}</td><td><strong>{html.escape(pr["cmd"])}</strong>{guest_html}</td>
                <td>{html.escape(pr["user"])}</td><td class="num"><span class="{cpu_cls}">{fmt_num(pr["cpu"])} %</span></td>
                <td class="num">{fmt_num(pr["mem"])} %</td><td class="num">{fmt_bytes(pr["res"])}</td></tr>"""
    if not proc_rows:
        proc_rows = '<tr><td colspan="6">⟦Keine Prozessdaten verfügbar.⟧</td></tr>'

    return f"""
        <div class="kpis">{"".join(cards)}</div>
        <div class="meta-bar"><span><strong>CPU:</strong> {html.escape(cpu_model)} · <strong>Proxmox:</strong> {html.escape(pvever if rc_v == 0 else "–")}</span>
          <span>⟦Stand:⟧ {datetime.now().strftime("%d.%m.%Y %H:%M:%S")}</span></div>

        <h3>⟦Arbeitsspeicher⟧</h3>
        <table>
          <thead><tr><th>⟦Art⟧</th><th class="num">⟦Gesamt⟧</th><th class="num">⟦Belegt⟧</th><th class="num">⟦Frei⟧</th>
          <th class="num">⟦Puffer/Cache⟧</th><th class="num">⟦Verfügbar⟧</th><th>⟦Auslastung⟧</th></tr></thead>
          <tbody>{mem_rows}</tbody>
        </table>
        <div class="meta-bar"><span>⟦Verfügbar = was Programme sofort nutzen können. Der ZFS-ARC-Cache gibt Speicher bei Bedarf frei, zählt aber als belegt.⟧</span></div>

        <h3>⟦Temperaturen &amp; Lüfter⟧</h3>
        <table>
          <thead><tr><th>Sensor</th><th>⟦Bauteil⟧</th><th>⟦Messpunkt⟧</th><th class="num">⟦Wert⟧</th><th class="num">⟦Grenzwerte⟧</th></tr></thead>
          <tbody>{temp_rows}</tbody>
        </table>
        {sensors_hint}

        <h3>⟦Top CPU-Verbraucher (aktuell)⟧</h3>
        <table>
          <thead><tr><th class="num">PID</th><th>⟦Prozess⟧</th><th>⟦Benutzer⟧</th><th class="num">CPU</th>
          <th class="num">RAM %</th><th class="num">RAM</th></tr></thead>
          <tbody>{proc_rows}</tbody>
        </table>
        <div class="meta-bar"><span>⟦CPU: 100 % = ein voll ausgelasteter Thread; VMs mit mehreren Kernen können deshalb über 100 % liegen.⟧</span></div>
        {raw_details(get_hardware_stats_raw())}"""

def get_hardware_stats_raw():

    out = []
    _, uptime = run_cmd(["uptime"], timeout=5)
    _, mem = run_cmd(["free", "-h"], timeout=5)
    #
    out.append("=== " + T("SYSTEM & AUSLASTUNG") + f" ===\n{uptime}\n\n{mem}")

    rc_s, sensors = run_cmd(["sensors"], timeout=10)
    if rc_s == 0 and sensors:
        out.append("=== " + T("TEMPERATUREN & LÜFTER (sensors)") + f" ===\n{sensors}")
    else:
        tz_lines = []
        for tz in sorted(glob.glob("/sys/class/thermal/thermal_zone*")):
            try:
                with open(os.path.join(tz, "type")) as f: t_name = f.read().strip()
                with open(os.path.join(tz, "temp")) as f: t_val = int(f.read().strip()) / 1000.0
                tz_lines.append(f"{os.path.basename(tz)} ({t_name}): {t_val:.1f} °C")
            except Exception:
                pass
        out.append("=== " + T("TEMPERATUREN (Thermal Zones)") + " ===\n" + ("\n".join(tz_lines) if tz_lines else T("Keine Sensordaten verfügbar (Tipp: 'apt install lm-sensors').")))

    _, ps_out = run_cmd(["ps", "-eo", "pid,pcpu,pmem,comm", "--sort=-pcpu"], timeout=5)
    out.append("=== " + T("TOP CPU-VERBRAUCHER") + " ===\n" + "\n".join(ps_out.splitlines()[:12]))
    return "\n\n".join(out)

#
def csrf_field(csrf):
    return f'<input type="hidden" name="csrf" value="{html.escape(csrf)}">'

#
def action_button(csrf, tab, op, label, fields=None, css="", confirm_msg=""):
    hidden = "".join(f'<input type="hidden" name="{html.escape(k)}" value="{html.escape(str(v))}">' for k, v in (fields or {}).items())
    confirm_attr = f' data-confirm="{html.escape(confirm_msg)}" onsubmit="return confirmAction(this.dataset.confirm)"' if confirm_msg else ""
    css_attr = f' class="{css}"' if css else ""
    return (f'<form class="inline" method="POST" action="/action"{confirm_attr}>'
            f'{csrf_field(csrf)}<input type="hidden" name="tab" value="{tab}"><input type="hidden" name="op" value="{op}">{hidden}'
            f'<button type="submit"{css_attr}>{label}</button></form>')

#
FLAG_SVGS = {
    "de": ('<svg viewBox="0 0 5 3" preserveAspectRatio="none" aria-hidden="true">'
           '<rect width="5" height="1" fill="#000"/><rect y="1" width="5" height="1" fill="#DD0000"/>'
           '<rect y="2" width="5" height="1" fill="#FFCE00"/></svg>'),
    "en": ('<svg viewBox="0 0 60 30" preserveAspectRatio="xMidYMid slice" aria-hidden="true">'
           '<clipPath id="ukS"><path d="M0,0 v30 h60 v-30 z"/></clipPath>'
           '<clipPath id="ukT"><path d="M30,15 h30 v15 z v15 h-30 z h-30 v-15 z v-15 h30 z"/></clipPath>'
           '<g clip-path="url(#ukS)"><path d="M0,0 v30 h60 v-30 z" fill="#012169"/>'
           '<path d="M0,0 L60,30 M60,0 L0,30" stroke="#fff" stroke-width="6"/>'
           '<path d="M0,0 L60,30 M60,0 L0,30" clip-path="url(#ukT)" stroke="#C8102E" stroke-width="4"/>'
           '<path d="M30,0 v30 M0,15 h60" stroke="#fff" stroke-width="10"/>'
           '<path d="M30,0 v30 M0,15 h60" stroke="#C8102E" stroke-width="6"/></g></svg>'),
    "es": ('<svg viewBox="0 0 750 500" preserveAspectRatio="none" aria-hidden="true">'
           '<rect width="750" height="500" fill="#AA151B"/><rect y="125" width="750" height="250" fill="#F1BF00"/></svg>'),
}

#
def lang_switch_html(back):
    q = urllib.parse.quote(back, safe="")
    links = []
    for code in LANGS:
        active = " active" if code == cur_lang() else ""
        links.append(f'<a class="flag{active}" href="/lang?l={code}&amp;back={q}" hreflang="{code}" '
                     f'title="{LANG_NAMES[code]}" aria-label="{LANG_NAMES[code]}">{FLAG_SVGS[code]}</a>')
    return '<span class="lang-switch">' + "".join(links) + "</span>"

LOGIN_HTML = """<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">

<title>Anmeldung - Light Suite 4 Proxmox VE</title>
<style>
  @font-face { font-family: 'CarlitoLocal'; src: url('/fonts/regular.ttf') format('truetype'); font-weight: 400; }
  @font-face { font-family: 'CarlitoLocal'; src: url('/fonts/bold.ttf') format('truetype'); font-weight: 700; }
  :root {
    --bg: #1e1e1e; --text: #eee; --card: #262626; --border: #444;
    --input-bg: #111; --accent: #e57000;
  }
  body.light {
    --bg: #f4f5f7; --text: #1c1e21; --card: #ffffff; --border: #ccc;
    --input-bg: #f9fafb; --accent: #d96500;
  }
  * { font-family: 'CarlitoLocal', 'Carlito', Calibri, system-ui, sans-serif; box-sizing: border-box; }
  body { background: var(--bg); color: var(--text); display: flex; flex-direction: column; min-height: 100vh; margin: 0; padding: 20px; transition: background 0.2s, color 0.2s; }
  .center-wrap { flex: 1; display: flex; align-items: center; justify-content: center; }
  .box { background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 32px; max-width: 400px; width: 100%; box-shadow: 0 8px 24px rgba(0,0,0,0.35); }
  h2 { color: var(--accent); margin: 0 0 22px 0; text-align: center; font-size: 24px; }
  
  .brand-sub { font-size: 15px; font-weight: 400; color: #999; margin-left: 4px; }
  .msg { padding: 10px 12px; border-radius: 6px; margin-bottom: 16px; font-size: 14px; text-align: center; font-weight: bold; }
  .msg.error { background: rgba(181, 38, 38, 0.2); border: 1px solid #b52626; color: #ff6b6b; }
  .msg.info { background: rgba(229, 112, 0, 0.15); border: 1px solid var(--accent); color: var(--accent); }
  label { display: block; font-size: 13px; font-weight: bold; margin-bottom: 6px; }
  input[type=text], input[type=password] { width: 100%; padding: 10px 12px; margin-bottom: 16px; background: var(--input-bg); color: var(--text); border: 1px solid var(--border); border-radius: 6px; font-size: 15px; }
  input:focus { outline: none; border-color: var(--accent); }
  button { width: 100%; background: var(--accent); color: #fff; padding: 11px; border: none; border-radius: 6px; font-size: 15px; font-weight: bold; cursor: pointer; }
  button:hover { background: #ff7e05; }
  footer { padding: 12px; background: #181818; text-align: center; font-size: 14px; color: #ffffff; border-radius: 6px; border-top: 1px solid var(--border); max-width: 1220px; width: 100%; margin: 0 auto; }
  
  footer a.mail { color: inherit; text-decoration: none; border-bottom: 1px dotted #ffffff; }
  footer a.mail:hover { color: #e57000; border-bottom-color: #e57000; }
  
  .lang-switch { display: inline-flex; gap: 6px; align-items: center; }
  .lang-switch a.flag { display: inline-flex; width: 34px; height: 24px; padding: 2px; border: 2px solid transparent; border-radius: 5px; background: transparent; line-height: 0; opacity: 0.6; transition: opacity 0.15s, border-color 0.15s; }
  .lang-switch a.flag:hover { opacity: 1; }
  .lang-switch a.flag.active { border-color: var(--accent); opacity: 1; }
  .lang-switch a.flag svg { width: 100%; height: 100%; border-radius: 2px; box-shadow: 0 0 0 1px rgba(0,0,0,0.35); }
  .lang-bar { display: flex; justify-content: flex-end; max-width: 1220px; width: 100%; margin: 0 auto; }
</style>
</head>
<body>
  
  <div class="lang-bar">{lang_switch}</div>
  <div class="center-wrap">
    <div class="box">
      
      <h2>Light Suite <span class="brand-sub">4 Proxmox VE</span></h2>
      {message_box}
      <form method="POST" action="/login">
        
        <label for="user">⟦Benutzername⟧</label>
        <input type="text" id="user" name="username" value="root" autocomplete="username" required autofocus>
        <label for="pw">⟦Passwort⟧</label>
        <input type="password" id="pw" name="password" placeholder="⟦Passwort eingeben⟧" autocomplete="current-password" required>
        <button type="submit">⟦Anmelden⟧</button>
      </form>
    </div>
  </div>
  <footer>
    
    &copy; 2026 by <a href="#" class="mail" data-u="ofni" data-d="hs.onerom" title="⟦E-Mail schreiben⟧" onclick="this.href='mailto:'+this.dataset.u.split('').reverse().join('')+'@'+this.dataset.d.split('').reverse().join('')">AMN</a> - Moreno IT-SUPPORT
  </footer>
  <script>
    if (localStorage.getItem('zfs_theme') === 'light') {
      document.body.classList.add('light');
    }
  </script>
</body>
</html>"""

MAIN_HTML = """<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">

<title>Light Suite 4 Proxmox VE</title>
<style>
  @font-face { font-family: 'CarlitoLocal'; src: url('/fonts/regular.ttf') format('truetype'); font-weight: 400; font-style: normal; }
  @font-face { font-family: 'CarlitoLocal'; src: url('/fonts/bold.ttf') format('truetype'); font-weight: 700; font-style: normal; }
  @font-face { font-family: 'CarlitoLocal'; src: url('/fonts/italic.ttf') format('truetype'); font-weight: 400; font-style: italic; }
  @font-face { font-family: 'CarlitoLocal'; src: url('/fonts/bolditalic.ttf') format('truetype'); font-weight: 700; font-style: italic; }
  :root {
    --bg: #1e1e1e; --text: #eee; --card: #262626; --border: #444;
    --btn: #333; --btn-text: #fff; --pre-bg: #111; --accent: #e57000; --tab-bg: #2a2a2a; --muted: #aaa;
  }
  body.light {
    --bg: #f4f5f7; --text: #1c1e21; --card: #ffffff; --border: #ccc;
    --btn: #e4e6eb; --btn-text: #1c1e21; --pre-bg: #ffffff; --accent: #d96500; --tab-bg: #e9ecef; --muted: #555;
  }
  * { font-family: 'CarlitoLocal', 'Carlito', Calibri, system-ui, sans-serif; box-sizing: border-box; }
  body { background: var(--bg); color: var(--text); max-width: 1220px; margin: 20px auto; padding: 0 20px; transition: background 0.2s, color 0.2s; display: flex; flex-direction: column; min-height: calc(100vh - 40px); }
  .main-content { flex: 1; }
  .topbar { display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; gap: 15px; border-bottom: 1px solid var(--border); padding-bottom: 15px; margin-bottom: 18px; }
  .top-left { justify-self: start; }
  h1 { color: var(--accent); margin: 0; font-size: 24px; text-align: center; white-space: nowrap; }
  
  .brand-sub { font-size: 15px; font-weight: 400; color: var(--muted); margin-left: 4px; }
  .top-right { display: flex; align-items: center; gap: 8px; justify-self: end; flex-wrap: nowrap; }
  @media (max-width: 940px) {
    .topbar { grid-template-columns: 1fr; text-align: center; }
    .top-left, .top-right { justify-self: center; }
  }
  .clock { font-size: 15px; font-weight: bold; background: var(--card); padding: 8px 12px; border-radius: 6px; border: 1px solid var(--border); white-space: nowrap; }
  
  .tabs { display: flex; gap: 6px; border-bottom: 2px solid var(--accent); margin-bottom: 20px; flex-wrap: wrap; }
  .tab { padding: 10px 18px; background: var(--tab-bg); color: var(--text); text-decoration: none; border-radius: 6px 6px 0 0; font-weight: bold; font-size: 14px; border: 1px solid var(--border); border-bottom: none; }
  .tab:hover { background: var(--btn); }
  .tab.active { background: var(--accent); color: #fff; border-color: var(--accent); }

  .btns { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 18px; align-items: center; }
  a.btn, button { background: var(--btn); color: var(--btn-text); padding: 9px 14px; text-decoration: none; border-radius: 6px; border: 1px solid var(--border); font-weight: bold; cursor: pointer; font-size: 13px; white-space: nowrap; display: inline-flex; align-items: center; gap: 6px; }
  a.btn:hover, button:hover { background: var(--accent); color: #fff; border-color: var(--accent); }
  a.btn.primary, button.primary { background: var(--accent); color: #fff; border-color: var(--accent); }
  a.btn.primary:hover, button.primary:hover { background: #ff7e05; }
  a.logout, button.danger, a.btn.danger { background: #8b1e1e; color: #fff; border-color: #a32626; }
  a.logout:hover, button.danger:hover, a.btn.danger:hover { background: #b52626; border-color: #b52626; }
  button:disabled { opacity: 0.5; cursor: not-allowed; }
  
  form.inline { display: inline-flex; margin: 0; }
  
  .snap-actions { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .rb-slot { display: inline-flex; align-items: center; min-width: 240px; }
  form.rb-form { align-items: center; gap: 8px; }
  button.warnbtn { background: #9a5a00; color: #fff; border-color: #b86b00; }
  button.warnbtn:hover { background: #e57000; border-color: #e57000; }
  .rb-start { font-size: 12px; color: var(--muted); display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; cursor: pointer; }
  .rb-hint { font-size: 12px; color: var(--muted); white-space: nowrap; cursor: help; border-bottom: 1px dotted var(--muted); }
  
  .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 15px; margin-bottom: 20px; }
  @media (max-width: 960px) { .grid-2 { grid-template-columns: 1fr; } }
  .box-card { background: var(--card); padding: 15px; border-radius: 6px; border: 1px solid var(--border); display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
  .meta-bar { font-size: 13px; color: var(--muted); margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }
  select, input[type=text] { background: var(--pre-bg); color: var(--text); border: 1px solid var(--border); padding: 9px; border-radius: 5px; font-size: 14px; max-width: 100%; }
  
  table { width: 100%; border-collapse: collapse; background: var(--card); border-radius: 6px; overflow: hidden; margin-bottom: 20px; border: 1px solid var(--border); }
  th, td { padding: 10px 14px; text-align: left; border-bottom: 1px solid var(--border); font-size: 14px; }
  th { background: var(--btn); font-weight: bold; }
  .badge { padding: 3px 8px; border-radius: 4px; font-size: 12px; font-weight: bold; text-transform: uppercase; }
  .badge.run { background: #1e6b34; color: #fff; }
  .badge.stop { background: #666; color: #fff; }
  .badge.type { background: #2b579a; color: #fff; }

  
  pre, pre *, .mono, code { font-family: ui-monospace, 'DejaVu Sans Mono', 'Cascadia Mono', Consolas, 'Liberation Mono', monospace; }
  
  th.num, td.num { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
  td.mono { font-size: 13px; }
  tr.snaprow td { color: var(--muted); font-size: 13px; }
  tbody tr:hover td { background: rgba(229, 112, 0, 0.07); }
  .badge.bad { background: #b52626; color: #fff; }
  .badge.t-filesystem { background: #2b579a; }
  .badge.t-volume { background: #6a3d9a; }
  .badge.t-snapshot { background: #555; }
  .usage { display: flex; align-items: center; gap: 8px; min-width: 160px; }
  .usage-bar { flex: 1; height: 10px; background: var(--btn); border-radius: 5px; overflow: hidden; border: 1px solid var(--border); }
  .usage-fill { height: 100%; }
  .usage-fill.ok { background: #1e6b34; }
  .usage-fill.warn { background: #e57000; }
  .usage-fill.crit { background: #b52626; }
  span.warn { background: none; color: #e57000; font-weight: bold; }
  span.crit { color: #ff6b6b; font-weight: bold; }
  details.raw { margin-bottom: 20px; }
  
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 12px; margin-bottom: 12px; }
  .kpi { background: var(--card); border: 1px solid var(--border); border-radius: 6px; padding: 12px 14px; min-width: 0; }
  .kpi-label { font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; margin-bottom: 4px; }
  
  .kpi-value { font-size: 20px; font-weight: bold; margin-bottom: 6px; font-variant-numeric: tabular-nums; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .kpi-of { font-size: 13px; font-weight: normal; color: var(--muted); }
  .kpi-sub { font-size: 12px; color: var(--muted); margin-top: 4px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  details.raw summary { cursor: pointer; color: var(--muted); font-size: 13px; }
  pre { background: var(--pre-bg); padding: 15px; border-radius: 6px; border: 1px solid var(--border); overflow-x: auto; font-size: 14px; line-height: 1.45; margin-top: 8px; }
  footer { margin-top: 30px; padding: 12px; border-top: 1px solid var(--border); background: #181818; text-align: center; font-size: 14px; color: #ffffff; border-radius: 6px; }
  
  footer a.mail { color: inherit; text-decoration: none; border-bottom: 1px dotted #ffffff; }
  footer a.mail:hover { color: #e57000; border-bottom-color: #e57000; }
  
  .flash { border-left: 4px solid var(--accent); margin-bottom: 18px; }
  
  .selfcheck { background: var(--card); border: 1px solid var(--border); border-left: 4px solid #1e6b34; border-radius: 6px; padding: 8px 14px; margin-bottom: 16px; font-size: 13px; }
  .selfcheck.sc-warn { border-left-color: #e57000; }
  .selfcheck.sc-error { border-left-color: #b52626; }
  .selfcheck.sc-info { border-left-color: var(--muted); }
  .sc-sum { cursor: pointer; font-weight: bold; padding: 2px 0; }
  .sc-list { list-style: none; margin: 10px 0 6px; padding: 0; display: grid; gap: 6px; }
  .sc-list li { display: flex; gap: 8px; align-items: flex-start; }
  .sc-list li.sc-ok { color: var(--muted); }
  .sc-hint { color: var(--muted); font-size: 12px; margin-top: 2px; }
  .sc-foot { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; color: var(--muted); font-size: 12px; border-top: 1px solid var(--border); padding-top: 8px; margin-top: 6px; }

  
  #jobBox { display: none; background: var(--card); border: 2px solid var(--accent); border-radius: 8px; padding: 16px 20px; margin-bottom: 20px; box-shadow: 0 4px 15px rgba(229, 112, 0, 0.25); }
  .job-header { display: flex; align-items: center; gap: 12px; font-weight: bold; font-size: 16px; color: var(--accent); margin-bottom: 6px; }
  .spinner { width: 20px; height: 20px; border: 3px solid rgba(229, 112, 0, 0.3); border-top-color: var(--accent); border-radius: 50%; animation: spin 0.8s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .job-step { font-size: 14px; color: var(--text); margin-bottom: 8px; }
  
  
  .modal { display: none; position: fixed; z-index: 999; left: 0; top: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.65); }
  .modal-content { background: var(--card); color: var(--text); margin: 5% auto; padding: 25px; border: 1px solid var(--border); border-radius: 8px; max-width: 720px; line-height: 1.55; box-shadow: 0 10px 25px rgba(0,0,0,0.5); }
  .close { float: right; font-size: 24px; font-weight: bold; cursor: pointer; color: var(--accent); }
  .modal h2 { margin-top: 0; color: var(--accent); }
  .modal code { background: var(--pre-bg); padding: 2px 6px; border-radius: 4px; border: 1px solid var(--border); }
  
  .lang-switch { display: inline-flex; gap: 6px; align-items: center; }
  .lang-switch a.flag { display: inline-flex; width: 34px; height: 24px; padding: 2px; border: 2px solid transparent; border-radius: 5px; background: transparent; line-height: 0; opacity: 0.6; transition: opacity 0.15s, border-color 0.15s; }
  .lang-switch a.flag:hover { opacity: 1; }
  .lang-switch a.flag.active { border-color: var(--accent); opacity: 1; }
  .lang-switch a.flag svg { width: 100%; height: 100%; border-radius: 2px; box-shadow: 0 0 0 1px rgba(0,0,0,0.35); }
</style>
</head>
<body>
  <div class="main-content">
    <div class="topbar">
      <div class="top-left">
        <div class="clock" id="clock">--.--.---- --:--:--</div>
      </div>
      
      <h1>Light Suite <span class="brand-sub">4 Proxmox VE</span></h1>
      <div class="top-right">
        
        {lang_switch}
        
        <button type="button" onclick="openHelp()">ℹ️ ⟦Hilfe &amp; Infos⟧</button>
        <button type="button" id="themeBtn" onclick="toggleTheme()">☀️ ⟦Light-Modus⟧</button>
        <a class="btn logout" href="/logout">⟦Abmelden⟧</a>
      </div>
    </div>

    <div class="tabs">
      <a class="tab {tab_zfs}" href="/?tab=zfs">💾 ZFS &amp; SMART</a>
      <a class="tab {tab_patch}" href="/?tab=patch">🔄 Patch-Manager</a>
      <a class="tab {tab_snap}" href="/?tab=snap">📸 ⟦VM &amp; LXC Snapshots⟧</a>
      <a class="tab {tab_hw}" href="/?tab=hw">🌡️ ⟦Hardware &amp; Steuerung⟧</a>
    </div>

    <div id="jobBox">
      <div class="job-header"><div class="spinner" id="jobSpinner"></div><span id="jobTitle">⟦Arbeite...⟧</span></div>
      <div class="job-step" id="jobStep">⟦Bitte warten...⟧</div>
      <pre id="jobLog" style="display:none; max-height: 260px;"></pre>
    </div>

    {selfcheck}
    {flash}
    {tab_content}
  </div>

  <footer>
    
    &copy; 2026 by <a href="#" class="mail" data-u="ofni" data-d="hs.onerom" title="⟦E-Mail schreiben⟧" onclick="this.href='mailto:'+this.dataset.u.split('').reverse().join('')+'@'+this.dataset.d.split('').reverse().join('')">AMN</a> - Moreno IT-SUPPORT
  </footer>

  
  <div id="helpModal" class="modal" onclick="if(event.target===this)closeHelp()">
    <div class="modal-content">
      <span class="close" onclick="closeHelp()">&times;</span>      
      <h2>⟦Hilfe: Light Suite 4 Proxmox VE &amp; JSON-Cache⟧</h2>
      <p><strong>⟦Sofortige Ladezeiten durch JSON-Cache:⟧</strong><br>
      ⟦Damit du beim Wechseln der Reiter nicht warten musst, speichert die Oberfläche Snapshot-Listen und Update-Berichte in einer dauerhaften JSON-Datei (<code>/var/tmp/light_suite_cache.json</code>) und lädt sie in Millisekunden.⟧</p>
      
      <p><strong>⟦1. Reiter „ZFS &amp; SMART“:⟧</strong><br>
      ⟦Überwacht ZFS-Pools, Speicherplatz, SMART-Werte und verwaltet Snapshots für Daten-Datasets (z. B. <code>hdd08-pool/proxmox-daten</code>).
      Disks von VMs und Containern, Pool-Wurzeln und Proxmox-Speicherbereiche werden hier bewusst nicht angeboten – diese bitte im Reiter „VM &amp; LXC Snapshots“ sichern.
      Ist der Host auf ZFS installiert, gibt es zusätzlich den Eintrag „Proxmox-System vor Upgrade“. Zurückspringen geht nur über die Konsole (<code>zfs rollback</code>) bzw. ein Rettungssystem.⟧</p>
      
      <p><strong>⟦2. Reiter „Patch-Manager“:⟧</strong><br>
      
      ⟦Sucht im Hintergrund mit Live-Fortschrittsanzeige nach Updates für den Proxmox-Host, alle laufenden Linux-LXCs und laufende Linux-VMs.
      LXCs können direkt aktualisiert werden; bei VMs werden Updates nur angezeigt (benötigt den QEMU Guest Agent in der VM) und müssen in der VM installiert werden.⟧</p>
      
      <p><strong>⟦3. Reiter „VM &amp; LXC Snapshots“:⟧</strong><br>
      ⟦Zeigt alle Snapshots sofort aus dem JSON-Cache an. Über <em>„Cache aktualisieren“</em> oder nach dem Erstellen/Löschen eines Snapshots wird der Cache automatisch erneuert.<br>
      <em>„Zurückspielen“</em> setzt den Gast auf den neuesten Snapshot zurück (Rückfrage, Fortschritt oben). Ein laufender Gast wird dafür sofort gestoppt, alle Änderungen seit dem Snapshot gehen verloren.
      Ältere Snapshots lassen sich auf ZFS nicht direkt zurückspielen – dafür müssten zuerst die neueren gelöscht werden.⟧</p>

      <p><strong>⟦4. Reiter „Hardware &amp; Steuerung“:⟧</strong><br>
      ⟦Starten, Neustarten und Herunterfahren von VMs und LXCs sowie Temperaturen, Auslastung und Top-Prozesse.⟧</p>

      
      <p><strong>⟦Sprache:⟧</strong><br>
      ⟦Über die Flaggen oben rechts wechselst du zwischen Deutsch, Englisch und Spanisch. Die Auswahl wird in einem Cookie im Browser gespeichert.⟧</p>

      <p><strong>⟦Sicherheit:⟧</strong><br>
      ⟦Anmeldung über die Proxmox-API (nur freigegebene Benutzer), Verbindung per HTTPS mit dem Proxmox-Zertifikat, alle Aktionen per POST mit CSRF-Schutz. Nach 5 Fehlversuchen wird die IP für 5 Minuten gesperrt.⟧</p>

      
      <p><strong>⟦Marke:⟧</strong><br>
      ⟦Unabhängiges Community-Projekt – nicht verbunden mit, unterstützt oder gesponsert von der Proxmox Server Solutions GmbH. Proxmox® ist eine eingetragene Marke der Proxmox Server Solutions GmbH und wird hier nur verwendet, um die Kompatibilität zu beschreiben.⟧</p>
    </div>
  </div>

  <script>
    // NEU: CSRF-Token und aktueller Reiter für POST-Anfragen und Neuladen
    const CSRF_TOKEN = '{csrf_token}';
    const CURRENT_TAB = '{current_tab}';

    function confirmAction(msg) {
      return confirm(msg);
    }

    // GEÄNDERT: Jobs per POST mit CSRF-Token starten; jeder Tab verfolgt die job_id "seines" Jobs
    let pollTimer = null;
    let watchJobId = null;

    function showJobBox(title, step, spinning) {
      document.getElementById('jobBox').style.display = 'block';
      document.getElementById('jobSpinner').style.display = spinning ? 'block' : 'none';
      document.getElementById('jobTitle').textContent = title;
      document.getElementById('jobStep').textContent = step;
    }

    function beginPolling() {
      if (!pollTimer) {
        pollTimer = setInterval(pollJobStatus, 1000);
      }
      pollJobStatus();
    }

    function startJob(jobType, extra) {
      // GEÄNDERT: Texte übersetzbar
      showJobBox('⟪Starte Aufgabe...⟫', '⟪Verbinde mit Proxmox-Host...⟫', true);
      const body = new URLSearchParams(Object.assign({ type: jobType, csrf: CSRF_TOKEN }, extra || {}));
      fetch('/api/start_job', { method: 'POST', body: body, headers: { 'X-CSRF-Token': CSRF_TOKEN } })
        .then(r => {
          if (r.status === 401) { window.location.href = '/login'; return null; }
          return r.json();
        })
        .then(data => {
          if (!data) return;
          if (data.job_id) {
            watchJobId = data.job_id;
          }
          if (!data.started) {
            showJobBox('⟪Hinweis⟫', data.msg || '⟪Job konnte nicht gestartet werden.⟫', false);
            if (data.job_id) beginPolling();
            return;
          }
          beginPolling();
        })
        .catch(() => showJobBox('⟪Fehler⟫', '⟪Verbindung zum Server fehlgeschlagen.⟫', false));
    }

    function pollJobStatus() {
      fetch('/api/job_status')
        .then(r => {
          if (r.status === 401) { window.location.href = '/login'; return null; }
          return r.json();
        })
        .then(data => {
          if (!data || watchJobId === null || data.job_id !== watchJobId) return;
          showJobBox(data.title, data.progress, data.running);
          if (data.output) {
            const logEl = document.getElementById('jobLog');
            logEl.style.display = 'block';
            logEl.textContent = data.output;
          }
          if (!data.running && data.done) {
            clearInterval(pollTimer);
            pollTimer = null;
            watchJobId = null;
            setTimeout(() => { window.location.href = '/?tab=' + encodeURIComponent(CURRENT_TAB); }, 1200);
          }
        })
        .catch(() => {});
    }

    fetch('/api/job_status').then(r => r.json()).then(data => {
      if (data.running) {
        watchJobId = data.job_id;
        beginPolling();
      }
    }).catch(() => {});

    function updateClock() {
      const now = new Date();
      // GEÄNDERT: Datumsformat passend zur gewählten Sprache
      const d = now.toLocaleDateString('{js_locale}', { day: '2-digit', month: '2-digit', year: 'numeric' });
      const t = now.toLocaleTimeString('{js_locale}', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
      document.getElementById('clock').textContent = d + ' ' + t;
    }
    setInterval(updateClock, 1000);
    updateClock();

    function applyTheme(mode) {
      if (mode === 'light') {
        document.body.classList.add('light');
        // GEÄNDERT: Texte übersetzbar
        document.getElementById('themeBtn').textContent = '🌙 ⟪Dark-Modus⟫';
      } else {
        document.body.classList.remove('light');
        document.getElementById('themeBtn').textContent = '☀️ ⟪Light-Modus⟫';
      }
    }
    function toggleTheme() {
      const next = document.body.classList.contains('light') ? 'dark' : 'light';
      localStorage.setItem('zfs_theme', next);
      applyTheme(next);
    }
    applyTheme(localStorage.getItem('zfs_theme') || 'dark');

    function openHelp() { document.getElementById('helpModal').style.display = 'block'; }
    function closeHelp() { document.getElementById('helpModal').style.display = 'none'; }
  </script>
</body>
</html>"""

class ThreadingServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    #
    daemon_threads = True

    #
    def handle_error(self, request, client_address):
        err = sys.exc_info()[1]
        if isinstance(err, (ssl.SSLError, ConnectionError, TimeoutError)):
            LOG.info("Verbindung von %s abgebrochen: %s", client_address[0], err)
        else:
            LOG.exception("Fehler bei Anfrage von %s", client_address[0])

class Handler(http.server.BaseHTTPRequestHandler):
    #
    timeout = 30

    def log_message(self, format, *args):
        pass

    #
    def end_headers(self):
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if USE_TLS:
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        super().end_headers()

    def client_ip(self):
        return self.client_address[0]

    def get_session_token(self):
        cookie_header = self.headers.get("Cookie", "")
        for part in cookie_header.split(";"):
            part = part.strip()
            if part.startswith("zfs_session="):
                return part.split("=", 1)[1]
        return None

    #
    def detect_lang(self):
        for part in self.headers.get("Cookie", "").split(";"):
            part = part.strip()
            if part.startswith(LANG_COOKIE + "="):
                val = part.split("=", 1)[1].strip()
                if val in LANGS:
                    return val
        for item in self.headers.get("Accept-Language", "").split(","):
            code = item.split(";")[0].strip().lower()[:2]
            if code in LANGS:
                return code
        return DEFAULT_LANG

    #
    def current_session(self):
        token = self.get_session_token()
        sess = get_session(token)
        return (token, sess) if sess else (None, None)

    def send_html(self, page, status=200):
        self.send_response(status)
        self.send_header("Content-type", "text/html; charset=utf-8")
        #
        self.send_header("Cache-Control", "no-store")
        #
        self.send_header("Vary", "Cookie, Accept-Language")
        self.end_headers()
        #
        page = translate_text(translate_js(page), cur_lang(), html_mode=True)
        self.wfile.write(page.encode("utf-8"))

    def redirect(self, location, cookie=None):
        self.send_response(303)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Location", location)
        self.end_headers()

    def render_login(self, msg="", msg_type="info", status=200):
        msg_html = f'<div class="msg {msg_type}">{html.escape(msg)}</div>' if msg else ""
        #
        page = (LOGIN_HTML.replace("{message_box}", msg_html)
                .replace("{lang_switch}", lang_switch_html("/login"))
                .replace("{lang}", cur_lang()))
        self.send_html(page, status)

    def send_json(self, obj, status=200):
        self.send_response(status)
        self.send_header("Content-type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        #
        if isinstance(obj, dict):
            obj = {k: translate_text(v, cur_lang(), False) for k, v in obj.items()}
        self.wfile.write(json.dumps(obj).encode("utf-8"))

    #
    def read_post_params(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            length = 0
        if length < 0 or length > MAX_POST_BYTES:
            return None
        body = self.rfile.read(length).decode("utf-8", errors="replace") if length else ""
        return urllib.parse.parse_qs(body)

    #
    def do_POST(self):
        #
        set_lang(self.detect_lang())
        parsed = urllib.parse.urlparse(self.path)
        params = self.read_post_params()
        if params is None:
            self.send_response(413)
            self.end_headers()
            return

        if parsed.path == "/login":
            self.handle_login(params)
            return

        token, sess = self.current_session()
        if not sess:
            if parsed.path.startswith("/api/"):
                #
                self.send_json({"started": False, "msg": T("Nicht angemeldet.")}, 401)
            else:
                self.redirect("/login")
            return

        #
        sent = params.get("csrf", [""])[0] or self.headers.get("X-CSRF-Token", "")
        if not sent or not hmac.compare_digest(sent, sess["csrf"]):
            LOG.warning("CSRF-Prüfung fehlgeschlagen von %s für %s", self.client_ip(), parsed.path)
            if parsed.path.startswith("/api/"):
                #
                self.send_json({"started": False, "msg": T("Ungültiges Sicherheits-Token. Bitte Seite neu laden.")}, 403)
            else:
                self.send_html("<h3>⟦Ungültiges Sicherheits-Token. Bitte Seite neu laden.⟧</h3>", 403)
            return

        if parsed.path == "/api/start_job":
            self.handle_start_job(params, sess)
        elif parsed.path == "/action":
            self.handle_action(params, token, sess)
        else:
            self.send_response(404)
            self.end_headers()

    #
    def handle_login(self, params):
        ip = self.client_ip()
        remaining = login_block_remaining(ip)
        if remaining:
            LOG.warning("Anmeldung von gesperrter IP %s abgewiesen", ip)
            #
            self.render_login(T("Zu viele Fehlversuche. Bitte in {0} Sekunden erneut versuchen.", remaining), "error", 429)
            return
        user = params.get("username", [""])[0].strip()
        pw = params.get("password", [""])[0]
        ok, full_user = check_pam_auth(user, pw)
        if ok:
            reset_login_fails(ip)
            token = create_session(full_user)
            LOG.info("Anmeldung erfolgreich: %s von %s", full_user, ip)
            secure = "; Secure" if USE_TLS else ""
            self.redirect("/", f"zfs_session={token}; Path=/; HttpOnly; SameSite=Strict{secure}")
        else:
            register_login_fail(ip)
            LOG.warning("Anmeldung fehlgeschlagen: %s von %s", full_user or "-", ip)
            #
            self.render_login(T("Anmeldung fehlgeschlagen. Benutzername oder Passwort ungültig."), "error")

    #
    def handle_start_job(self, params, sess):
        jtype = params.get("type", [""])[0]
        tag = clean_tag(params.get("tag", [""])[0])
        #
        jobs = {
            "check_updates": (T("Suche nach Updates..."), worker_check_updates, ()),
            "upgrade_lxc": (T("Aktualisiere LXC-Container..."), worker_upgrade_lxcs, (False,)),
            "upgrade_lxc_snap": (T("Aktualisiere LXC-Container..."), worker_upgrade_lxcs, (True,)),
            "snap_all": (T("Massen-Snapshot..."), worker_snap_all, (tag,)),
        }
        if jtype not in jobs:
            self.send_json({"started": False, "msg": T("Unbekannter Job-Typ.")}, 400)
            return
        title, func, args = jobs[jtype]
        job_id = try_start_job(jtype, title)
        if job_id is None:
            with JOB_LOCK:
                running_id = JOB_STATE["job_id"]
            self.send_json({"started": False, "msg": T("Ein Job läuft bereits."), "job_id": running_id}, 409)
            return
        LOG.info("Job %s (#%s) gestartet von %s (%s)", jtype, job_id, sess["user"], self.client_ip())
        threading.Thread(target=run_job, args=(func,) + args, daemon=True).start()
        self.send_json({"started": True, "job_id": job_id})

    #
    def handle_action(self, params, token, sess):
        tab = params.get("tab", [""])[0]
        op = params.get("op", [""])[0]
        p = lambda k: params.get(k, [""])[0]
        target = f"/?tab={tab}" if tab in ("zfs", "patch", "snap", "hw") else "/"
        title, text = "", ""

        #
        if tab == "sys" and op == "selfcheck":
            back = p("back")
            target = f"/?tab={back}" if back in ("zfs", "patch", "snap", "hw") else "/"
            run_self_check()
            with SELF_CHECK_LOCK:
                res = SELF_CHECK["results"]
            n_err = sum(1 for r in res if r["level"] == "error")
            n_warn = sum(1 for r in res if r["level"] == "warn")
            #
            title, text = T("Selbstprüfung"), T("Erneut geprüft: {0} Fehler, {1} Warnung(en). Details im Kasten oben.", n_err, n_warn)

        elif tab == "zfs" and op == "snap":
            ds = p("ds")
            #
            data_ds, host_root, _ = get_snapshot_datasets()
            if ds not in data_ds and ds != host_root:
                #
                title, text = T("Snapshot abgebrochen"), T("Dieses Dataset kann hier nicht gesichert werden. VMs und Container bitte im Reiter „VM & LXC Snapshots“ sichern.")
            else:
                tag = clean_tag(p("tag"))
                #
                if ds == host_root and not tag:
                    tag = "vor-upgrade"
                ts = datetime.now().strftime("%Y-%m-%d_%H-%M")
                snap_name = f"{ds}@manual_{ts}" + (f"_{tag}" if tag else "")
                rc, out = run_cmd(["zfs", "snapshot", snap_name], timeout=30)
                title = T("ZFS-Snapshot erstellt: {0}", snap_name) if rc == 0 else T("ZFS-Snapshot fehlgeschlagen")
                text = T("Erfolgreich erstellt:\n{0}", snap_name) if rc == 0 else T("Fehler: {0}", out)
        elif tab == "zfs" and op == "delsnap":
            snap = p("target")
            if snap in get_manual_zfs_snapshots() and "@manual_" in snap:
                rc, out = run_cmd(["zfs", "destroy", snap], timeout=30)
                title = T("ZFS-Snapshot gelöscht: {0}", snap) if rc == 0 else T("Löschen fehlgeschlagen")
                text = T("Erfolgreich gelöscht:\n{0}", snap) if rc == 0 else T("Fehler: {0}", out)
            else:
                title, text = T("Löschen abgebrochen"), T("Ungültiger oder geschützter Snapshot.")
        elif tab == "zfs" and op == "scrub":
            title, text = T("ZFS Scrub (Selbstheilung)"), run_scrub_all()
            target = "/?tab=zfs&cmd=status"

        elif tab == "snap" and op == "refresh":
            refresh_snapshots_cache()
            title, text = T("Cache aktualisiert"), T("Snapshot-Liste frisch eingelesen und im JSON-Cache gespeichert.")
        elif tab == "snap" and op == "snap_one":
            g = find_guest(p("gtype"), p("vmid"))
            if not g:
                title, text = T("Snapshot abgebrochen"), T("Unbekannte VM bzw. unbekannter Container.")
            else:
                snap_name = "Manual_" + datetime.now().strftime("%Y%m%d_%H%M")
                cmd = ["pct", "snapshot", g["vmid"], snap_name] if g["type"] == "lxc" else ["qm", "snapshot", g["vmid"], snap_name]
                rc, out = run_cmd(cmd, timeout=300)
                title = T("Snapshot erstellt") if rc == 0 else T("Snapshot fehlgeschlagen")
                text = T("Snapshot '{0}' für {1} {2} erstellt.", snap_name, g['type'].upper(), g['vmid']) if rc == 0 else T("Fehler: {0}", out)
                refresh_snapshots_cache()
        elif tab == "snap" and op == "del_one":
            g = find_guest(p("gtype"), p("vmid"))
            sname = p("sname")
            #
            if not g or sname not in [s["snap"] for s in fetch_guest_snapshots(g)]:
                title, text = T("Löschen abgebrochen"), T("Unbekannter Gast oder Snapshot.")
            else:
                cmd = ["pct", "delsnapshot", g["vmid"], sname] if g["type"] == "lxc" else ["qm", "delsnapshot", g["vmid"], sname]
                rc, out = run_cmd(cmd, timeout=300)
                title = T("Snapshot gelöscht") if rc == 0 else T("Löschen fehlgeschlagen")
                text = T("Snapshot '{0}' von {1} {2} gelöscht.", sname, g['type'].upper(), g['vmid']) if rc == 0 else T("Fehler: {0}", out)
                refresh_snapshots_cache()

        #
        elif tab == "snap" and op == "rollback":
            g = find_guest(p("gtype"), p("vmid"))
            sname = p("sname")
            live = fetch_guest_snapshots(g) if g else []
            if not g or sname not in [s["snap"] for s in live]:
                #
                title, text = T("Rollback abgebrochen"), T("Unbekannter Gast oder Snapshot.")
            elif sname != newest_snapshot_name(live):
                title, text = T("Rollback abgebrochen"), T("Zurückspielen ist nur auf den neuesten Snapshot möglich. "
                                                           "Neuere Snapshots müssten vorher gelöscht werden.")
            elif try_start_job("guest_rollback", f"rollback {g['vmid']}") is None:
                title, text = T("Abgebrochen"), T("Ein anderer Job läuft gerade. Bitte warten, bis er fertig ist.")
            else:
                start_after = p("start_after") == "1"
                threading.Thread(target=run_job, args=(worker_guest_rollback, g, sname, start_after), daemon=True).start()
                title, text = T("Rollback gestartet"), T("{0} {1} ({2}) wird auf '{3}' zurückgesetzt – Fortschritt siehe oben.", g['type'].upper(), g['vmid'], g['name'], sname)

        #
        elif tab == "hw" and op in ("shutdown", "reboot", "stop"):
            g = find_guest(p("gtype"), p("vmid"))
            #
            if not g:
                title, text = T("Abgebrochen"), T("Unbekannte VM bzw. unbekannter Container.")
            elif try_start_job("guest_power", f"{op} {g['vmid']}") is None:
                title, text = T("Abgebrochen"), T("Ein anderer Job läuft gerade. Bitte warten, bis er fertig ist.")
            else:
                threading.Thread(target=run_job, args=(worker_guest_power, g, op), daemon=True).start()
                title, text = T("Steuerbefehl"), T("{0} für {1} {2} ({3}) gestartet – Fortschritt siehe oben.", op.upper(), g['type'].upper(), g['vmid'], g['name'])
        elif tab == "hw" and op == "start":
            g = find_guest(p("gtype"), p("vmid"))
            if not g:
                title, text = T("Abgebrochen"), T("Unbekannte VM bzw. unbekannter Container.")
            else:
                tool = "pct" if g["type"] == "lxc" else "qm"
                rc, out = run_cmd([tool, op, g["vmid"]], timeout=120)
                title = T("Steuerbefehl")
                text = T("Befehl {0} an {1} {2} ({3}) gesendet.", op.upper(), g['type'].upper(), g['vmid'], g['name']) if rc == 0 else T("Fehler: {0}", out)
        else:
            title, text = T("Unbekannte Aktion"), T("Die Aktion wurde nicht ausgeführt.")

        #
        LOG.info("Aktion %s/%s von %s (%s): %s", tab, op, sess["user"], self.client_ip(), tr_de(title))
        set_flash(token, f'<h3>{html.escape(title)}</h3><pre class="flash">{html.escape(text)}</pre>')
        self.redirect(target)

    #
    def build_zfs_tab(self, query, csrf):
        cmd = query.get("cmd", ["status"])[0]
        #
        if cmd == "zpool":
            title = T("Speicherplatz (ZFS-Pools)")
            body = zpool_space_html()
        elif cmd == "zfs":
            title = "Datasets & Snapshots"
            body = zfs_datasets_html()
        elif cmd == "smart":
            title = T("SMART-Gesundheitswerte")
            body = smart_html()
        else:
            title = T("Pool-Status")
            _, output = run_cmd(["zpool", "status"], timeout=10)
            body = f"<pre>{html.escape(output or T('Keine Ausgabe.'))}</pre>"

        #
        data_ds, host_root, hidden = get_snapshot_datasets()
        ds_options = ""
        if data_ds:
            ds_options += '<optgroup label="⟦Daten-Datasets⟧">' + "".join(
                f'<option value="{html.escape(d)}">{html.escape(d)}</option>' for d in data_ds) + "</optgroup>"
        if host_root:
            ds_options += (f'<optgroup label="⟦Proxmox-System⟧"><option value="{html.escape(host_root)}">'
                           f'⟦Proxmox-System vor Upgrade⟧ ({html.escape(host_root)})</option></optgroup>')
        snap_disabled = "" if (data_ds or host_root) else "disabled"
        if not ds_options:
            ds_options = '<option value="">⟦Keine Daten-Datasets vorhanden⟧</option>'
        ds_hint = ('<div class="meta-bar"><span>' +
                   T('{0} Gast-Disks, Pool-Wurzeln und Proxmox-Speicherbereiche sind ausgeblendet. '
                     'VMs und Container bitte im Reiter <a href="/?tab=snap" style="color:var(--accent)">„VM &amp; LXC Snapshots“</a> sichern – '
                     'dort werden Konfiguration und Disks gemeinsam und für Proxmox sichtbar gesichert.', hidden) +
                   '</span></div>')
        snaps = get_manual_zfs_snapshots()
        if snaps:
            snap_options = "".join(f'<option value="{html.escape(s)}">{html.escape(s)}</option>' for s in snaps)
            del_disabled = ""
        else:
            snap_options = '<option value="">⟦Keine manuellen ZFS-Snapshots vorhanden⟧</option>'
            del_disabled = "disabled"

        #
        scrub_btn = action_button(csrf, "zfs", "scrub", "⟦Scrub starten⟧",
                                  confirm_msg=T("Scrub für alle ZFS-Pools starten? Das erzeugt je nach Poolgröße mehrere Stunden hohe Festplattenlast."))
        #
        view = cmd if cmd in ("status", "zpool", "zfs", "smart") else "status"
        btn_cls = lambda c: "btn primary" if c == view else "btn"
        csrf_in = csrf_field(csrf)

        return f"""
        <div class="btns">
          <a class="{btn_cls('status')}" href="/?tab=zfs&amp;cmd=status">⟦Pool-Status⟧</a>
          <a class="{btn_cls('zpool')}" href="/?tab=zfs&amp;cmd=zpool">⟦Speicherplatz⟧</a>
          <a class="{btn_cls('zfs')}" href="/?tab=zfs&amp;cmd=zfs">Datasets &amp; Snapshots</a>
          <a class="{btn_cls('smart')}" href="/?tab=zfs&amp;cmd=smart">⟦SMART-Werte⟧</a>
          {scrub_btn}
        </div>
        <div class="grid-2">
          <form class="box-card" method="POST" action="/action">
            {csrf_in}
            <input type="hidden" name="tab" value="zfs">
            <input type="hidden" name="op" value="snap">
            <strong>⟦Dataset-Snapshot:⟧</strong>
            <select name="ds">{ds_options}</select>
            <input type="text" name="tag" placeholder="⟦Name (optional)⟧" size="16" maxlength="20">
            <button type="submit" {snap_disabled}>⟦Erstellen⟧</button>
          </form>
          <form class="box-card" method="POST" action="/action" data-confirm="⟦Manuellen ZFS-Snapshot wirklich löschen?⟧" onsubmit="return confirmAction(this.dataset.confirm)">
            {csrf_in}
            <input type="hidden" name="tab" value="zfs">
            <input type="hidden" name="op" value="delsnap">
            <strong>⟦Snapshot löschen:⟧</strong>
            <select name="target">{snap_options}</select>
            <button type="submit" class="danger" {del_disabled}>⟦Löschen⟧</button>
          </form>
        </div>
        {ds_hint}
        <h3>{html.escape(title)}</h3>
        {body}
        """

    def build_patch_tab(self):
        cache = load_cache()
        #
        report = cache.get("patch_report") or T("Noch kein Update-Bericht im Cache. Klicke oben auf 'Nach Updates suchen'.")
        last_time = cache.get("patch_time", T("Nie"))

        #
        return f"""
        <div class="btns">
          
          <button type="button" class="primary" onclick="startJob('check_updates')">🔍 ⟦Nach Updates suchen (Host + LXCs + VMs)⟧</button>
          
          <button type="button" data-confirm="⟦Nur LXCs mit anstehenden Updates werden aktualisiert – vorher wird für genau diese ein Snapshot erstellt. Container ohne Updates bleiben unberührt. Fortfahren?⟧" onclick="if(confirmAction(this.dataset.confirm)) startJob('upgrade_lxc_snap')">🛡️ ⟦LXCs mit Snapshot aktualisieren⟧</button>
          <button type="button" data-confirm="⟦Alle laufenden LXCs direkt ohne Snapshot aktualisieren?⟧" onclick="if(confirmAction(this.dataset.confirm)) startJob('upgrade_lxc')">⚡ ⟦LXCs direkt aktualisieren⟧</button>
        </div>
        <div class="meta-bar">
          <span><strong>⟦Letzter Prüfstand (JSON-Cache):⟧</strong> {html.escape(last_time)}</span>
          <span>⟦Hinweis: Host &amp; Windows-VMs werden aus Sicherheitsgründen nicht automatisch neu gestartet.⟧</span>
        </div>
        
        <div class="meta-bar">
          <span>⟦Linux-VMs (Debian/Ubuntu) werden über den QEMU Guest Agent nur geprüft – Updates bitte in der VM selbst installieren.⟧</span>
        </div>
        <h3>⟦Update-Bericht⟧</h3>
        <pre>{html.escape(report)}</pre>
        """

    ##
    def rollback_form(self, csrf, s, running):
        #
        kind = T("Container") if s["type"] == "lxc" else "VM"
        when = s["info"].split(" – ")[0] if s.get("snaptime") else s["snap"]
        msg = T("{0} {1} ({2}) auf Snapshot '{3}' zurücksetzen?\n\n"
                "Alle Änderungen seit {4} gehen unwiderruflich verloren.\n"
                "Ein laufender Gast wird dafür sofort gestoppt (kein sauberes Herunterfahren).",
                kind, s['vmid'], s['guest_name'], s['snap'], when)
        checked = " checked" if running else ""
        return (f'<form class="inline rb-form" method="POST" action="/action" data-confirm="{html.escape(msg)}" onsubmit="return confirmAction(this.dataset.confirm)">'
                f'{csrf_field(csrf)}<input type="hidden" name="tab" value="snap"><input type="hidden" name="op" value="rollback">'
                f'<input type="hidden" name="gtype" value="{html.escape(s["type"])}"><input type="hidden" name="vmid" value="{html.escape(s["vmid"])}">'
                f'<input type="hidden" name="sname" value="{html.escape(s["snap"])}">'
                f'<button type="submit" class="warnbtn">↩️ ⟦Zurückspielen⟧</button>'
                f'<label class="rb-start" title="⟦Gast nach dem Rollback automatisch starten⟧"><input type="checkbox" name="start_after" value="1"{checked}> ⟦danach starten⟧</label>'
                f'</form>')

    #
    def build_snap_tab(self, csrf):
        cache = load_cache()
        if not cache.get("guests"):
            cache = refresh_snapshots_cache()

        guests = cache.get("guests", [])
        snaps = cache.get("snapshots", [])
        #
        snap_time = cache.get("snap_time", T("Unbekannt"))

        guest_rows = ""
        for g in guests:
            badge_cls = "run" if g["status"] == "running" else "stop"
            btn = action_button(csrf, "snap", "snap_one", "📸 ⟦Snapshot erstellen⟧", {"gtype": g["type"], "vmid": g["vmid"]})
            guest_rows += f"""
            <tr>
              <td><span class="badge type">{html.escape(g['type'].upper())}</span></td>
              <td><strong>{html.escape(g['vmid'])}</strong></td>
              <td>{html.escape(g['name'])}</td>
              <td><span class="badge {badge_cls}">{html.escape(g['status'])}</span></td>
              <td>{btn}</td>
            </tr>"""

        #
        newest = {}
        for key in {(x["type"], x["vmid"]) for x in snaps}:
            newest[key] = newest_snapshot_name([x for x in snaps if (x["type"], x["vmid"]) == key])
        status_of = {(g["type"], g["vmid"]): g["status"] for g in guests}

        snap_rows = ""
        for s in snaps:
            del_btn = action_button(csrf, "snap", "del_one", "🗑️ ⟦Löschen⟧",
                                    {"gtype": s["type"], "vmid": s["vmid"], "sname": s["snap"]},
                                    css="danger", confirm_msg=T("Snapshot {0} wirklich löschen?", s['snap']))
            #
            if newest.get((s["type"], s["vmid"])) == s["snap"]:
                del_btn = '<span class="rb-slot">' + self.rollback_form(csrf, s, status_of.get((s["type"], s["vmid"])) == "running") + '</span>' + del_btn
            else:
                del_btn = ('<span class="rb-slot"><span class="rb-hint" title="⟦Auf ZFS kann nur auf den neuesten Snapshot zurückgespielt werden. '
                           'Für diesen Stand müssten die neueren Snapshots vorher gelöscht werden.⟧">'
                           '⟦Rollback nur auf neuesten Snapshot⟧</span></span>' + del_btn)
            snap_rows += f"""
            <tr>
              <td><span class="badge type">{html.escape(s['type'].upper())}</span> {html.escape(s['vmid'])} ({html.escape(s['guest_name'])})</td>
              <td><strong>{html.escape(s['snap'])}</strong></td>
              <td>{html.escape(s['info'])}</td>
              <td><div class="snap-actions">{del_btn}</div></td>
            </tr>"""
        if not snap_rows:
            snap_rows = '<tr><td colspan="4">⟦Aktuell keine VM- oder LXC-Snapshots im Cache vorhanden.⟧</td></tr>'

        refresh_btn = action_button(csrf, "snap", "refresh", "🔄 ⟦Cache aktualisieren⟧")

        return f"""
        <div class="box-card" style="margin-bottom: 16px; justify-content: space-between;">
          <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap;">
            <strong>⟦Massen-Snapshot (alle VMs &amp; LXCs):⟧</strong>
            <input type="text" id="massTag" placeholder="⟦Optionaler Grund (z.B. Patchday)⟧" size="22" maxlength="20">
            
            <button type="button" class="primary" data-confirm="⟦Für ALLE VMs und LXCs gleichzeitig einen Snapshot erstellen?⟧" onclick="if(confirmAction(this.dataset.confirm)) startJob('snap_all', {{tag: document.getElementById('massTag').value}})">📸 ⟦Alle Instanzen jetzt sichern⟧</button>
          </div>
          {refresh_btn}
        </div>
        <div class="meta-bar">
          <span><strong>⟦Cache-Stand:⟧</strong> {html.escape(snap_time)} ⟦(Sofortanzeige ohne Wartezeit)⟧</span>
        </div>
        <h3>⟦Vorhandene VM- &amp; LXC-Snapshots⟧</h3>
        <table>
          <thead><tr><th>⟦Instanz⟧</th><th>⟦Snapshot-Name⟧</th><th>⟦Details / Datum⟧</th><th>⟦Aktion⟧</th></tr></thead>
          <tbody>{snap_rows}</tbody>
        </table>
        <h3>⟦Einzelne Instanz sichern⟧</h3>
        <table>
          <thead><tr><th>⟦Typ⟧</th><th>ID</th><th>⟦Name⟧</th><th>⟦Status⟧</th><th>⟦Aktion⟧</th></tr></thead>
          <tbody>{guest_rows}</tbody>
        </table>
        """

    #
    #
    def build_hw_tab(self, csrf):
        guest_rows = ""
        #
        guests = fetch_pve_guests_live()
        for g in guests:
            is_run = g["status"] == "running"
            badge_cls = "run" if is_run else "stop"
            fields = {"gtype": g["type"], "vmid": g["vmid"]}
            if is_run:
                #
                ctrls = (action_button(csrf, "hw", "reboot", "🔄 ⟦Neustart⟧", fields, confirm_msg=T("{0} wirklich neu starten?", g['name'])) +
                         action_button(csrf, "hw", "shutdown", "🛑 ⟦Herunterfahren⟧", fields, css="danger", confirm_msg=T("{0} sauber herunterfahren?", g['name'])) +
                         #
                         action_button(csrf, "hw", "stop", "⛔ ⟦Stopp erzwingen⟧", fields, css="danger", confirm_msg=T("{0} HART stoppen (wie Stecker ziehen)? Ungespeicherte Daten gehen verloren.", g['name'])))
            else:
                ctrls = action_button(csrf, "hw", "start", "▶️ ⟦Starten⟧", fields, css="primary")

            guest_rows += f"""
            <tr>
              <td><span class="badge type">{html.escape(g['type'].upper())}</span></td>
              <td><strong>{html.escape(g['vmid'])}</strong></td>
              <td>{html.escape(g['name'])}</td>
              <td><span class="badge {badge_cls}">{html.escape(g['status'])}</span></td>
              <td><div class="btns" style="margin:0;">{ctrls}</div></td>
            </tr>"""

        #
        hw_html = get_hardware_html(guests)

        return f"""
        <h3>⟦Schnellsteuerung: VMs &amp; LXC-Container⟧</h3>
        <table>
          <thead><tr><th>⟦Typ⟧</th><th>ID</th><th>⟦Name⟧</th><th>⟦Status⟧</th><th>⟦Steuerung⟧</th></tr></thead>
          <tbody>{guest_rows}</tbody>
        </table>
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <h3>⟦Hardware-, Temperatur- &amp; Systemwerte⟧</h3>
          <a class="btn" href="/?tab=hw">🔄 ⟦Werte aktualisieren⟧</a>
        </div>
        {hw_html}
        """

    def do_GET(self):
        #
        set_lang(self.detect_lang())
        parsed = urllib.parse.urlparse(self.path)

        #
        if parsed.path == "/lang":
            q = urllib.parse.parse_qs(parsed.query)
            code = q.get("l", [""])[0]
            back = q.get("back", ["/"])[0]
            if not back.startswith("/") or back.startswith("//") or "\\" in back or "\r" in back or "\n" in back:
                back = "/"
            if code not in LANGS:
                self.redirect(back)
                return
            secure = "; Secure" if USE_TLS else ""
            self.redirect(back, f"{LANG_COOKIE}={code}; Path=/; Max-Age=31536000; SameSite=Lax{secure}")
            return

        if parsed.path.startswith("/fonts/"):
            variant = parsed.path.replace("/fonts/", "").replace(".ttf", "")
            font_path = CARLITO_FONTS.get(variant) or CARLITO_FONTS.get("regular")
            if font_path and os.path.exists(font_path):
                with open(font_path, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-type", "font/ttf")
                self.send_header("Cache-Control", "public, max-age=86400")
                self.end_headers()
                self.wfile.write(data)
            else:
                self.send_response(404)
                self.end_headers()
            return

        if parsed.path == "/logout":
            token = self.get_session_token()
            if token:
                destroy_session(token)
            secure = "; Secure" if USE_TLS else ""
            self.redirect("/login?logged_out=1", f"zfs_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict{secure}")
            return

        query = urllib.parse.parse_qs(parsed.query)
        token, sess = self.current_session()

        if parsed.path == "/login":
            if sess:
                self.redirect("/")
                return
            if query.get("logged_out"):
                #
                self.render_login(T("Du wurdest erfolgreich abgemeldet."), "info")
            else:
                self.render_login()
            return

        if not sess:
            if parsed.path.startswith("/api/"):
                self.send_response(401)
                self.end_headers()
                return
            self.redirect("/login")
            return

        #
        if parsed.path == "/api/job_status":
            with JOB_LOCK:
                state_copy = dict(JOB_STATE)
            self.send_json(state_copy)
            return

        if parsed.path != "/":
            self.send_response(404)
            self.end_headers()
            return

        csrf = sess["csrf"]
        tab = query.get("tab", ["zfs"])[0]
        if tab == "patch":
            content = self.build_patch_tab()
        elif tab == "snap":
            content = self.build_snap_tab(csrf)
        elif tab == "hw":
            content = self.build_hw_tab(csrf)
        else:
            tab = "zfs"
            content = self.build_zfs_tab(query, csrf)

        page = (MAIN_HTML
                .replace("{tab_zfs}", "active" if tab == "zfs" else "")
                .replace("{tab_patch}", "active" if tab == "patch" else "")
                .replace("{tab_snap}", "active" if tab == "snap" else "")
                .replace("{tab_hw}", "active" if tab == "hw" else "")
                .replace("{csrf_token}", csrf)
                .replace("{current_tab}", tab)
                .replace("{flash}", pop_flash(token))
                #
                .replace("{selfcheck}", render_self_check(csrf, tab))
                #
                .replace("{lang_switch}", lang_switch_html(self.path if self.path.startswith("/?") or self.path == "/" else "/"))
                .replace("{lang}", cur_lang())
                .replace("{js_locale}", JS_LOCALES.get(cur_lang(), "de-DE"))
                .replace("{tab_content}", content))

        self.send_html(page)

#
SELF_CHECK = {"time": "", "running": False, "results": []}
SELF_CHECK_LOCK = threading.Lock()

def _which(name):
    for d in os.environ.get("PATH", "/usr/sbin:/usr/bin:/sbin:/bin").split(os.pathsep) + ["/usr/sbin", "/sbin"]:
        path = os.path.join(d, name)
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None

def collect_self_check():
    res = []
    add = lambda level, title, hint="": res.append({"level": level, "title": title, "hint": hint})

    #
    if os.geteuid() == 0:
        add("ok", T("Läuft als root"))
    else:
        add("error", T("Läuft nicht als root"), T("Snapshots, Updates und Steuerbefehle sind nur als root möglich."))
    missing = [t for t in ("pvesh", "qm", "pct") if not _which(t)]
    if missing or not os.path.isdir("/etc/pve"):
        add("error", T("Kein Proxmox-Host erkannt"), T("Es fehlt: {0}. Das Script muss direkt auf dem Proxmox-Host laufen, nicht in einer VM oder einem LXC.",
                                                         ", ".join(missing or ["/etc/pve"])))
        return res
    add("ok", T("Proxmox-Werkzeuge vorhanden (pvesh, qm, pct)"))
    if sys.version_info < (3, 11):
        add("warn", T("Python {0} ist älter als 3.11", f"{sys.version_info.major}.{sys.version_info.minor}"), T("Getestet ist das Script ab Python 3.11 (Proxmox 8)."))

    #
    if pvesh_json(f"/nodes/{LOCAL_NODE}/status", timeout=15) is not None:
        add("ok", T("Knoten '{0}' gefunden", LOCAL_NODE))
    else:
        nodes = pvesh_json("/nodes", timeout=15) or []
        names = ", ".join(n.get("node", "?") for n in nodes if isinstance(n, dict)) or T("keine")
        add("error", T("Knoten '{0}' nicht über die Proxmox-API erreichbar", LOCAL_NODE),
            T("Bekannte Knoten: {0}. Der kurze Hostname muss dem Proxmox-Knotennamen entsprechen, sonst bleiben Gäste und Snapshots leer.", names))
    if os.path.exists("/etc/pve/corosync.conf"):
        add("info", T("Cluster erkannt"), T("Angezeigt werden nur die Gäste dieses Knotens. Für weitere Knoten das Tool dort separat betreiben."))

    #
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        urllib.request.urlopen(PVE_API_TICKET_URL.replace("/access/ticket", "/version"), context=ctx, timeout=10)
        add("ok", T("Proxmox-API für die Anmeldung erreichbar"))
    except urllib.error.HTTPError:
        add("ok", T("Proxmox-API für die Anmeldung erreichbar"))
    except Exception as e:
        add("error", T("Proxmox-API (Port 8006) nicht erreichbar"), T("Ohne sie ist keine Anmeldung möglich ({0}). Läuft der Dienst pveproxy?", e))
    tfa_users = []
    for entry in pvesh_json("/access/tfa", timeout=15) or []:
        if isinstance(entry, dict) and entry.get("userid") in ALLOWED_USERS:
            if any(isinstance(t, dict) and t.get("enable", 1) not in (0, "0", False) for t in entry.get("entries") or []):
                tfa_users.append(entry["userid"])
    realm = pvesh_json("/access/domains/pam", timeout=15)
    realm_tfa = realm.get("tfa") if isinstance(realm, dict) else None
    if tfa_users or realm_tfa:
        add("error", T("Zwei-Faktor-Anmeldung aktiv für {0}", ", ".join(tfa_users) if tfa_users else "Realm pam"),
            T("Das Tool unterstützt keine Zwei-Faktor-Anmeldung – die Anmeldung wird abgelehnt. Eigenen Benutzer ohne 2FA in ALLOWED_USERS eintragen oder 2FA deaktivieren."))
    else:
        add("ok", T("Anmeldung möglich für {0}", ", ".join(sorted(ALLOWED_USERS))))

    #
    if any(os.path.exists(c) and os.path.exists(k) for c, k in TLS_CERT_CANDIDATES):
        add("ok", T("HTTPS-Zertifikat von Proxmox gefunden"))
    elif "--insecure-http" in sys.argv:
        add("warn", T("Kein HTTPS"), T("Gestartet mit --insecure-http – Passwörter werden unverschlüsselt übertragen."))
    else:
        add("error", T("Kein HTTPS-Zertifikat gefunden"), T("Erwartet unter /etc/pve/local/pve-ssl.pem bzw. pveproxy-ssl.pem."))
    if "--insecure-http" in sys.argv and any(os.path.exists(c) for c, _ in TLS_CERT_CANDIDATES):
        add("warn", T("HTTPS abgeschaltet"), T("Gestartet mit --insecure-http, obwohl ein Zertifikat vorhanden ist."))

    #
    if _which("pve-firewall"):
        _, fw = run_cmd(["pve-firewall", "status"], timeout=10)
        if "enabled" in fw and "disabled" not in fw:
            add("info", T("Proxmox-Firewall aktiv"), T("Port {0} muss unter Rechenzentrum/Knoten → Firewall freigegeben sein.", PORT))

    #
    if not _which("zpool") or not _which("zfs"):
        add("info", T("ZFS nicht installiert"), T("Der Reiter „ZFS & SMART“ zeigt dann nur SMART-Werte."))
    else:
        rc, pools = run_cmd(["zpool", "list", "-H", "-o", "name"], timeout=10)
        if rc == 0 and pools.strip():
            add("ok", T("ZFS-Pools gefunden: {0}", ", ".join(pools.split())))
        else:
            add("info", T("Keine ZFS-Pools vorhanden"), T("Pool-Status, Speicherplatz und Dataset-Snapshots bleiben leer."))

    #
    if not _which("smartctl"):
        add("warn", T("smartctl fehlt"), T("SMART-Werte nicht verfügbar. Installieren mit: apt install smartmontools"))
    else:
        _, ver = run_cmd(["smartctl", "--version"], timeout=10)
        m = re.search(r"smartctl (\d+)\.(\d+)", ver)
        if m and int(m.group(1)) < 7:
            add("warn", T("smartctl {0} ist zu alt", f"{m.group(1)}.{m.group(2)}"), T("Die SMART-Tabelle benötigt Version 7 oder neuer (JSON-Ausgabe)."))
        else:
            add("ok", T("smartctl vorhanden") + (f" ({m.group(1)}.{m.group(2)})" if m else ""))
        _, scan = run_cmd(["smartctl", "--scan"], timeout=15)
        raid = sorted({x for x in re.findall(r"-d\s+(megaraid|cciss|aacraid|areca|3ware|hpt)", scan)})
        if raid:
            add("warn", T("Laufwerke hinter RAID-Controller ({0})", ", ".join(raid)),
                T("Diese Laufwerke liefern ohne Sonderoptionen (-d …) keine SMART-Werte in der Tabelle."))
    rc, tran = run_cmd(["lsblk", "-dn", "-o", "NAME,TRAN,TYPE"], timeout=10)
    usb = [l.split()[0] for l in tran.splitlines() if rc == 0 and " usb " in f" {l} "]
    if usb:
        add("info", T("USB-Laufwerke: {0}", ", ".join(usb)), T("Je nach USB-Gehäuse liefern sie keine oder unvollständige SMART-Werte."))

    #
    if _which("sensors"):
        rc, out = run_cmd(["sensors", "-j"], timeout=10)
        if rc == 0 and out.strip() not in ("", "{}"):
            add("ok", T("lm-sensors liefert Temperaturwerte"))
        else:
            add("warn", T("lm-sensors liefert keine Werte"), T("Einmalig ausführen: sensors-detect --auto"))
    else:
        add("warn", T("lm-sensors fehlt"), T("Temperaturen und Lüfter nur eingeschränkt. Installieren mit: apt install lm-sensors && sensors-detect --auto"))

    #
    other = []
    for conf in sorted(glob.glob("/etc/pve/lxc/*.conf")):
        try:
            with open(conf, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if line.startswith("["):
                        break
                    if line.startswith("ostype:"):
                        ost = line.split(":", 1)[1].strip()
                        if ost not in ("debian", "ubuntu", "devuan"):
                            other.append(f"{os.path.basename(conf)[:-5]} ({ost})")
                        break
        except OSError:
            pass
    if other:
        add("info", T("LXC ohne apt: {0}", ", ".join(other)), T("Der Patch-Manager aktualisiert nur Debian-/Ubuntu-Container; diese melden einen Fehler."))

    #
    if not os.access(os.path.dirname(CACHE_FILE), os.W_OK):
        add("warn", T("Cache-Verzeichnis nicht beschreibbar"), T("{0} – die Snapshot-Liste wird dann bei jedem Aufruf neu eingelesen.", os.path.dirname(CACHE_FILE)))
    if not CARLITO_FONTS:
        add("info", T("Schrift Carlito fehlt"), T("Es wird eine Systemschrift verwendet. Optional: apt install fonts-crosextra-carlito"))
    return res

def run_self_check():
    with SELF_CHECK_LOCK:
        if SELF_CHECK["running"]:
            return
        SELF_CHECK["running"] = True
    try:
        results = collect_self_check()
    except Exception as e:
        LOG.exception("Selbstprüfung fehlgeschlagen")
        #
        results = [{"level": "warn", "title": T("Selbstprüfung abgebrochen"), "hint": str(e)}]
    with SELF_CHECK_LOCK:
        SELF_CHECK.update({"time": datetime.now().strftime("%d.%m.%Y %H:%M:%S"), "running": False, "results": results})
    for r in results:
        if r["level"] != "ok":
            log = {"error": LOG.error, "warn": LOG.warning}.get(r["level"], LOG.info)
            #
            log("Selbstprüfung: %s%s", tr_de(r["title"]), (" – " + tr_de(r["hint"])) if r["hint"] else "")
    LOG.info("Selbstprüfung abgeschlossen: %d Fehler, %d Warnungen, %d Hinweise",
             *[sum(1 for r in results if r["level"] == lv) for lv in ("error", "warn", "info")])

#
def render_self_check(csrf, tab):
    with SELF_CHECK_LOCK:
        running, results, when = SELF_CHECK["running"], list(SELF_CHECK["results"]), SELF_CHECK["time"]
    if running and not results:
        return '<div class="selfcheck sc-info"><div class="sc-sum">🔎 ⟦Selbstprüfung läuft...⟧</div></div>'
    counts = {lv: sum(1 for r in results if r["level"] == lv) for lv in ("error", "warn", "info", "ok")}
    #
    if counts["error"]:
        cls, head = "sc-error", "⛔ " + T("Selbstprüfung: {0} Fehler", counts['error'])
    elif counts["warn"]:
        cls, head = "sc-warn", "⚠️ " + T("Selbstprüfung: {0} Warnung(en)", counts['warn'])
    else:
        cls, head = "sc-ok", "✅ " + T("Selbstprüfung: alle Voraussetzungen erfüllt")
    extra = []
    if counts["error"] and counts["warn"]:
        extra.append(T("{0} Warnung(en)", counts['warn']))
    if counts["info"]:
        extra.append(T("{0} Hinweis(e)", counts['info']))
    if extra:
        head += " · " + " · ".join(extra)
    icon = {"error": "⛔", "warn": "⚠️", "info": "ℹ️", "ok": "✅"}
    order = {"error": 0, "warn": 1, "info": 2, "ok": 3}
    rows = ""
    for r in sorted(results, key=lambda x: order[x["level"]]):
        hint = f'<div class="sc-hint">{html.escape(r["hint"])}</div>' if r["hint"] else ""
        rows += f'<li class="sc-{r["level"]}"><span>{icon[r["level"]]}</span><div><strong>{html.escape(r["title"])}</strong>{hint}</div></li>'
    recheck = action_button(csrf, "sys", "selfcheck", "🔄 ⟦Erneut prüfen⟧", {"back": tab})
    open_attr = " open" if counts["error"] else ""
    return (f'<details class="selfcheck {cls}"{open_attr}><summary class="sc-sum">{head}</summary>'
            f'<ul class="sc-list">{rows}</ul>'
            f'<div class="sc-foot"><span>⟦Stand:⟧ {html.escape(when)}</span>{recheck}</div></details>')

#
def build_tls_context():
    for cert, key in TLS_CERT_CANDIDATES:
        if os.path.exists(cert) and os.path.exists(key):
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            ctx.load_cert_chain(cert, key)
            return ctx, cert
    return None, None

#
TRANSLATIONS = {
    #
    "Name": ("Name", "Nombre"),
    "Status": ("Status", "Estado"),
    "Dataset-Snapshot:": ("Dataset snapshot:", "Snapshot de dataset:"),
    #
    "Benutzername": ("Username", "Usuario"),
    "Passwort": ("Password", "Contraseña"),
    "Passwort eingeben": ("Enter password", "Introduce la contraseña"),
    "Anmelden": ("Log in", "Iniciar sesión"),
    "Abmelden": ("Log out", "Cerrar sesión"),
    "E-Mail schreiben": ("Send e-mail", "Enviar correo"),
    "Hilfe &amp; Infos": ("Help &amp; info", "Ayuda e información"),
    "Light-Modus": ("Light mode", "Modo claro"),
    "Dark-Modus": ("Dark mode", "Modo oscuro"),
    "VM &amp; LXC Snapshots": ("VM &amp; LXC snapshots", "Snapshots de VM y LXC"),
    "Hardware &amp; Steuerung": ("Hardware &amp; control", "Hardware y control"),
    "Arbeite...": ("Working...", "Trabajando..."),
    "Bitte warten...": ("Please wait...", "Espera, por favor..."),
    "Starte Aufgabe...": ("Starting task...", "Iniciando tarea..."),
    "Verbinde mit Proxmox-Host...": ("Connecting to Proxmox host...", "Conectando con el host Proxmox..."),
    "Hinweis": ("Note", "Aviso"),
    "Fehler": ("Error", "Error"),
    "Job konnte nicht gestartet werden.": ("The job could not be started.", "No se pudo iniciar la tarea."),
    "Verbindung zum Server fehlgeschlagen.": ("Connection to the server failed.", "Falló la conexión con el servidor."),
    "Nicht angemeldet.": ("Not logged in.", "No has iniciado sesión."),
    "Ungültiges Sicherheits-Token. Bitte Seite neu laden.": ("Invalid security token. Please reload the page.", "Token de seguridad no válido. Recarga la página."),
    "Zu viele Fehlversuche. Bitte in {0} Sekunden erneut versuchen.": ("Too many failed attempts. Please try again in {0} seconds.", "Demasiados intentos fallidos. Vuelve a intentarlo en {0} segundos."),
    "Anmeldung fehlgeschlagen. Benutzername oder Passwort ungültig.": ("Login failed. Invalid username or password.", "Error al iniciar sesión. Usuario o contraseña incorrectos."),
    "Du wurdest erfolgreich abgemeldet.": ("You have been logged out successfully.", "Has cerrado sesión correctamente."),
    "Stand:": ("As of:", "Estado a:"),
    "Keine Ausgabe.": ("No output.", "Sin salida."),
    "Rohausgabe anzeigen": ("Show raw output", "Mostrar salida sin procesar"),
    "Fehler: {0}": ("Error: {0}", "Error: {0}"),
    "Zeitüberschreitung nach {0} s: {1}": ("Timeout after {0} s: {1}", "Tiempo de espera agotado tras {0} s: {1}"),
    "Zeitüberschreitung nach {0} s in der VM": ("Timeout after {0} s inside the VM", "Tiempo de espera agotado tras {0} s en la VM"),
    "Unbekannt": ("Unknown", "Desconocido"),
    "unbekannt": ("unknown", "desconocido"),
    "Nie": ("Never", "Nunca"),
    "Noch nie geprüft": ("Never checked", "Nunca comprobado"),
    "Noch nie aktualisiert": ("Never refreshed", "Nunca actualizado"),
    "keine": ("none", "ninguno"),
    "von": ("of", "de"),
    "Typ": ("Type", "Tipo"),
    "Aktion": ("Action", "Acción"),
    "Löschen": ("Delete", "Eliminar"),
    "Erstellen": ("Create", "Crear"),
    "Starten": ("Start", "Iniciar"),
    "Neustart": ("Reboot", "Reiniciar"),
    "Herunterfahren": ("Shut down", "Apagar"),
    "Hart stoppen": ("Hard stop", "Detención forzada"),
    "Stopp erzwingen": ("Force stop", "Forzar detención"),
    "Container": ("Container", "Contenedor"),
    "Steuerung": ("Control", "Control"),
    "Sprache:": ("Language:", "Idioma:"),
    #
    "Marke:": ("Trademark:", "Marca:"),
    "Unabhängiges Community-Projekt – nicht verbunden mit, unterstützt oder gesponsert von der Proxmox Server Solutions GmbH. Proxmox® ist eine eingetragene Marke der Proxmox Server Solutions GmbH und wird hier nur verwendet, um die Kompatibilität zu beschreiben.":
        ("Independent community project – not affiliated with, endorsed or sponsored by Proxmox Server Solutions GmbH. Proxmox® is a registered trademark of Proxmox Server Solutions GmbH and is used here only to describe compatibility.",
         "Proyecto comunitario independiente, sin relación con Proxmox Server Solutions GmbH ni respaldado o patrocinado por ella. Proxmox® es una marca registrada de Proxmox Server Solutions GmbH y aquí solo se usa para describir la compatibilidad."),
    "Über die Flaggen oben rechts wechselst du zwischen Deutsch, Englisch und Spanisch. Die Auswahl wird in einem Cookie im Browser gespeichert.":
        ("Use the flags at the top right to switch between German, English and Spanish. Your choice is stored in a browser cookie.",
         "Con las banderas de arriba a la derecha cambias entre alemán, inglés y español. La elección se guarda en una cookie del navegador."),

    #
    #
    "Hilfe: Light Suite 4 Proxmox VE &amp; JSON-Cache": ("Help: Light Suite 4 Proxmox VE &amp; JSON cache", "Ayuda: Light Suite 4 Proxmox VE y caché JSON"),
    "Sofortige Ladezeiten durch JSON-Cache:": ("Instant loading thanks to the JSON cache:", "Carga instantánea gracias a la caché JSON:"),
    "Damit du beim Wechseln der Reiter nicht warten musst, speichert die Oberfläche Snapshot-Listen und Update-Berichte in einer dauerhaften JSON-Datei (<code>/var/tmp/light_suite_cache.json</code>) und lädt sie in Millisekunden.":
        ("So you don't have to wait when switching tabs, the interface stores snapshot lists and update reports in a persistent JSON file (<code>/var/tmp/light_suite_cache.json</code>) and loads them in milliseconds.",
         "Para que no tengas que esperar al cambiar de pestaña, la interfaz guarda las listas de snapshots y los informes de actualizaciones en un archivo JSON persistente (<code>/var/tmp/light_suite_cache.json</code>) y los carga en milisegundos."),
    "1. Reiter „ZFS &amp; SMART“:": ("1. “ZFS &amp; SMART” tab:", "1. Pestaña «ZFS &amp; SMART»:"),
    "Überwacht ZFS-Pools, Speicherplatz, SMART-Werte und verwaltet Snapshots für Daten-Datasets (z. B. <code>hdd08-pool/proxmox-daten</code>). Disks von VMs und Containern, Pool-Wurzeln und Proxmox-Speicherbereiche werden hier bewusst nicht angeboten – diese bitte im Reiter „VM &amp; LXC Snapshots“ sichern. Ist der Host auf ZFS installiert, gibt es zusätzlich den Eintrag „Proxmox-System vor Upgrade“. Zurückspringen geht nur über die Konsole (<code>zfs rollback</code>) bzw. ein Rettungssystem.":
        ("Monitors ZFS pools, storage space and SMART values and manages snapshots for data datasets (e.g. <code>hdd08-pool/proxmox-daten</code>). Disks of VMs and containers, pool roots and Proxmox storage areas are deliberately not offered here – please back these up in the “VM &amp; LXC snapshots” tab. If the host is installed on ZFS, there is also the entry “Proxmox system before upgrade”. Rolling back is only possible from the console (<code>zfs rollback</code>) or a rescue system.",
         "Supervisa los pools ZFS, el espacio de almacenamiento y los valores SMART, y gestiona snapshots de datasets de datos (p. ej. <code>hdd08-pool/proxmox-daten</code>). Los discos de VMs y contenedores, las raíces de los pools y las áreas de almacenamiento de Proxmox no se ofrecen aquí a propósito: guárdalos en la pestaña «Snapshots de VM y LXC». Si el host está instalado sobre ZFS, aparece además la entrada «Sistema Proxmox antes de actualizar». Volver atrás solo es posible desde la consola (<code>zfs rollback</code>) o un sistema de rescate."),
    "2. Reiter „Patch-Manager“:": ("2. “Patch-Manager” tab:", "2. Pestaña «Patch-Manager»:"),
    "Sucht im Hintergrund mit Live-Fortschrittsanzeige nach Updates für den Proxmox-Host, alle laufenden Linux-LXCs und laufende Linux-VMs. LXCs können direkt aktualisiert werden; bei VMs werden Updates nur angezeigt (benötigt den QEMU Guest Agent in der VM) und müssen in der VM installiert werden.":
        ("Searches in the background, with live progress, for updates for the Proxmox host, all running Linux LXCs and running Linux VMs. LXCs can be updated directly; for VMs, updates are only displayed (requires the QEMU Guest Agent in the VM) and must be installed inside the VM.",
         "Busca en segundo plano, con progreso en directo, actualizaciones para el host Proxmox, todos los LXC Linux en ejecución y las VMs Linux en ejecución. Los LXC se pueden actualizar directamente; en las VMs las actualizaciones solo se muestran (requiere el QEMU Guest Agent en la VM) y deben instalarse dentro de la VM."),
    "3. Reiter „VM &amp; LXC Snapshots“:": ("3. “VM &amp; LXC snapshots” tab:", "3. Pestaña «Snapshots de VM y LXC»:"),
    "Zeigt alle Snapshots sofort aus dem JSON-Cache an. Über <em>„Cache aktualisieren“</em> oder nach dem Erstellen/Löschen eines Snapshots wird der Cache automatisch erneuert.<br> <em>„Zurückspielen“</em> setzt den Gast auf den neuesten Snapshot zurück (Rückfrage, Fortschritt oben). Ein laufender Gast wird dafür sofort gestoppt, alle Änderungen seit dem Snapshot gehen verloren. Ältere Snapshots lassen sich auf ZFS nicht direkt zurückspielen – dafür müssten zuerst die neueren gelöscht werden.":
        ("Shows all snapshots instantly from the JSON cache. The cache is renewed via <em>“Refresh cache”</em> or automatically after creating/deleting a snapshot.<br> <em>“Roll back”</em> resets the guest to its newest snapshot (with confirmation, progress at the top). A running guest is stopped immediately for this; all changes since the snapshot are lost. On ZFS, older snapshots cannot be rolled back directly – the newer ones would have to be deleted first.",
         "Muestra todos los snapshots al instante desde la caché JSON. La caché se renueva con <em>«Actualizar caché»</em> o automáticamente tras crear/eliminar un snapshot.<br> <em>«Restaurar»</em> devuelve el invitado a su snapshot más reciente (con confirmación, progreso arriba). Un invitado en ejecución se detiene de inmediato y se pierden todos los cambios desde el snapshot. En ZFS los snapshots más antiguos no se pueden restaurar directamente: antes habría que eliminar los más recientes."),
    "4. Reiter „Hardware &amp; Steuerung“:": ("4. “Hardware &amp; control” tab:", "4. Pestaña «Hardware y control»:"),
    "Starten, Neustarten und Herunterfahren von VMs und LXCs sowie Temperaturen, Auslastung und Top-Prozesse.":
        ("Start, reboot and shut down VMs and LXCs, plus temperatures, load and top processes.",
         "Iniciar, reiniciar y apagar VMs y LXC, además de temperaturas, carga y procesos principales."),
    "Sicherheit:": ("Security:", "Seguridad:"),
    "Anmeldung über die Proxmox-API (nur freigegebene Benutzer), Verbindung per HTTPS mit dem Proxmox-Zertifikat, alle Aktionen per POST mit CSRF-Schutz. Nach 5 Fehlversuchen wird die IP für 5 Minuten gesperrt.":
        ("Login via the Proxmox API (approved users only), HTTPS connection using the Proxmox certificate, all actions via POST with CSRF protection. After 5 failed attempts the IP is blocked for 5 minutes.",
         "Inicio de sesión mediante la API de Proxmox (solo usuarios autorizados), conexión HTTPS con el certificado de Proxmox y todas las acciones por POST con protección CSRF. Tras 5 intentos fallidos, la IP se bloquea durante 5 minutos."),

    #
    "Pool-Status": ("Pool status", "Estado del pool"),
    "Speicherplatz": ("Storage space", "Espacio"),
    "SMART-Werte": ("SMART values", "Valores SMART"),
    "Speicherplatz (ZFS-Pools)": ("Storage space (ZFS pools)", "Espacio (pools ZFS)"),
    "SMART-Gesundheitswerte": ("SMART health values", "Valores de salud SMART"),
    "Scrub starten": ("Start scrub", "Iniciar scrub"),
    "Scrub für alle ZFS-Pools starten? Das erzeugt je nach Poolgröße mehrere Stunden hohe Festplattenlast.":
        ("Start a scrub for all ZFS pools? Depending on pool size this causes high disk load for several hours.",
         "¿Iniciar un scrub en todos los pools ZFS? Según el tamaño del pool, esto genera una carga de disco elevada durante varias horas."),
    "Scrub für '{0}' erfolgreich gestartet.": ("Scrub for '{0}' started successfully.", "Scrub de '{0}' iniciado correctamente."),
    "Hinweis zu '{0}': {1}": ("Note on '{0}': {1}", "Aviso sobre '{0}': {1}"),
    "ZFS Scrub (Selbstheilung)": ("ZFS scrub (self-healing)", "Scrub de ZFS (autorreparación)"),
    "Keine ZFS-Pools gefunden.": ("No ZFS pools found.", "No se encontraron pools ZFS."),
    "Daten-Datasets": ("Data datasets", "Datasets de datos"),
    "Proxmox-System": ("Proxmox system", "Sistema Proxmox"),
    "Proxmox-System vor Upgrade": ("Proxmox system before upgrade", "Sistema Proxmox antes de actualizar"),
    "Keine Daten-Datasets vorhanden": ("No data datasets available", "No hay datasets de datos"),
    "Keine manuellen ZFS-Snapshots vorhanden": ("No manual ZFS snapshots available", "No hay snapshots ZFS manuales"),
    "{0} Gast-Disks, Pool-Wurzeln und Proxmox-Speicherbereiche sind ausgeblendet. VMs und Container bitte im Reiter <a href=\"/?tab=snap\" style=\"color:var(--accent)\">„VM &amp; LXC Snapshots“</a> sichern – dort werden Konfiguration und Disks gemeinsam und für Proxmox sichtbar gesichert.":
        ("{0} guest disks, pool roots and Proxmox storage areas are hidden. Please back up VMs and containers in the <a href=\"/?tab=snap\" style=\"color:var(--accent)\">“VM &amp; LXC snapshots”</a> tab – there, configuration and disks are saved together and visible to Proxmox.",
         "{0} discos de invitados, raíces de pools y áreas de almacenamiento de Proxmox están ocultos. Guarda las VMs y los contenedores en la pestaña <a href=\"/?tab=snap\" style=\"color:var(--accent)\">«Snapshots de VM y LXC»</a>: allí la configuración y los discos se guardan juntos y Proxmox los ve."),
    "Name (optional)": ("Name (optional)", "Nombre (opcional)"),
    "Snapshot löschen:": ("Delete snapshot:", "Eliminar snapshot:"),
    "Manuellen ZFS-Snapshot wirklich löschen?": ("Really delete this manual ZFS snapshot?", "¿Eliminar de verdad este snapshot ZFS manual?"),
    "Snapshot abgebrochen": ("Snapshot cancelled", "Snapshot cancelado"),
    "Dieses Dataset kann hier nicht gesichert werden. VMs und Container bitte im Reiter „VM & LXC Snapshots“ sichern.":
        ("This dataset cannot be backed up here. Please back up VMs and containers in the “VM & LXC snapshots” tab.",
         "Este dataset no se puede guardar aquí. Guarda las VMs y los contenedores en la pestaña «Snapshots de VM y LXC»."),
    "ZFS-Snapshot erstellt: {0}": ("ZFS snapshot created: {0}", "Snapshot ZFS creado: {0}"),
    "ZFS-Snapshot fehlgeschlagen": ("ZFS snapshot failed", "Error en el snapshot ZFS"),
    "Erfolgreich erstellt:\n{0}": ("Created successfully:\n{0}", "Creado correctamente:\n{0}"),
    "ZFS-Snapshot gelöscht: {0}": ("ZFS snapshot deleted: {0}", "Snapshot ZFS eliminado: {0}"),
    "Erfolgreich gelöscht:\n{0}": ("Deleted successfully:\n{0}", "Eliminado correctamente:\n{0}"),
    "Löschen fehlgeschlagen": ("Delete failed", "Error al eliminar"),
    "Löschen abgebrochen": ("Delete cancelled", "Eliminación cancelada"),
    "Ungültiger oder geschützter Snapshot.": ("Invalid or protected snapshot.", "Snapshot no válido o protegido."),
    "Größe": ("Size", "Tamaño"),
    "Belegt": ("Used", "Usado"),
    "Frei": ("Free", "Libre"),
    "Füllstand": ("Usage", "Ocupación"),
    "Fragmentierung": ("Fragmentation", "Fragmentación"),
    "Zustand": ("Health", "Estado"),
    "Füllstand: grün &lt; 80 % · orange ab 80 % · rot ab 90 %. ZFS sollte nicht über 80 % gefüllt werden.":
        ("Usage: green &lt; 80 % · orange from 80 % · red from 90 %. ZFS should not be filled above 80 %.",
         "Ocupación: verde &lt; 80 % · naranja desde 80 % · rojo desde 90 %. ZFS no debería llenarse por encima del 80 %."),
    "Keine Datasets gefunden.": ("No datasets found.", "No se encontraron datasets."),
    "Verfügbar": ("Available", "Disponible"),
    "Referenziert": ("Referenced", "Referenciado"),
    "Einhängepunkt": ("Mount point", "Punto de montaje"),
    "Belegt = inkl. Unter-Datasets und Snapshots · Referenziert = Daten, die nur dieses Dataset sieht. Den vollen Namen zeigt der Tooltip.":
        ("Used = including child datasets and snapshots · Referenced = data only this dataset sees. Hover for the full name.",
         "Usado = incluye sub-datasets y snapshots · Referenciado = datos que solo ve este dataset. El nombre completo aparece en la información emergente."),
    "SMART-Fehler: {0}": ("SMART error: {0}", "Error SMART: {0}"),
    "Keine physischen Laufwerke gefunden.": ("No physical drives found.", "No se encontraron unidades físicas."),
    "Keine SMART-Details verfügbar.": ("No SMART details available.", "No hay detalles SMART disponibles."),
    "FEHLER": ("FAILED", "ERROR"),
    "{0} % verbraucht": ("{0} % used", "{0} % consumido"),
    "{0} % Rest": ("{0} % left", "{0} % restante"),
    "Gerät": ("Device", "Dispositivo"),
    "Art": ("Type", "Tipo"),
    "Modell": ("Model", "Modelo"),
    "Seriennummer": ("Serial number", "Número de serie"),
    "Temperatur": ("Temperature", "Temperatura"),
    "Betriebsstunden": ("Power-on hours", "Horas de funcionamiento"),
    "Verschleiß": ("Wear", "Desgaste"),
    "Defekte Sektoren": ("Bad sectors", "Sectores defectuosos"),
    "Temperatur: orange ab 50 °C, rot ab 60 °C · Defekte Sektoren = neu zugewiesene Sektoren (HDD/SSD) bzw. Medienfehler (NVMe); alles über 0 beobachten.":
        ("Temperature: orange from 50 °C, red from 60 °C · Bad sectors = reallocated sectors (HDD/SSD) or media errors (NVMe); keep an eye on anything above 0.",
         "Temperatura: naranja desde 50 °C, rojo desde 60 °C · Sectores defectuosos = sectores reasignados (HDD/SSD) o errores de medio (NVMe); vigila cualquier valor mayor que 0."),

    #
    "Nach Updates suchen (Host + LXCs + VMs)": ("Check for updates (host + LXCs + VMs)", "Buscar actualizaciones (host + LXC + VMs)"),
    "LXCs mit Snapshot aktualisieren": ("Update LXCs with snapshot", "Actualizar LXC con snapshot"),
    "LXCs direkt aktualisieren": ("Update LXCs directly", "Actualizar LXC directamente"),
    "Nur LXCs mit anstehenden Updates werden aktualisiert – vorher wird für genau diese ein Snapshot erstellt. Container ohne Updates bleiben unberührt. Fortfahren?":
        ("Only LXCs with pending updates will be updated – a snapshot is taken of exactly these first. Containers without updates remain untouched. Continue?",
         "Solo se actualizan los LXC con actualizaciones pendientes; antes se crea un snapshot justo de esos. Los contenedores sin actualizaciones no se tocan. ¿Continuar?"),
    "Alle laufenden LXCs direkt ohne Snapshot aktualisieren?": ("Update all running LXCs directly without a snapshot?", "¿Actualizar todos los LXC en ejecución directamente, sin snapshot?"),
    "Letzter Prüfstand (JSON-Cache):": ("Last check (JSON cache):", "Última comprobación (caché JSON):"),
    "Hinweis: Host &amp; Windows-VMs werden aus Sicherheitsgründen nicht automatisch neu gestartet.":
        ("Note: for safety reasons the host and Windows VMs are not rebooted automatically.",
         "Aviso: por seguridad, el host y las VMs Windows no se reinician automáticamente."),
    "Linux-VMs (Debian/Ubuntu) werden über den QEMU Guest Agent nur geprüft – Updates bitte in der VM selbst installieren.":
        ("Linux VMs (Debian/Ubuntu) are only checked via the QEMU Guest Agent – please install updates inside the VM itself.",
         "Las VMs Linux (Debian/Ubuntu) solo se comprueban mediante el QEMU Guest Agent; instala las actualizaciones dentro de la propia VM."),
    "Update-Bericht": ("Update report", "Informe de actualizaciones"),
    "Noch kein Update-Bericht im Cache. Klicke oben auf 'Nach Updates suchen'.":
        ("No update report in the cache yet. Click 'Check for updates' above.",
         "Todavía no hay informe de actualizaciones en la caché. Pulsa arriba en 'Buscar actualizaciones'."),
    "Suche nach Updates...": ("Checking for updates...", "Buscando actualizaciones..."),
    "Prüfe Proxmox Host (apt-get update)...": ("Checking Proxmox host (apt-get update)...", "Comprobando el host Proxmox (apt-get update)..."),
    "Prüfe LXC {0} ({1}) [{2}/{3}]...": ("Checking LXC {0} ({1}) [{2}/{3}]...", "Comprobando LXC {0} ({1}) [{2}/{3}]..."),
    "Prüfe VM {0} ({1}) [{2}/{3}]...": ("Checking VM {0} ({1}) [{2}/{3}]...", "Comprobando VM {0} ({1}) [{2}/{3}]..."),
    "Update-Prüfung abgeschlossen": ("Update check finished", "Comprobación de actualizaciones terminada"),
    "Fertig!": ("Done.", "Listo."),
    "Offene Pakete: {0} | Reboot nötig: {1}": ("Pending packages: {0} | Reboot required: {1}", "Paquetes pendientes: {0} | Reinicio necesario: {1}"),
    "Offene Pakete: {0} | Reboot nötig: {1} | nur Anzeige – Installation in der VM":
        ("Pending packages: {0} | Reboot required: {1} | display only – install inside the VM",
         "Paquetes pendientes: {0} | Reinicio necesario: {1} | solo informativo – instalar dentro de la VM"),
    "JA (Neustart nötig!)": ("YES (reboot required)", "SÍ (reinicio necesario)"),
    "JA (Neustart erforderlich!)": ("YES (reboot required)", "SÍ (reinicio necesario)"),
    "Nein": ("No", "No"),
    "apt-get update fehlgeschlagen: {0}": ("apt-get update failed: {0}", "apt-get update falló: {0}"),
    "Status: gestoppt (übersprungen)": ("Status: stopped (skipped)", "Estado: detenido (omitido)"),
    "Windows-VM (übersprungen – Updates über Windows Update)": ("Windows VM (skipped – updates via Windows Update)", "VM Windows (omitida – actualizaciones vía Windows Update)"),
    "Betriebssystem '{0}' (übersprungen – nur Linux-VMs werden geprüft)": ("Operating system '{0}' (skipped – only Linux VMs are checked)", "Sistema operativo '{0}' (omitido – solo se comprueban VMs Linux)"),
    "QEMU Guest Agent in den VM-Optionen nicht aktiviert (übersprungen)": ("QEMU Guest Agent not enabled in the VM options (skipped)", "QEMU Guest Agent no activado en las opciones de la VM (omitida)"),
    "QEMU Guest Agent antwortet nicht – in der VM installieren/starten: apt install qemu-guest-agent (übersprungen)":
        ("QEMU Guest Agent not responding – install/start it in the VM: apt install qemu-guest-agent (skipped)",
         "El QEMU Guest Agent no responde – instálalo/inícialo en la VM: apt install qemu-guest-agent (omitida)"),
    "Kein apt gefunden (übersprungen – nur Debian/Ubuntu werden geprüft)": ("No apt found (skipped – only Debian/Ubuntu are checked)", "No se encontró apt (omitida – solo se comprueban Debian/Ubuntu)"),
    "Aktualisiere LXC-Container...": ("Updating LXC containers...", "Actualizando contenedores LXC..."),
    "Initialisiere...": ("Initialising...", "Inicializando..."),
    "LXC {0} ({1}): Gestoppt, übersprungen.": ("LXC {0} ({1}): stopped, skipped.", "LXC {0} ({1}): detenido, omitido."),
    "Prüfe Updates in LXC {0} ({1}) [{2}/{3}]...": ("Checking updates in LXC {0} ({1}) [{2}/{3}]...", "Comprobando actualizaciones en LXC {0} ({1}) [{2}/{3}]..."),
    "LXC {0} ({1}): Update-Prüfung fehlgeschlagen, übersprungen.": ("LXC {0} ({1}): update check failed, skipped.", "LXC {0} ({1}): falló la comprobación de actualizaciones, omitido."),
    "LXC {0} ({1}): Keine Updates – übersprungen (kein Snapshot).": ("LXC {0} ({1}): no updates – skipped (no snapshot).", "LXC {0} ({1}): sin actualizaciones – omitido (sin snapshot)."),
    "LXC {0} ({1}): {2} Paket(e) werden aktualisiert.": ("LXC {0} ({1}): {2} package(s) will be updated.", "LXC {0} ({1}): se actualizarán {2} paquete(s)."),
    "Erstelle Snapshot für LXC {0} ({1}) [{2}/{3}]...": ("Creating snapshot for LXC {0} ({1}) [{2}/{3}]...", "Creando snapshot de LXC {0} ({1}) [{2}/{3}]..."),
    "LXC {0} ({1}): Update übersprungen, da kein Snapshot erstellt werden konnte.": ("LXC {0} ({1}): update skipped because no snapshot could be created.", "LXC {0} ({1}): actualización omitida porque no se pudo crear el snapshot."),
    "Installiere Updates in LXC {0} ({1}) [{2}/{3}]...": ("Installing updates in LXC {0} ({1}) [{2}/{3}]...", "Instalando actualizaciones en LXC {0} ({1}) [{2}/{3}]..."),
    "LXC {0} ({1}) Update erfolgreich": ("LXC {0} ({1}) update successful", "LXC {0} ({1}) actualización correcta"),
    "LXC {0} ({1}) Update mit Fehlern": ("LXC {0} ({1}) update with errors", "LXC {0} ({1}) actualización con errores"),
    "Keine laufenden LXC-Container gefunden.": ("No running LXC containers found.", "No se encontraron contenedores LXC en ejecución."),
    "LXC-Updates abgeschlossen": ("LXC updates finished", "Actualizaciones de LXC terminadas"),
    "Unbekannter Job-Typ.": ("Unknown job type.", "Tipo de tarea desconocido."),
    "Ein Job läuft bereits.": ("A job is already running.", "Ya hay una tarea en curso."),
    "Starte...": ("Starting...", "Iniciando..."),
    "Job abgebrochen": ("Job aborted", "Tarea interrumpida"),

    #
    "Massen-Snapshot (alle VMs &amp; LXCs):": ("Bulk snapshot (all VMs &amp; LXCs):", "Snapshot masivo (todas las VMs y LXC):"),
    "Optionaler Grund (z.B. Patchday)": ("Optional reason (e.g. patchday)", "Motivo opcional (p. ej. parches)"),
    "Für ALLE VMs und LXCs gleichzeitig einen Snapshot erstellen?": ("Create a snapshot for ALL VMs and LXCs at once?", "¿Crear un snapshot de TODAS las VMs y LXC a la vez?"),
    "Alle Instanzen jetzt sichern": ("Back up all instances now", "Guardar todas las instancias ahora"),
    "Cache aktualisieren": ("Refresh cache", "Actualizar caché"),
    "Cache-Stand:": ("Cache as of:", "Estado de la caché:"),
    "(Sofortanzeige ohne Wartezeit)": ("(instant display, no waiting)", "(visualización inmediata, sin espera)"),
    "Vorhandene VM- &amp; LXC-Snapshots": ("Existing VM &amp; LXC snapshots", "Snapshots de VM y LXC existentes"),
    "Instanz": ("Instance", "Instancia"),
    "Snapshot-Name": ("Snapshot name", "Nombre del snapshot"),
    "Details / Datum": ("Details / date", "Detalles / fecha"),
    "Einzelne Instanz sichern": ("Back up a single instance", "Guardar una instancia"),
    "Snapshot erstellen": ("Create snapshot", "Crear snapshot"),
    "Aktuell keine VM- oder LXC-Snapshots im Cache vorhanden.": ("No VM or LXC snapshots in the cache at the moment.", "Actualmente no hay snapshots de VM ni LXC en la caché."),
    "(inkl. RAM)": ("(incl. RAM)", "(incl. RAM)"),
    "Snapshot {0} wirklich löschen?": ("Really delete snapshot {0}?", "¿Eliminar de verdad el snapshot {0}?"),
    "Zurückspielen": ("Roll back", "Restaurar"),
    "danach starten": ("start afterwards", "iniciar después"),
    "Gast nach dem Rollback automatisch starten": ("Start the guest automatically after the rollback", "Iniciar el invitado automáticamente tras la restauración"),
    "Rollback nur auf neuesten Snapshot": ("Rollback to newest snapshot only", "Restaurar solo al snapshot más reciente"),
    "Auf ZFS kann nur auf den neuesten Snapshot zurückgespielt werden. Für diesen Stand müssten die neueren Snapshots vorher gelöscht werden.":
        ("On ZFS you can only roll back to the newest snapshot. To return to this state, the newer snapshots would have to be deleted first.",
         "En ZFS solo se puede restaurar el snapshot más reciente. Para volver a este estado habría que eliminar antes los snapshots más nuevos."),
    "{0} {1} ({2}) auf Snapshot '{3}' zurücksetzen?\n\nAlle Änderungen seit {4} gehen unwiderruflich verloren.\nEin laufender Gast wird dafür sofort gestoppt (kein sauberes Herunterfahren).":
        ("Roll back {0} {1} ({2}) to snapshot '{3}'?\n\nAll changes since {4} will be lost permanently.\nA running guest will be stopped immediately (no clean shutdown).",
         "¿Restaurar {0} {1} ({2}) al snapshot '{3}'?\n\nTodos los cambios desde {4} se perderán de forma irreversible.\nUn invitado en ejecución se detendrá de inmediato (sin apagado ordenado)."),
    "Cache aktualisiert": ("Cache refreshed", "Caché actualizada"),
    "Snapshot-Liste frisch eingelesen und im JSON-Cache gespeichert.": ("Snapshot list re-read and saved in the JSON cache.", "Lista de snapshots leída de nuevo y guardada en la caché JSON."),
    "Unbekannte VM bzw. unbekannter Container.": ("Unknown VM or container.", "VM o contenedor desconocido."),
    "Snapshot erstellt": ("Snapshot created", "Snapshot creado"),
    "Snapshot fehlgeschlagen": ("Snapshot failed", "Error en el snapshot"),
    "Snapshot '{0}' für {1} {2} erstellt.": ("Snapshot '{0}' created for {1} {2}.", "Snapshot '{0}' creado para {1} {2}."),
    "Unbekannter Gast oder Snapshot.": ("Unknown guest or snapshot.", "Invitado o snapshot desconocido."),
    "Snapshot gelöscht": ("Snapshot deleted", "Snapshot eliminado"),
    "Snapshot '{0}' von {1} {2} gelöscht.": ("Snapshot '{0}' of {1} {2} deleted.", "Snapshot '{0}' de {1} {2} eliminado."),
    "Rollback abgebrochen": ("Rollback cancelled", "Restauración cancelada"),
    "Zurückspielen ist nur auf den neuesten Snapshot möglich. Neuere Snapshots müssten vorher gelöscht werden.":
        ("Rolling back is only possible to the newest snapshot. Newer snapshots would have to be deleted first.",
         "Solo se puede restaurar el snapshot más reciente. Antes habría que eliminar los snapshots más nuevos."),
    "Abgebrochen": ("Cancelled", "Cancelado"),
    "Abgebrochen.": ("Aborted.", "Interrumpido."),
    "Ein anderer Job läuft gerade. Bitte warten, bis er fertig ist.": ("Another job is currently running. Please wait until it has finished.", "Hay otra tarea en curso. Espera a que termine."),
    "Rollback gestartet": ("Rollback started", "Restauración iniciada"),
    "{0} {1} ({2}) wird auf '{3}' zurückgesetzt – Fortschritt siehe oben.": ("{0} {1} ({2}) is being rolled back to '{3}' – see progress above.", "{0} {1} ({2}) se está restaurando a '{3}' – progreso arriba."),
    "Rollback: {0} {1} ({2}) auf '{3}'": ("Rollback: {0} {1} ({2}) to '{3}'", "Restauración: {0} {1} ({2}) a '{3}'"),
    "Prüfe Status...": ("Checking status...", "Comprobando estado..."),
    "Status vorher: {0}": ("Status before: {0}", "Estado anterior: {0}"),
    "Spiele Snapshot zurück (laufender Gast wird dafür gestoppt)...": ("Rolling back snapshot (a running guest is stopped for this)...", "Restaurando snapshot (un invitado en ejecución se detiene para ello)..."),
    "Rollback fehlgeschlagen: {0}": ("Rollback failed: {0}", "Error en la restauración: {0}"),
    "Rollback erfolgreich.": ("Rollback successful.", "Restauración correcta."),
    "fehlgeschlagen": ("failed", "fallido"),
    "abgeschlossen": ("finished", "terminado"),
    "Gast läuft bereits (Snapshot enthielt den RAM-Zustand).": ("Guest is already running (snapshot included the RAM state).", "El invitado ya está en ejecución (el snapshot incluía el estado de la RAM)."),
    "Starte Gast...": ("Starting guest...", "Iniciando invitado..."),
    "Gast gestartet.": ("Guest started.", "Invitado iniciado."),
    "Start fehlgeschlagen: {0}": ("Start failed: {0}", "Error al iniciar: {0}"),
    "Status jetzt: {0} (Start nicht gewünscht).": ("Status now: {0} (start not requested).", "Estado actual: {0} (no se pidió iniciar)."),
    "Aktualisiere JSON-Cache...": ("Updating JSON cache...", "Actualizando caché JSON..."),
    "Massen-Snapshot...": ("Bulk snapshot...", "Snapshot masivo..."),
    "Massen-Snapshot '{0}'...": ("Bulk snapshot '{0}'...", "Snapshot masivo '{0}'..."),
    "Massen-Snapshot '{0}' abgeschlossen": ("Bulk snapshot '{0}' finished", "Snapshot masivo '{0}' terminado"),
    "Sichere {0} {1} ({2}) [{3}/{4}]...": ("Backing up {0} {1} ({2}) [{3}/{4}]...", "Guardando {0} {1} ({2}) [{3}/{4}]..."),

    #
    "Schnellsteuerung: VMs &amp; LXC-Container": ("Quick control: VMs &amp; LXC containers", "Control rápido: VMs y contenedores LXC"),
    "Hardware-, Temperatur- &amp; Systemwerte": ("Hardware, temperature &amp; system values", "Valores de hardware, temperatura y sistema"),
    "Werte aktualisieren": ("Refresh values", "Actualizar valores"),
    "{0} wirklich neu starten?": ("Really reboot {0}?", "¿Reiniciar de verdad {0}?"),
    "{0} sauber herunterfahren?": ("Shut down {0} cleanly?", "¿Apagar {0} de forma ordenada?"),
    "{0} HART stoppen (wie Stecker ziehen)? Ungespeicherte Daten gehen verloren.": ("HARD stop {0} (like pulling the plug)? Unsaved data will be lost.", "¿Detener {0} a la FUERZA (como desenchufarlo)? Se perderán los datos no guardados."),
    "Steuerbefehl": ("Control command", "Orden de control"),
    "{0} für {1} {2} ({3}) gestartet – Fortschritt siehe oben.": ("{0} for {1} {2} ({3}) started – see progress above.", "{0} para {1} {2} ({3}) iniciado – progreso arriba."),
    "Befehl {0} an {1} {2} ({3}) gesendet.": ("Command {0} sent to {1} {2} ({3}).", "Orden {0} enviada a {1} {2} ({3})."),
    "Unbekannte Aktion": ("Unknown action", "Acción desconocida"),
    "Die Aktion wurde nicht ausgeführt.": ("The action was not carried out.", "La acción no se ha ejecutado."),
    "Warte auf {0} {1} ({2}) – noch max. {3} s...": ("Waiting for {0} {1} ({2}) – max. {3} s left...", "Esperando a {0} {1} ({2}) – máx. {3} s restantes..."),
    "Hart gestoppt.": ("Hard stopped.", "Detenido a la fuerza."),
    "Prüfe QEMU Guest Agent...": ("Checking QEMU Guest Agent...", "Comprobando QEMU Guest Agent..."),
    "Guest Agent antwortet – Befehl wird über den Agent gesendet.": ("Guest Agent responds – command is sent via the agent.", "El Guest Agent responde – la orden se envía a través del agente."),
    "Guest Agent ist aktiviert, antwortet aber nicht – sende stattdessen ACPI-Signal.": ("Guest Agent is enabled but not responding – sending an ACPI signal instead.", "El Guest Agent está activado pero no responde – se envía una señal ACPI en su lugar."),
    "ACPI-Signal fehlgeschlagen: {0}": ("ACPI signal failed: {0}", "Falló la señal ACPI: {0}"),
    "Neustart läuft...": ("Rebooting...", "Reiniciando..."),
    "Neustart erfolgreich.": ("Reboot successful.", "Reinicio correcto."),
    "Neustart fehlgeschlagen: {0}": ("Reboot failed: {0}", "Error al reiniciar: {0}"),
    "Fahre herunter...": ("Shutting down...", "Apagando..."),
    "Herunterfahren meldet: {0}": ("Shutdown reports: {0}", "El apagado informa: {0}"),
    "Nach {0} s noch nicht aus – stoppe hart.": ("Still not off after {0} s – hard stopping.", "Sigue encendido tras {0} s – deteniendo a la fuerza."),
    "Hartes Stoppen fehlgeschlagen: {0}": ("Hard stop failed: {0}", "Falló la detención forzada: {0}"),
    "Gast reagiert nicht und läuft noch (keine Reaktion auf das Signal innerhalb von {0} s).\nMögliche Ursachen: Betriebssystem hängt, ACPI-Abschaltung im Gast deaktiviert oder Windows-Dialog offen.\nLösung: im Reiter 'Hardware & Steuerung' auf 'Stopp erzwingen' klicken.":
        ("Guest is not responding and still running (no reaction to the signal within {0} s).\nPossible causes: operating system hangs, ACPI shutdown disabled in the guest or a Windows dialog is open.\nSolution: click 'Force stop' in the 'Hardware & control' tab.",
         "El invitado no responde y sigue en ejecución (sin reacción a la señal en {0} s).\nPosibles causas: el sistema operativo está colgado, el apagado ACPI está desactivado en el invitado o hay un diálogo de Windows abierto.\nSolución: en la pestaña 'Hardware y control', pulsa 'Forzar detención'."),
    "Gast ist ausgeschaltet.": ("Guest is powered off.", "El invitado está apagado."),
    "Starte wieder...": ("Starting again...", "Iniciando de nuevo..."),
    "Wieder gestartet.": ("Started again.", "Iniciado de nuevo."),
    "CPU-Auslastung": ("CPU usage", "Uso de CPU"),
    "Arbeitsspeicher": ("Memory", "Memoria"),
    "davon ZFS-Cache: {0}": ("of which ZFS cache: {0}", "de ello caché ZFS: {0}"),
    "verfügbar: {0}": ("available: {0}", "disponible: {0}"),
    "nicht eingerichtet": ("not configured", "no configurado"),
    "Last (1 / 5 / 15 Min.)": ("Load (1 / 5 / 15 min)", "Carga (1 / 5 / 15 min)"),
    "gut: unter {0} ({0} Threads)": ("good: below {0} ({0} threads)", "bien: por debajo de {0} ({0} hilos)"),
    "Laufzeit": ("Uptime", "Tiempo activo"),
    "seit {0}": ("since {0}", "desde {0}"),
    "Höchste Temperatur": ("Highest temperature", "Temperatura máxima"),
    "{0} Tag": ("{0} day", "{0} día"),
    "{0} Tage": ("{0} days", "{0} días"),
    "{0} Std.": ("{0} h", "{0} h"),
    "{0} Min.": ("{0} min", "{0} min"),
    "Gesamt": ("Total", "Total"),
    "Puffer/Cache": ("Buffers/cache", "Búfer/caché"),
    "Auslastung": ("Usage", "Uso"),
    "davon ZFS-ARC-Cache": ("of which ZFS ARC cache", "de ello caché ZFS ARC"),
    "Verfügbar = was Programme sofort nutzen können. Der ZFS-ARC-Cache gibt Speicher bei Bedarf frei, zählt aber als belegt.":
        ("Available = what programs can use right away. The ZFS ARC cache releases memory when needed but counts as used.",
         "Disponible = lo que los programas pueden usar de inmediato. La caché ZFS ARC libera memoria cuando hace falta, pero cuenta como usada."),
    "Temperaturen &amp; Lüfter": ("Temperatures &amp; fans", "Temperaturas y ventiladores"),
    "Bauteil": ("Component", "Componente"),
    "Messpunkt": ("Sensor point", "Punto de medición"),
    "Wert": ("Value", "Valor"),
    "Grenzwerte": ("Limits", "Límites"),
    "Warnung {0} °C": ("warning {0} °C", "aviso {0} °C"),
    "kritisch {0} °C": ("critical {0} °C", "crítico {0} °C"),
    "Lüfter": ("Fan", "Ventilador"),
    "U/min": ("rpm", "rpm"),
    "Keine Sensordaten verfügbar.": ("No sensor data available.", "No hay datos de sensores."),
    "Für mehr Sensoren (CPU-Kerne, Mainboard, Lüfter): <code>apt install lm-sensors</code> und danach <code>sensors-detect</code> ausführen.":
        ("For more sensors (CPU cores, mainboard, fans): run <code>apt install lm-sensors</code> and then <code>sensors-detect</code>.",
         "Para más sensores (núcleos de CPU, placa base, ventiladores): ejecuta <code>apt install lm-sensors</code> y después <code>sensors-detect</code>."),
    "Top CPU-Verbraucher (aktuell)": ("Top CPU consumers (current)", "Procesos con más CPU (actual)"),
    "Prozess": ("Process", "Proceso"),
    "Benutzer": ("User", "Usuario"),
    "Keine Prozessdaten verfügbar.": ("No process data available.", "No hay datos de procesos."),
    "CPU: 100 % = ein voll ausgelasteter Thread; VMs mit mehreren Kernen können deshalb über 100 % liegen.":
        ("CPU: 100 % = one fully loaded thread; VMs with several cores can therefore exceed 100 %.",
         "CPU: 100 % = un hilo totalmente ocupado; por eso las VMs con varios núcleos pueden superar el 100 %."),
    "Festplatte": ("Hard disk", "Disco duro"),
    "Chipsatz": ("Chipset", "Chipset"),
    "Grafikkarte": ("Graphics card", "Tarjeta gráfica"),
    "WLAN": ("Wi-Fi", "Wi-Fi"),
    "CPU-Paket": ("CPU package", "Paquete de CPU"),
    "SYSTEM & AUSLASTUNG": ("SYSTEM & LOAD", "SISTEMA Y CARGA"),
    "TEMPERATUREN & LÜFTER (sensors)": ("TEMPERATURES & FANS (sensors)", "TEMPERATURAS Y VENTILADORES (sensors)"),
    "TEMPERATUREN (Thermal Zones)": ("TEMPERATURES (thermal zones)", "TEMPERATURAS (zonas térmicas)"),
    "Keine Sensordaten verfügbar (Tipp: 'apt install lm-sensors').": ("No sensor data available (tip: 'apt install lm-sensors').", "No hay datos de sensores (consejo: 'apt install lm-sensors')."),
    "TOP CPU-VERBRAUCHER": ("TOP CPU CONSUMERS", "PROCESOS CON MÁS CPU"),

    #
    "Selbstprüfung": ("Self-check", "Autocomprobación"),
    "Selbstprüfung läuft...": ("Self-check running...", "Autocomprobación en curso..."),
    "Selbstprüfung: {0} Fehler": ("Self-check: {0} error(s)", "Autocomprobación: {0} error(es)"),
    "Selbstprüfung: {0} Warnung(en)": ("Self-check: {0} warning(s)", "Autocomprobación: {0} aviso(s)"),
    "Selbstprüfung: alle Voraussetzungen erfüllt": ("Self-check: all requirements met", "Autocomprobación: se cumplen todos los requisitos"),
    "{0} Warnung(en)": ("{0} warning(s)", "{0} aviso(s)"),
    "{0} Hinweis(e)": ("{0} note(s)", "{0} nota(s)"),
    "Erneut prüfen": ("Check again", "Comprobar de nuevo"),
    "Erneut geprüft: {0} Fehler, {1} Warnung(en). Details im Kasten oben.": ("Checked again: {0} error(s), {1} warning(s). Details in the box above.", "Comprobado de nuevo: {0} error(es), {1} aviso(s). Detalles en el recuadro de arriba."),
    "Selbstprüfung abgebrochen": ("Self-check aborted", "Autocomprobación interrumpida"),
    "Läuft als root": ("Running as root", "Se ejecuta como root"),
    "Läuft nicht als root": ("Not running as root", "No se ejecuta como root"),
    "Snapshots, Updates und Steuerbefehle sind nur als root möglich.": ("Snapshots, updates and control commands are only possible as root.", "Los snapshots, las actualizaciones y las órdenes de control solo son posibles como root."),
    "Kein Proxmox-Host erkannt": ("No Proxmox host detected", "No se detectó ningún host Proxmox"),
    "Es fehlt: {0}. Das Script muss direkt auf dem Proxmox-Host laufen, nicht in einer VM oder einem LXC.": ("Missing: {0}. The script must run directly on the Proxmox host, not in a VM or LXC.", "Falta: {0}. El script debe ejecutarse directamente en el host Proxmox, no en una VM ni en un LXC."),
    "Proxmox-Werkzeuge vorhanden (pvesh, qm, pct)": ("Proxmox tools present (pvesh, qm, pct)", "Herramientas de Proxmox disponibles (pvesh, qm, pct)"),
    "Python {0} ist älter als 3.11": ("Python {0} is older than 3.11", "Python {0} es anterior a 3.11"),
    "Getestet ist das Script ab Python 3.11 (Proxmox 8).": ("The script is tested with Python 3.11 and later (Proxmox 8).", "El script está probado a partir de Python 3.11 (Proxmox 8)."),
    "Knoten '{0}' gefunden": ("Node '{0}' found", "Nodo '{0}' encontrado"),
    "Knoten '{0}' nicht über die Proxmox-API erreichbar": ("Node '{0}' not reachable via the Proxmox API", "El nodo '{0}' no es accesible mediante la API de Proxmox"),
    "Bekannte Knoten: {0}. Der kurze Hostname muss dem Proxmox-Knotennamen entsprechen, sonst bleiben Gäste und Snapshots leer.": ("Known nodes: {0}. The short hostname must match the Proxmox node name, otherwise guests and snapshots stay empty.", "Nodos conocidos: {0}. El nombre corto del host debe coincidir con el nombre del nodo Proxmox; si no, los invitados y snapshots aparecen vacíos."),
    "Cluster erkannt": ("Cluster detected", "Clúster detectado"),
    "Angezeigt werden nur die Gäste dieses Knotens. Für weitere Knoten das Tool dort separat betreiben.": ("Only the guests of this node are shown. For other nodes, run the tool on them separately.", "Solo se muestran los invitados de este nodo. Para otros nodos, ejecuta la herramienta en cada uno por separado."),
    "Proxmox-API für die Anmeldung erreichbar": ("Proxmox API reachable for login", "API de Proxmox accesible para el inicio de sesión"),
    "Proxmox-API (Port 8006) nicht erreichbar": ("Proxmox API (port 8006) not reachable", "API de Proxmox (puerto 8006) no accesible"),
    "Ohne sie ist keine Anmeldung möglich ({0}). Läuft der Dienst pveproxy?": ("Login is not possible without it ({0}). Is the pveproxy service running?", "Sin ella no es posible iniciar sesión ({0}). ¿Está en ejecución el servicio pveproxy?"),
    "Zwei-Faktor-Anmeldung aktiv für {0}": ("Two-factor authentication enabled for {0}", "Autenticación de dos factores activa para {0}"),
    "Das Tool unterstützt keine Zwei-Faktor-Anmeldung – die Anmeldung wird abgelehnt. Eigenen Benutzer ohne 2FA in ALLOWED_USERS eintragen oder 2FA deaktivieren.": ("The tool does not support two-factor authentication – the login will be rejected. Add a dedicated user without 2FA to ALLOWED_USERS or disable 2FA.", "La herramienta no admite la autenticación de dos factores: el inicio de sesión será rechazado. Añade un usuario propio sin 2FA en ALLOWED_USERS o desactiva la 2FA."),
    "Anmeldung möglich für {0}": ("Login possible for {0}", "Inicio de sesión posible para {0}"),
    "HTTPS-Zertifikat von Proxmox gefunden": ("Proxmox HTTPS certificate found", "Certificado HTTPS de Proxmox encontrado"),
    "Kein HTTPS": ("No HTTPS", "Sin HTTPS"),
    "Gestartet mit --insecure-http – Passwörter werden unverschlüsselt übertragen.": ("Started with --insecure-http – passwords are transmitted unencrypted.", "Iniciado con --insecure-http: las contraseñas se transmiten sin cifrar."),
    "Kein HTTPS-Zertifikat gefunden": ("No HTTPS certificate found", "No se encontró ningún certificado HTTPS"),
    "Erwartet unter /etc/pve/local/pve-ssl.pem bzw. pveproxy-ssl.pem.": ("Expected at /etc/pve/local/pve-ssl.pem or pveproxy-ssl.pem.", "Se esperaba en /etc/pve/local/pve-ssl.pem o pveproxy-ssl.pem."),
    "HTTPS abgeschaltet": ("HTTPS disabled", "HTTPS desactivado"),
    "Gestartet mit --insecure-http, obwohl ein Zertifikat vorhanden ist.": ("Started with --insecure-http although a certificate is available.", "Iniciado con --insecure-http aunque hay un certificado disponible."),
    "Proxmox-Firewall aktiv": ("Proxmox firewall active", "Cortafuegos de Proxmox activo"),
    "Port {0} muss unter Rechenzentrum/Knoten → Firewall freigegeben sein.": ("Port {0} must be allowed under Datacenter/Node → Firewall.", "El puerto {0} debe estar permitido en Centro de datos/Nodo → Cortafuegos."),
    "ZFS nicht installiert": ("ZFS not installed", "ZFS no instalado"),
    "Der Reiter „ZFS & SMART“ zeigt dann nur SMART-Werte.": ("The “ZFS & SMART” tab then only shows SMART values.", "La pestaña «ZFS & SMART» solo mostrará entonces valores SMART."),
    "ZFS-Pools gefunden: {0}": ("ZFS pools found: {0}", "Pools ZFS encontrados: {0}"),
    "Keine ZFS-Pools vorhanden": ("No ZFS pools present", "No hay pools ZFS"),
    "Pool-Status, Speicherplatz und Dataset-Snapshots bleiben leer.": ("Pool status, storage space and dataset snapshots stay empty.", "El estado del pool, el espacio y los snapshots de datasets aparecerán vacíos."),
    "smartctl fehlt": ("smartctl missing", "Falta smartctl"),
    "SMART-Werte nicht verfügbar. Installieren mit: apt install smartmontools": ("SMART values not available. Install with: apt install smartmontools", "Valores SMART no disponibles. Instalar con: apt install smartmontools"),
    "smartctl {0} ist zu alt": ("smartctl {0} is too old", "smartctl {0} es demasiado antiguo"),
    "Die SMART-Tabelle benötigt Version 7 oder neuer (JSON-Ausgabe).": ("The SMART table requires version 7 or newer (JSON output).", "La tabla SMART requiere la versión 7 o posterior (salida JSON)."),
    "smartctl vorhanden": ("smartctl present", "smartctl disponible"),
    "Laufwerke hinter RAID-Controller ({0})": ("Drives behind RAID controller ({0})", "Unidades detrás de controladora RAID ({0})"),
    "Diese Laufwerke liefern ohne Sonderoptionen (-d …) keine SMART-Werte in der Tabelle.": ("Without special options (-d …) these drives provide no SMART values in the table.", "Sin opciones especiales (-d …) estas unidades no muestran valores SMART en la tabla."),
    "USB-Laufwerke: {0}": ("USB drives: {0}", "Unidades USB: {0}"),
    "Je nach USB-Gehäuse liefern sie keine oder unvollständige SMART-Werte.": ("Depending on the USB enclosure they provide no or incomplete SMART values.", "Según la carcasa USB, no ofrecen valores SMART o los ofrecen incompletos."),
    "lm-sensors liefert Temperaturwerte": ("lm-sensors provides temperature values", "lm-sensors proporciona valores de temperatura"),
    "lm-sensors liefert keine Werte": ("lm-sensors provides no values", "lm-sensors no proporciona valores"),
    "Einmalig ausführen: sensors-detect --auto": ("Run once: sensors-detect --auto", "Ejecutar una vez: sensors-detect --auto"),
    "lm-sensors fehlt": ("lm-sensors missing", "Falta lm-sensors"),
    "Temperaturen und Lüfter nur eingeschränkt. Installieren mit: apt install lm-sensors && sensors-detect --auto": ("Temperatures and fans only partially available. Install with: apt install lm-sensors && sensors-detect --auto", "Temperaturas y ventiladores solo de forma limitada. Instalar con: apt install lm-sensors && sensors-detect --auto"),
    "LXC ohne apt: {0}": ("LXC without apt: {0}", "LXC sin apt: {0}"),
    "Der Patch-Manager aktualisiert nur Debian-/Ubuntu-Container; diese melden einen Fehler.": ("The Patch-Manager only updates Debian/Ubuntu containers; these will report an error.", "El Patch-Manager solo actualiza contenedores Debian/Ubuntu; estos mostrarán un error."),
    "Cache-Verzeichnis nicht beschreibbar": ("Cache directory not writable", "Directorio de caché sin permiso de escritura"),
    "{0} – die Snapshot-Liste wird dann bei jedem Aufruf neu eingelesen.": ("{0} – the snapshot list will then be re-read on every request.", "{0} – la lista de snapshots se leerá de nuevo en cada acceso."),
    "Schrift Carlito fehlt": ("Carlito font missing", "Falta la fuente Carlito"),
    "Es wird eine Systemschrift verwendet. Optional: apt install fonts-crosextra-carlito": ("A system font is used instead. Optional: apt install fonts-crosextra-carlito", "Se usa una fuente del sistema. Opcional: apt install fonts-crosextra-carlito"),
}

#
def _i18n_norm(text):
    return " ".join(text.split())

TRANSLATIONS_INDEX = {_i18n_norm(k): v for k, v in TRANSLATIONS.items()}

if __name__ == "__main__":
    if "--refresh-cache" in sys.argv:
        refresh_snapshots_cache()
        worker_check_updates()
        sys.exit(0)

    with ThreadingServer((BIND_ADDR, PORT), Handler) as httpd:
        #
        if "--insecure-http" in sys.argv:
            LOG.warning("Starte OHNE TLS auf %s:%s – Passwörter werden im Klartext übertragen!", BIND_ADDR, PORT)
        else:
            ctx, cert = build_tls_context()
            if not ctx:
                LOG.error("Kein TLS-Zertifikat gefunden (%s). Abbruch. Zum Testen: --insecure-http", TLS_CERT_CANDIDATES[-1][0])
                sys.exit(1)
            #
            httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True, do_handshake_on_connect=False)
            USE_TLS = True
            LOG.info("HTTPS aktiv mit Zertifikat %s", cert)
        #
        LOG.info("Light Suite 4 Proxmox VE lauscht auf %s:%s (Knoten: %s)", BIND_ADDR, PORT, LOCAL_NODE)
        #
        threading.Thread(target=run_self_check, daemon=True).start()
        httpd.serve_forever()
