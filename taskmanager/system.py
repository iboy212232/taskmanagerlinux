"""Akcje na systemie: sygnały, priorytet, koligacja, autostart XDG, usługi systemd."""
import glob
import os
import signal
import subprocess

from .i18n import tr
from .sampler import read_desktop

# Klasy priorytetu Windows -> nice w Linuksie (odwzorowanie przybliżone)
PRIORITIES = [(tr(n), v) for n, v in [("Czas rzeczywisty", -20), ("Wysoki", -10), ("Powyżej normalnego", -5),
              ("Normalny", 0), ("Poniżej normalnego", 5), ("Niski", 19)]]


_PRIO_NAMES = {n: min(PRIORITIES, key=lambda p: abs(p[1] - n))[0] for n in range(-20, 20)}


def priority_name(nice):
    return _PRIO_NAMES.get(nice, "—")


def send_signal(pids, sig=signal.SIGTERM):
    """Wysyła sygnał. Procesy bez uprawnień zwraca, żeby UI mógł zaproponować pkexec."""
    denied = []
    for pid in pids:
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            pass
        except PermissionError:
            denied.append(pid)
    return denied


def pkexec(args):
    """Uruchamia polecenie jako root przez polkit (okno hasła z pulpitu). Zwraca (ok, stderr)."""
    r = subprocess.run(["pkexec"] + args, capture_output=True, text=True)
    return r.returncode == 0, r.stderr.strip()


def renice(pid, nice):
    try:
        os.setpriority(os.PRIO_PROCESS, pid, nice)
        return True, ""
    except PermissionError:
        return pkexec(["renice", "-n", str(nice), "-p", str(pid)])
    except ProcessLookupError:
        return False, tr("Proces już nie istnieje")


def set_affinity(pid, cpus):
    try:
        os.sched_setaffinity(pid, cpus)
        return True, ""
    except PermissionError:
        return pkexec(["taskset", "-a", "-p", "-c", ",".join(map(str, sorted(cpus))), str(pid)])
    except ProcessLookupError:
        return False, tr("Proces już nie istnieje")


def open_location(path):
    if path:
        subprocess.Popen(["xdg-open", os.path.dirname(path)], start_new_session=True)


# ---------- Autostart (XDG Autostart spec: plik użytkownika o tej samej nazwie przesłania systemowy) ----------

USER_AUTOSTART = os.path.expanduser("~/.config/autostart")
SYSTEM_AUTOSTART = "/etc/xdg/autostart"


def autostart_entries():
    entries = {}
    for d in (SYSTEM_AUTOSTART, USER_AUTOSTART):  # użytkownika na końcu: nadpisuje
        for path in sorted(glob.glob(d + "/*.desktop")):
            e = read_desktop(path)
            name = os.path.basename(path)
            base = entries.get(name, {})
            enabled = e.get("Hidden", "false") != "true" and e.get("X-GNOME-Autostart-enabled", "true") != "false"
            only = e.get("OnlyShowIn", "")
            desktops = set(os.environ.get("XDG_CURRENT_DESKTOP", "").split(":"))
            entries[name] = {
                "file": name, "path": path, "name": e.get("Name") or base.get("name") or name,
                "exec": e.get("Exec") or base.get("exec", ""), "enabled": enabled,
                "icon": e.get("Icon") or base.get("icon", ""),
                "source": tr("Użytkownik") if d == USER_AUTOSTART else tr("System"),
                "only": only or base.get("only", ""),
            }
            o = entries[name]["only"]
            # wpis tylko dla innego pulpitu (np. OnlyShowIn=GNOME na KDE) i tak się nie uruchomi
            entries[name]["applies"] = not o or bool(desktops & set(filter(None, o.split(";"))))
    return list(entries.values())


def set_autostart(entry, enabled):
    """Włącza/wyłącza wpis, zapisując kopię w ~/.config/autostart (systemowych plików nie ruszamy)."""
    os.makedirs(USER_AUTOSTART, exist_ok=True)
    dst = os.path.join(USER_AUTOSTART, entry["file"])
    src = dst if os.path.exists(dst) else os.path.join(SYSTEM_AUTOSTART, entry["file"])
    with open(src, encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    out, section, done = [], None, False
    for line in lines:
        s = line.strip()
        if s.startswith("["):
            if section == "[Desktop Entry]" and not done:
                out.append(f"Hidden={'false' if enabled else 'true'}")
                done = True
            section = s
        elif section == "[Desktop Entry]" and s.split("=", 1)[0].strip() in ("Hidden", "X-GNOME-Autostart-enabled"):
            continue
        out.append(line)
    if not done:
        out.append(f"Hidden={'false' if enabled else 'true'}")
    tmp = dst + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    os.replace(tmp, dst)  # atomowo: nie zostawi połowy pliku


# ---------- Usługi systemd ----------

def _systemctl(user, *args):
    cmd = ["systemctl"] + (["--user"] if user else []) + ["--no-pager", "--plain", "--no-legend"] + list(args)
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)


def _out(proc):
    try:
        return proc.communicate(timeout=15)[0]
    except subprocess.TimeoutExpired:
        proc.kill()
        return ""


def parse_services(units_out, files_out, show_out):
    svc = {}
    for line in units_out.splitlines():
        parts = line.split(None, 4)
        if len(parts) >= 4 and parts[0].endswith(".service"):
            svc[parts[0]] = {"name": parts[0], "load": parts[1], "active": parts[2], "sub": parts[3],
                             "desc": parts[4] if len(parts) > 4 else "", "state": "", "pid": 0}
    for line in files_out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].endswith(".service") and "@." not in parts[0]:
            s = svc.setdefault(parts[0], {"name": parts[0], "load": "", "active": "inactive", "sub": "dead",
                                          "desc": "", "pid": 0})
            s["state"] = parts[1]
    cur = {}
    for line in show_out.splitlines() + [""]:
        if not line:
            if cur.get("Id") in svc:
                svc[cur["Id"]]["pid"] = int(cur.get("MainPID", 0) or 0)
            cur = {}
        else:
            k, _, v = line.partition("=")
            cur[k] = v
    return list(svc.values())


def services():
    """(systemowe, użytkownika). Wszystkie 6 wywołań systemctl naraz: sekwencyjnie trwało ~5 s."""
    procs = [_systemctl(u, *a) for u in (False, True) for a in
             (("list-units", "--type=service", "--all"), ("list-unit-files", "--type=service"),
              ("show", "-p", "Id,MainPID", "*.service"))]
    outs = [_out(p) for p in procs]
    return parse_services(*outs[:3]), parse_services(*outs[3:])


def service_action(name, action, user):
    """start/stop/restart. Dla usług systemowych systemctl sam poprosi polkit o hasło."""
    cmd = ["systemctl"] + (["--user"] if user else []) + [action, name]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode == 0, r.stderr.strip()
