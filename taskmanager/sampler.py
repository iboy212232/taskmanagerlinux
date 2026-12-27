"""Zbieranie danych w osobnym wątku. UI dostaje gotowy słownik przez sygnał."""
import glob
import os
import pwd
import re
import shlex
import time

import psutil
from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot

from .gpu import Gpu
from .i18n import LOCALE, tr

NCPU = psutil.cpu_count() or 1
MY_UID = os.getuid()
CLK = os.sysconf("SC_CLK_TCK")
PAGE = os.sysconf("SC_PAGE_SIZE")
PF_KTHREAD = 0x00200000  # pole flags w /proc/<pid>/stat
STATES = {k: tr(v) for k, v in {b"R": "Uruchomiony", b"S": "Uśpiony", b"D": "Oczekuje na we/wy", b"Z": "Zombie",
          b"T": "Zatrzymany", b"t": "Śledzony", b"I": "Bezczynny", b"X": "Martwy"}.items()}


def _readb(path):
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return None
    try:
        return os.read(fd, 65536)
    except OSError:
        return None
    finally:
        os.close(fd)


_users = {}


def _user(uid):
    if uid not in _users:
        try:
            _users[uid] = pwd.getpwuid(uid).pw_name
        except KeyError:
            _users[uid] = str(uid)
    return _users[uid]

SKIP_EXEC = {"env", "sh", "bash", "gtk-launch", "kioclient", "kioclient5"}


DESKTOP_DIRS = [os.path.expanduser("~/.local/share/applications"), "/usr/share/applications",
                "/usr/local/share/applications", "/var/lib/flatpak/exports/share/applications",
                os.path.expanduser("~/.local/share/flatpak/exports/share/applications")]
FLATPAK_SCOPE = re.compile(r"/app-flatpak-(.+)-\d+\.scope$", re.M)
OWN_APP = (tr("Menedżer zadań"), "utilities-system-monitor")
NAME_KEYS = [f"Name[{LOCALE}]", f"Name[{LOCALE.split('_')[0]}]"]


def desktop_apps(cache=None):
    """Nazwa programu małymi literami (lub StartupWMClass, "steam:<AppId>", "id:<plik .desktop>") -> (nazwa, ikona)."""
    apps = {}
    entries = {}
    for d in DESKTOP_DIRS:
        for path in glob.glob(d + "/*.desktop"):
            if QThread.currentThread().isInterruptionRequested():
                return apps
            try:
                modified = os.stat(path).st_mtime_ns
            except OSError:
                continue
            old = cache.get(path) if cache else None
            e = old[1] if old and old[0] == modified else read_desktop(path)
            entries[path] = (modified, e)
            if e.get("NoDisplay") == "true" or e.get("Hidden") == "true" or "Exec" not in e:
                continue
            info = (e.get("Name", ""), e.get("Icon", ""))
            apps.setdefault("id:" + os.path.basename(path)[:-8].lower(), info)  # identyfikator Flatpaka
            try:
                argv = shlex.split(e["Exec"])
            except ValueError:
                continue
            # shortcut: wrappery sh -c nie są rozpoznawane, trafiają do "Procesy w tle"
            if argv and os.path.basename(argv[0]) == "flatpak":
                continue  # Flatpak rozpoznajemy po grupie cgroup i "id:", nie po nazwie programu
            argv = [a for a in argv if "=" not in a.split("/")[0] and not a.startswith("%")]
            while argv and os.path.basename(argv[0]) in SKIP_EXEC:
                argv = argv[1:]
            if not argv:
                continue
            info = (info[0] or argv[0], info[1])
            urls = [a for a in argv[1:] if "://" in a]
            if urls:
                # skrót do gry Steam: "steam steam://rungameid/N" opisuje grę, nie program steam
                if urls[0].startswith("steam://rungameid/"):
                    apps.setdefault("steam:" + urls[0].rsplit("/", 1)[1], info)
                continue
            # małe litery: Exec=chatgpt uruchamia proces ChatGPT, Exec=/usr/bin/discord proces Discord
            apps.setdefault(os.path.basename(argv[0]).lower(), info)
            if e.get("StartupWMClass"):
                apps.setdefault(e["StartupWMClass"].lower(), info)
    if cache is not None:
        cache.clear()
        cache.update(entries)
    return apps


