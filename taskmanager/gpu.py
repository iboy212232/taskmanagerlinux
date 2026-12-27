"""GPU: NVIDIA przez NVML (ctypes), AMD przez sysfs, zużycie per proces przez /proc/<pid>/fdinfo (AMD/Intel)."""
import ctypes
import glob
import os
import time


class _Util(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _Mem(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


class _ProcSample(ctypes.Structure):
    _fields_ = [("pid", ctypes.c_uint), ("timeStamp", ctypes.c_ulonglong), ("smUtil", ctypes.c_uint),
                ("memUtil", ctypes.c_uint), ("encUtil", ctypes.c_uint), ("decUtil", ctypes.c_uint)]


class Nvml:
    def __init__(self):
        self.lib = ctypes.CDLL("libnvidia-ml.so.1")
        if self.lib.nvmlInit_v2() != 0:
            raise OSError("nvmlInit failed")
        n = ctypes.c_uint()
        self.lib.nvmlDeviceGetCount_v2(ctypes.byref(n))
        self.devs = []
        for i in range(n.value):
            h = ctypes.c_void_p()
            if self.lib.nvmlDeviceGetHandleByIndex_v2(i, ctypes.byref(h)) == 0:
                name = ctypes.create_string_buffer(96)
                self.lib.nvmlDeviceGetName(h, name, 96)
                self.devs.append((h, name.value.decode(errors="replace")))
        self.last_ts = {}

    def stats(self):
        out = []
        for i, (h, name) in enumerate(self.devs):
            u, m, t = _Util(), _Mem(), ctypes.c_uint()
            util = u.gpu if self.lib.nvmlDeviceGetUtilizationRates(h, ctypes.byref(u)) == 0 else None
            ok_mem = self.lib.nvmlDeviceGetMemoryInfo(h, ctypes.byref(m)) == 0
            temp = t.value if self.lib.nvmlDeviceGetTemperature(h, 0, ctypes.byref(t)) == 0 else None
            out.append({"key": f"nv{i}", "name": name, "util": util, "temp": temp,
                        "vram_used": m.used if ok_mem else None, "vram_total": m.total if ok_mem else None})
        return out

    def proc_usage(self):
        res = {}
        for i, (h, _) in enumerate(self.devs):
            cnt = ctypes.c_uint(0)
            last = ctypes.c_ulonglong(self.last_ts.get(i, 0))
            self.lib.nvmlDeviceGetProcessUtilization(h, None, ctypes.byref(cnt), last)  # pyta o rozmiar
            if not cnt.value:
                continue
            buf = (_ProcSample * cnt.value)()
            if self.lib.nvmlDeviceGetProcessUtilization(h, buf, ctypes.byref(cnt), last) != 0:
                continue
            for s in buf[:cnt.value]:
                res[s.pid] = max(res.get(s.pid, 0), s.smUtil)
                self.last_ts[i] = max(self.last_ts.get(i, 0), s.timeStamp)
        return res


def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def amd_stats():
    out = []
    for dev in sorted(glob.glob("/sys/class/drm/card[0-9]/device")):
        busy = _read(dev + "/gpu_busy_percent")
        if busy is None:
            continue
        used, total = _read(dev + "/mem_info_vram_used"), _read(dev + "/mem_info_vram_total")
        temps = glob.glob(dev + "/hwmon/hwmon*/temp1_input")
        t = _read(temps[0]) if temps else None
        out.append({"key": "amd" + dev.split("/")[-2], "name": "AMD GPU (" + dev.split("/")[-2] + ")",
                    "util": int(busy), "temp": int(t) // 1000 if t else None,
                    "vram_used": int(used) if used else None, "vram_total": int(total) if total else None})
    return out


def parse_fdinfo(text):
    """Zwraca (client_id, {engine: ns}) albo None, gdy fd nie jest klientem DRM."""
    cid, eng = None, {}
    for line in text.splitlines():
        k, _, v = line.partition(":")
        if k == "drm-client-id":
            cid = v.strip()
        elif k.startswith("drm-engine-") and not k.startswith("drm-engine-capacity"):
            try:
                eng[k[11:]] = int(v.split()[0])
            except (ValueError, IndexError):
                pass
    return (cid, eng) if cid is not None and eng else None


class FdinfoUsage:
    """% GPU per proces z liczników drm-engine-* (kernel: Documentation/gpu/drm-usage-stats)."""
    RESCAN = 10.0  # s: lista fd urządzeń DRM zmienia się rzadko, więc readlink robimy rzadko

    def __init__(self):
        self.fds = {}        # pid -> (czas skanu, [fd]); fd bez liczników silników jest usuwany do następnego skanu
        self.prev = {}       # (pid, client) -> (czas, {engine: ns})

    def _drm_fds(self, pid, now):
        c = self.fds.get(pid)
        if c and now - c[0] < self.RESCAN:
            return c[1]
        fds = []
        try:
            for fd in os.listdir(f"/proc/{pid}/fd"):
                try:
                    if os.readlink(f"/proc/{pid}/fd/{fd}").startswith("/dev/dri/"):
                        fds.append(fd)
                except OSError:
                    pass
        except OSError:
            pass
        self.fds[pid] = (now, fds)
        return fds

    def usage(self, active, alive):
        """active: procesy, które zużyły CPU od ostatniego ticku. Bez czasu CPU proces nie zleca pracy GPU,
        więc pozostałych nie czytamy (oszczędza ~1000 readlink/s); delta liczona od ich ostatniego odczytu."""
        now = time.monotonic()
        res, seen = {}, set()
        for pid in active:
            fds = self._drm_fds(pid, now)
            for fd in list(fds):
                p = parse_fdinfo(_read(f"/proc/{pid}/fdinfo/{fd}") or "")
                if not p:
                    fds.remove(fd)  # np. sterownik NVIDIA nie podaje drm-engine-*: nie czytaj co tick
                    continue
                key = (pid, p[0])
                if key in seen:
                    continue
                seen.add(key)
                old = self.prev.get(key)
                self.prev[key] = (now, p[1])
                if old and now > old[0]:
                    dt = (now - old[0]) * 1e9
                    pct = max((ns - old[1].get(e, ns)) / dt * 100 for e, ns in p[1].items())
                    res[pid] = max(res.get(pid, 0), min(100.0, max(0.0, pct)))
        self.prev = {k: v for k, v in self.prev.items() if k[0] in alive}
        self.fds = {p: v for p, v in self.fds.items() if p in alive}
        return res


class Gpu:
    def __init__(self):
        try:
            self.nvml = Nvml()
        except OSError:
            self.nvml = None
        self.fdinfo = FdinfoUsage()
        # Na komputerze wyłącznie z NVIDIA NVML dostarcza już dane procesów.
        # Przy nieznanym sprzęcie i na laptopach hybrydowych zachowaj fdinfo.
        cards = [path for path in glob.glob("/sys/class/drm/card[0-9]*")
                 if os.path.basename(path)[4:].isdigit()]
        self.nvidia_only = bool(self.nvml and self.nvml.devs and cards) and all(
            _read(card + "/device/vendor") == "0x10de" for card in cards)

    def stats(self):
        stats = self.nvml.stats() if self.nvml else []
        return stats if self.nvidia_only else stats + amd_stats()

    def proc_usage(self, active, alive):
        res = {} if self.nvidia_only else self.fdinfo.usage(active, alive)
        if self.nvml:
            for pid, v in self.nvml.proc_usage().items():
                res[pid] = max(res.get(pid, 0), v)
        return res