def read_desktop(path):
    """Klucze sekcji [Desktop Entry]; Name w języku systemu (Name[pl_PL], potem Name[pl]), jak w menu pulpitu."""
    out, names, section = {}, {}, None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if line.startswith("["):
                    section = line
                elif section == "[Desktop Entry]" and "=" in line:
                    k, v = line.split("=", 1)
                    k = k.strip()
                    if k in NAME_KEYS:
                        names[k] = v.strip()
                    elif "[" not in k:
                        out.setdefault(k, v.strip())
    except OSError:
        pass
    name = next((names[k] for k in NAME_KEYS if k in names), None)
    if name:
        out["Name"] = name
    return out


def flatpak_unit(cgroup):
    """(identyfikator aplikacji, nazwa jednostki) z /proc/<pid>/cgroup procesu Flatpaka albo None."""
    m = FLATPAK_SCOPE.search(cgroup)
    if not m:
        return None
    # systemd zapisuje "-" w nazwie jednostki jako \x2d
    return re.sub(r"\\x([0-9a-fA-F]{2})", lambda x: chr(int(x.group(1), 16)), m.group(1)), \
        m.group(0)[1:]


def match_app(p, apps):
    if p.get("flatpak"):
        fid = p["flatpak"]
        return apps.get("id:" + fid.lower(), (fid.rsplit(".", 1)[-1], fid))
    if p.get("pid") == os.getpid():
        return OWN_APP  # sam menedżer działa jako python3, więc nie pasuje do żadnego .desktop
    cmd = p["cmdline"] or [""]
    if len(cmd) > 2 and cmd[1] == "SteamLaunch":  # reaper Steama: rodzic procesów gry
        appid = next((a[6:] for a in cmd if a.startswith("AppId=")), None)
        if appid:
            return apps.get("steam:" + appid, (tr("Gra Steam ({})").format(appid), "steam"))
    for cand in (os.path.basename(p["exe"] or ""), p["name"], os.path.basename(cmd[0])):
        if cand.lower() in apps:
            return apps[cand.lower()]
    return None


def classify(procs, apps):
    """Ustawia p['group'] (0 aplikacje, 1 w tle, 2 systemowe), p['app'] dla korzeni i p['root'] dla potomków."""
    kids = {}
    for p in procs.values():
        kids.setdefault(p["ppid"], []).append(p["pid"])
    for p in procs.values():
        p["group"] = 1 if p["uid"] == MY_UID else 2
        m = p["match"] if "match" in p else match_app(p, apps)
        if m and p["uid"] == MY_UID:
            p["app"] = m
    roots, flatpaks = {}, {}  # korzeń -> właściciel grupy; identyfikator Flatpaka -> pierwszy korzeń
    for p in procs.values():
        if "app" not in p:
            continue
        a, seen = procs.get(p["ppid"]), set()
        while a and "app" not in a and a["pid"] not in seen:  # najbliższy przodek będący aplikacją
            seen.add(a["pid"])
            a = procs.get(a["ppid"])
        # inna aplikacja niż przodek (gra pod Steamem, Firefox z Konsoli) jest osobną pozycją
        if not (a and "app" in a and a["app"] == p["app"]):
            roots[p["pid"]] = p["pid"]
    for r in sorted(roots):
        # procesy Flatpaka bez wspólnego rodzica (xdg-dbus-proxy, piaskownice uruchamiane przez portal)
        # to jedna aplikacja
        f = procs[r].get("flatpak")
        if f:
            roots[r] = flatpaks.setdefault(f, r)
    for r, owner in roots.items():
        procs[r]["group"] = 0
        if owner != r:
            procs[r]["root"] = owner
        stack = list(kids.get(r, []))
        while stack:
            c = procs.get(stack.pop())
            if c and c["pid"] not in roots and "root" not in c:
                c["root"], c["group"] = owner, 0
                stack += kids.get(c["pid"], [])
    for p in procs.values():
        if "root" in p or p["pid"] not in roots:
            p.pop("app", None)


def _sysfs(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def physical_disks():
    return [d for d in os.listdir("/sys/block")
            if not d.startswith(("loop", "ram", "zram", "dm-", "sr", "md", "fd"))]


def static_info():
    model = ""
    with open("/proc/cpuinfo") as f:
        for line in f:
            if line.startswith("model name"):
                model = line.split(":", 1)[1].strip()
                break
    caches = {}
    for idx in glob.glob("/sys/devices/system/cpu/cpu0/cache/index*"):
        lvl, typ, size = _sysfs(idx + "/level"), _sysfs(idx + "/type"), _sysfs(idx + "/size")
        if lvl and size and typ != "Instruction":
            caches["L" + lvl] = size
    freq = psutil.cpu_freq()
    disks = {}
    for d in physical_disks():
        sectors = _sysfs(f"/sys/block/{d}/size")
        if not sectors or sectors == "0":
            continue  # pusty czytnik kart itp.
        disks[d] = {"model": _sysfs(f"/sys/block/{d}/device/model") or d,
                    "size": int(sectors) * 512 if sectors else 0,
                    "ssd": _sysfs(f"/sys/block/{d}/queue/rotational") == "0"}
    flags = _sysfs("/proc/cpuinfo") or ""
    sockets = len({_sysfs(p) for p in glob.glob("/sys/devices/system/cpu/cpu*/topology/physical_package_id")})
    return {"cpu_model": model, "cores": psutil.cpu_count(logical=False), "logical": NCPU,
            "sockets": sockets, "base_mhz": freq.max if freq else None, "caches": caches, "disks": disks,
            "boot": psutil.boot_time(), "virt": " vmx" in flags or " svm" in flags}


class Sampler(QObject):
    # Przekaż gotowy obiekt bez kopiowania całego drzewa do QVariantMap.
    snapshot = Signal(object)
    REFRESH = 5

    def __init__(self):
        super().__init__()
        self.want_procs = True
        self.want_gpu_procs = True
        self.want_kernel = True
        self.kernel_pids, self.pass_no = set(), 0
        self.interval = 1000
        self._timer = None
        self.prev_proc_t = None
        self.net_info_t = None

    @Slot()
    def start(self):
        self.gpu = Gpu()
        self.desktop_cache = {}
        self.apps, self.apps_t, self.apps_gen = desktop_apps(self.desktop_cache), time.monotonic(), 0
        if self.thread().isInterruptionRequested():
            return
        self.prev_proc, self.fixed, self.prev_disk, self.prev_net, self.prev_t = {}, {}, None, None, None
        self.static = static_info()
        psutil.cpu_percent()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.tick)
        self.set_interval(self.interval)
        self.tick()

    @Slot(int)
    def set_interval(self, ms):
        self.interval = ms
        if self._timer:
            self._timer.stop()
            if ms > 0:
                self._timer.start(ms)

    @Slot()
    def tick(self):
        now = time.monotonic()
        dt = now - self.prev_t if self.prev_t else None
        self.prev_t = now
        snap = {"static": self.static, "perf": self.perf(dt), "t": now}
        if self.want_procs:
            snap["procs"] = self.procs(now - self.prev_proc_t if self.prev_proc_t is not None else None)
            self.prev_proc_t = now
        self.snapshot.emit(snap)

    def procs(self, dt):
        """Czyta /proc bezpośrednio: psutil.process_iter był ~10x wolniejszy (stat+statm+io na proces)."""
        if time.monotonic() - self.apps_t > 60:
            self.apps, self.apps_t = desktop_apps(self.desktop_cache), time.monotonic()
            self.apps_gen += 1
        procs, cache, prev, newprev = {}, {}, self.prev_proc, {}
        self.pass_no += 1
        # Wątki jądra (~połowa PID-ów) widać tylko w Szczegółach; gdzie indziej czytamy je co REFRESH ticków.
        # shortcut: PID wątku jądra użyty ponownie przez nowy proces pojawi się z opóźnieniem do REFRESH s
        skip_kernel = not self.want_kernel and self.pass_no % self.REFRESH
        kernel_pids = set()
        for ent in os.listdir("/proc"):
            if not ent.isdigit():
                continue
            pid = int(ent)
            if skip_kernel and pid in self.kernel_pids:
                kernel_pids.add(pid)
                continue
            st = _readb(f"/proc/{ent}/stat")
            if not st:
                continue
            r = st.rfind(b")")
            f = st[r + 2:].split()
            ppid = int(f[1])
            kernel = bool(int(f[6]) & PF_KTHREAD)
            if kernel:
                kernel_pids.add(pid)
                if not self.want_kernel:
                    continue
            ticks, start = int(f[11]) + int(f[12]), int(f[19])
            fixed = self.fixed.get(pid)
            if not fixed or fixed["start"] != start:  # nowy proces albo PID użyty ponownie
                fixed = self._fixed(ent, pid, st[st.find(b"(") + 1:r].decode(errors="replace"), start)
            cache[pid] = fixed
            old = prev.get(pid)
            if old and old[4] != start:
                old = None
            # Proces bez przyrostu czasu CPU nie mógł zmienić pamięci ani zrobić I/O: pomijamy statm i io
            # (~60% odczytów). Co REFRESH ticków i tak czytamy wszystko, na wypadek zmian bez czasu CPU.
            if old and old[0] == ticks and old[3] < self.REFRESH:
                mem, iob, age = old[2], old[1], old[3] + 1
                disk = 0.0 if iob is not None and dt else None
            else:
                sm = _readb(f"/proc/{ent}/statm")
                if not sm:
                    continue
                m = sm.split()
                # shortcut: "prywatny zestaw roboczy" ≈ RSS - współdzielone (statm); USS wymaga drogiego smaps
                mem, iob, disk, age = max(0, int(m[1]) - int(m[2])) * PAGE, None, None, 0
                io = _readb(f"/proc/{ent}/io") if fixed["io_ok"] else None
                if io:
                    lines = io.split(b"\n")  # stały układ: rchar wchar syscr syscw read_bytes write_bytes ...
                    iob = int(lines[4][12:]) + int(lines[5][13:])
                    if dt and old and old[1] is not None:
                        disk = max(0, iob - old[1]) / dt
                elif fixed["io_ok"]:
                    fixed["io_ok"] = False  # brak uprawnień: nie próbuj co tick
            procs[pid] = {
                "pid": pid, "ppid": ppid, "name": fixed["name"], "exe": fixed["exe"],
                "cmdline": fixed["cmdline"], "user": fixed["user"], "uid": fixed["uid"],
                "status": STATES.get(f[0], "?"), "nice": int(f[16]), "threads": int(f[17]),
                "cpu": max(0.0, (ticks - old[0]) / (dt * CLK * NCPU) * 100) if dt and old else 0.0,
                "mem": mem, "disk": disk, "kernel": kernel, "gpu": None, "start": start,
                "match": self._match(fixed), "flatpak": fixed["flatpak"],
            }
            newprev[pid] = (ticks, iob, mem, age, start)
        self.prev_proc, self.kernel_pids = newprev, kernel_pids
        self.fixed = cache
        if self.want_gpu_procs:
            active = [p for p, d in procs.items() if d["cpu"] > 0 and not d["kernel"]]
            for pid, v in self.gpu.proc_usage(active, procs).items():
                if pid in procs:
                    procs[pid]["gpu"] = v
        classify({p: d for p, d in procs.items() if not d["kernel"]}, self.apps)
        return procs

    def _match(self, fixed):
        """Dopasowanie do pliku .desktop, liczone raz na proces (i ponownie po odświeżeniu listy aplikacji)."""
        m = fixed.get("match")
        if m is None or m[0] != self.apps_gen:
            m = fixed["match"] = (self.apps_gen, match_app(fixed, self.apps))
        return m[1]

    def _fixed(self, ent, pid, comm, start):
        try:
            uid = os.stat(f"/proc/{ent}").st_uid
        except OSError:
            uid = -1
        try:
            exe = os.readlink(f"/proc/{ent}/exe")
        except OSError:
            exe = None
        cmd = [a.decode(errors="replace") for a in (_readb(f"/proc/{ent}/cmdline") or b"").split(b"\0") if a]
        # comm jest obcięty do 15 znaków; exe procesów innych użytkowników jest nieczytelny, cmdline tak
        name = os.path.basename(exe).removesuffix(" (deleted)") if exe else (
            os.path.basename(cmd[0].split()[0]) if cmd and len(comm) == 15 and cmd[0].startswith("/") else comm)
        fp = flatpak_unit((_readb(f"/proc/{ent}/cgroup") or b"").decode(errors="replace"))
        return {"flatpak": fp and fp[0], "pid": pid, "start": start, "uid": uid, "user": _user(uid), "exe": exe, "cmdline": cmd,
                "name": name, "io_ok": uid == MY_UID or os.geteuid() == 0}

    def perf(self, dt):
        vm, sw = psutil.virtual_memory(), psutil.swap_memory()
        meminfo = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                meminfo[k] = int(v.split()[0]) * 1024
        load = _sysfs("/proc/loadavg").split()
        freq = psutil.cpu_freq()
        out = {
            "cpu": psutil.cpu_percent(), "mhz": freq.current if freq else None,
            "nprocs": len(psutil.pids()), "nthreads": int(load[3].split("/")[1]),
            "uptime": time.time() - self.static["boot"],
            "mem": {"total": vm.total, "used": vm.total - vm.available, "avail": vm.available,
                    "cached": vm.cached + vm.buffers, "commit": meminfo.get("Committed_AS", 0),
                    "commit_limit": meminfo.get("CommitLimit", 0), "swap_used": sw.used, "swap_total": sw.total},
            "disks": {}, "nets": {}, "gpus": self.gpu.stats(),
        }
        dio = psutil.disk_io_counters(perdisk=True) or {}
        for d in self.static["disks"]:
            c = dio.get(d)
            if not c:
                continue
            o = self.prev_disk.get(d) if self.prev_disk else None
            if o and dt:
                ops = (c.read_count - o.read_count) + (c.write_count - o.write_count)
                out["disks"][d] = {
                    "active": min(100.0, (c.busy_time - o.busy_time) / (dt * 10)),
                    "read": (c.read_bytes - o.read_bytes) / dt, "write": (c.write_bytes - o.write_bytes) / dt,
                    "resp": ((c.read_time - o.read_time) + (c.write_time - o.write_time)) / ops if ops else 0.0}
            else:
                out["disks"][d] = {"active": 0.0, "read": 0.0, "write": 0.0, "resp": 0.0}
        self.prev_disk = dio
        nio = psutil.net_io_counters(pernic=True)
        now = time.monotonic()
        if self.net_info_t is None or now - self.net_info_t >= 10 or nio.keys() != self.prev_net.keys():
            try:
                self.net_stats = psutil.net_if_stats()
                self.net_addrs = psutil.net_if_addrs()
            except OSError:
                self.net_stats, self.net_addrs = {}, {}
            self.net_info_t = now
        nst, addrs = self.net_stats, self.net_addrs
        for n, c in nio.items():
            st = nst.get(n)
            # tylko fizyczne karty, jak w Windows (bez veth/docker/bridge/lo)
            if not st or not st.isup or not os.path.exists(f"/sys/class/net/{n}/device"):
                continue
            o = self.prev_net.get(n) if self.prev_net else None
            ip4 = [a.address for a in addrs.get(n, []) if a.family.name == "AF_INET"]
            ip6 = [a.address for a in addrs.get(n, []) if a.family.name == "AF_INET6"]
            out["nets"][n] = {"sent": (c.bytes_sent - o.bytes_sent) / dt if o and dt else 0.0,
                              "recv": (c.bytes_recv - o.bytes_recv) / dt if o and dt else 0.0,
                              "speed": st.speed, "ip4": ip4, "ip6": ip6,
                              "wifi": os.path.isdir(f"/sys/class/net/{n}/wireless")}
        self.prev_net = nio
        return out
