"""Zakładki okna. Każda ma update(snap) albo reload() i zwraca zaznaczone PID-y dla akcji."""
import os

import psutil
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QGridLayout, QHeaderView, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
                               QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from .i18n import num, tr
from .system import autostart_entries, priority_name
from .widgets import Graph, LiveTree, TotalsHeader, fmt_bytes, fmt_mem_mb, fmt_pct, fmt_rate_mb, fmt_uptime

GROUPS = [tr("Aplikacje"), tr("Procesy w tle"), tr("Procesy systemowe")]
DISK_FULL = 50 * 1048576  # MB/s, przy którym komórka Dysk ma pełny kolor

_icons = {}


def icon(name):
    if not name:
        return None
    if name not in _icons:
        _icons[name] = QIcon(name) if os.path.isabs(name) else QIcon.fromTheme(name)
    return _icons[name]


def descendants(procs, pid):
    kids = {}
    for p in procs.values():
        kids.setdefault(p["ppid"], []).append(p["pid"])
    out, stack = [], [pid]
    while stack:
        cur = stack.pop()
        out.append(cur)
        stack += kids.get(cur, [])
    return out


def app_members(procs, pid):
    """Procesy pokazane w wierszu aplikacji: korzeń i przypisane mu przez classify (bez innych aplikacji)."""
    return [pid] + [p["pid"] for p in procs.values() if p.get("root") == pid]


def _vals(ps, mem_total):
    cpu = sum(p["cpu"] for p in ps)
    mem = sum(p["mem"] for p in ps)
    disks = [p["disk"] for p in ps if p["disk"] is not None]
    disk = sum(disks) if disks else None
    gpus = [p["gpu"] for p in ps if p["gpu"] is not None]
    gpu = max(gpus) if gpus else None
    text = [fmt_pct(cpu), fmt_mem_mb(mem), fmt_rate_mb(disk), fmt_pct(gpu)]
    sort = [cpu, mem, disk if disk is not None else -1, gpu if gpu is not None else -1]
    heat = {1: cpu / 100, 2: mem / mem_total * 4, 3: (disk or 0) / DISK_FULL, 4: (gpu or 0) / 100}
    return text, sort, heat


class Footer(QWidget):
    """Dolny pasek jak w Windows: link 'Mniej szczegółów' po lewej, przycisk akcji po prawej."""

    def __init__(self, action_text, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 6)
        self.less = QPushButton(tr("⌃ Mniej szczegółów"))
        self.less.setFlat(True)
        self.action = QPushButton(action_text)
        self.action.setEnabled(False)
        lay.addWidget(self.less)
        lay.addStretch()
        lay.addWidget(self.action)


class ProcessesTab(QWidget):
    HEAD = [tr(h) for h in ["Nazwa", "CPU", "Pamięć", "Dysk", "GPU"]]

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.tree = LiveTree(self.HEAD, right=(1, 2, 3, 4))
        hdr = TotalsHeader(self.tree)
        self.tree.setHeader(hdr)
        hdr.setSectionsClickable(True)
        hdr.setSortIndicatorShown(True)
        hdr.sectionClicked.connect(self.tree._clicked)
        hdr.setSortIndicator(0, Qt.AscendingOrder)
        hdr.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.tree.setHeaderLabels([self.HEAD[0]] + ["\n" + h for h in self.HEAD[1:]])  # górna linia na sumę
        hdr.setSectionResizeMode(QHeaderView.Interactive)
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in range(1, 5):
            self.tree.setColumnWidth(c, 95)
            self.tree.headerItem().setTextAlignment(c, Qt.AlignRight | Qt.AlignVCenter)
        self.footer = Footer(tr("Zakończ zadanie"))
        lay.addWidget(self.tree)
        lay.addWidget(self.footer)
        self.tree.currentItemChanged.connect(lambda *_: self.footer.action.setEnabled(bool(self.selected_pids())))
        self.group_by_type = True
        self.filter = ""
        self.procs = {}

    def update(self, snap):
        procs, perf = snap["procs"], snap["perf"]
        self.procs = procs
        total = perf["mem"]["total"]
        flt = self.filter.lower()
        rows, kids, counts = {}, {}, [0, 0, 0]
        for p in procs.values():
            if "root" in p:
                kids.setdefault(p["root"], []).append(p)
        for p in procs.values():
            if p["kernel"] or "root" in p:
                continue
            g = p["group"] if self.group_by_type else 1
            gkey = ("g", g)
            if "app" in p:
                members = [p] + kids.get(p["pid"], [])
                name = p["app"][0]
                if flt and flt not in name.lower() and not any(flt in m["name"].lower() or flt in str(m["pid"])
                                                               for m in members):
                    continue
                text, sort, heat = _vals(members, total)
                label = f"{name} ({len(members)})" if len(members) > 1 else name
                rows[("a", p["pid"])] = {"parent": gkey, "text": [label] + text, "sort": [name.lower()] + sort,
                                         "heat": heat, "icon": icon(p["app"][1])}
                for m in members:
                    t, s, h = _vals([m], total)
                    rows[("p", m["pid"])] = {"parent": ("a", p["pid"]), "text": [m["name"]] + t,
                                             "sort": [m["name"].lower()] + s, "heat": h}
            else:
                if flt and flt not in p["name"].lower() and flt not in str(p["pid"]):
                    continue
                t, s, h = _vals([p], total)
                rows[("p", p["pid"])] = {"parent": gkey, "text": [p["name"]] + t,
                                         "sort": [p["name"].lower()] + s, "heat": h}
            counts[g] += 1
        groups = range(3) if self.group_by_type else []
        for g in groups:
            if counts[g]:
                rows[("g", g)] = {"parent": None, "text": [f"{GROUPS[g]} ({counts[g]})", "", "", "", ""],
                                  "order": g, "bold": True}
        if not self.group_by_type:  # bez grupowania wszystko na górnym poziomie
            for r in rows.values():
                if r["parent"] == ("g", 1):
                    r["parent"] = None
        self.tree.sync(rows)
        for g in groups:
            it = self.tree.items.get(("g", g))
            if it and not getattr(it, "expanded_once", False):
                it.setExpanded(True)
                it.expanded_once = True
        self._headers(perf, procs)

    def _headers(self, perf, procs):
        disk = max((d["active"] for d in perf["disks"].values()), default=0)
        gpu = max((g["util"] or 0 for g in perf["gpus"]), default=None)
        vals = [perf["cpu"], (perf["mem"]["used"] / perf["mem"]["total"]) * 100, disk, gpu]
        self.tree.header().set_totals({c: "—" if v is None else f"{v:.0f}%" for c, v in enumerate(vals, 1)})

    def selected_pids(self):
        key = self.tree.current_key()
        if not key or key[0] == "g":
            return []
        return app_members(self.procs, key[1]) if key[0] == "a" else [key[1]]

    def selected_pid(self):
        key = self.tree.current_key()
        return key[1] if key and key[0] != "g" else None


class DetailsTab(QWidget):
    HEAD = [tr(h) for h in ["Nazwa", "PID", "Stan", "Nazwa użytkownika", "CPU", "Pamięć (prywatna)", "Wątki", "Priorytet",
                            "Wiersz polecenia"]]

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.tree = LiveTree(self.HEAD, right=(1, 4, 5, 6))
        self.tree.setRootIsDecorated(False)
        for c, w in enumerate([200, 70, 110, 130, 60, 130, 60, 140, 400]):
            self.tree.setColumnWidth(c, w)
        self.footer = Footer(tr("Zakończ zadanie"))
        lay.addWidget(self.tree)
        lay.addWidget(self.footer)
        self.tree.currentItemChanged.connect(lambda *_: self.footer.action.setEnabled(bool(self.selected_pids())))
        self.filter = ""
        self.procs = {}

    def update(self, snap):
        self.procs = snap["procs"]
        flt, rows = self.filter.lower(), {}
        for p in self.procs.values():
            if flt and flt not in p["name"].lower() and flt not in str(p["pid"]):
                continue
            cmd = " ".join(p["cmdline"] or [])
            rows[p["pid"]] = {"parent": None, "text": [
                p["name"], str(p["pid"]), p["status"], p["user"], f"{p['cpu']:.0f}".zfill(2),
                num(f"{p['mem'] // 1024:,} K"), str(p["threads"]), priority_name(p["nice"]), cmd],
                "sort": [p["name"].lower(), p["pid"], p["status"], p["user"], p["cpu"], p["mem"], p["threads"],
                         p["nice"], cmd]}
        self.tree.sync(rows)

    def selected_pids(self):
        k = self.tree.current_key()
        return [k] if k is not None else []

    def selected_pid(self):
        return self.tree.current_key()


class UsersTab(QWidget):
    HEAD = [tr(h) for h in ["Użytkownik", "CPU", "Pamięć", "Dysk", "GPU"]]

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.tree = LiveTree(self.HEAD, right=(1, 2, 3, 4))
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.footer = Footer(tr("Zakończ zadanie"))
        lay.addWidget(self.tree)
        lay.addWidget(self.footer)
        self.tree.currentItemChanged.connect(lambda *_: self.footer.action.setEnabled(bool(self.selected_pids())))
        self.procs = {}

    def update(self, snap):
        self.procs = snap["procs"]
        total = snap["perf"]["mem"]["total"]
        # Windows pokazuje zalogowanych użytkowników; konta usług (root, systemd-*) są w Szczegółach
        logged = {u.name for u in psutil.users()} | {os.environ.get("USER", "")}
        by_user, rows = {}, {}
        for p in self.procs.values():
            if p["user"] in logged and not p["kernel"]:
                by_user.setdefault(p["user"], []).append(p)
        for user, ps in by_user.items():
            t, s, h = _vals(ps, total)
            rows[("u", user)] = {"parent": None, "text": [f"{user} ({len(ps)})"] + t, "sort": [user] + s, "heat": h,
                                 "icon": QIcon.fromTheme("user-identity")}
            for p in ps:
                t, s, h = _vals([p], total)
                rows[("p", p["pid"])] = {"parent": ("u", user), "text": [p["name"]] + t,
                                         "sort": [p["name"].lower()] + s, "heat": h}
        self.tree.sync(rows)

    def selected_pids(self):
        k = self.tree.current_key()
        return [k[1]] if k and k[0] == "p" else []

    def selected_pid(self):
        k = self.tree.current_key()
        return k[1] if k and k[0] == "p" else None


class StartupTab(QWidget):
    HEAD = [tr(h) for h in ["Nazwa", "Stan", "Źródło", "Polecenie", "Plik"]]

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.tree = LiveTree(self.HEAD)
        self.tree.setRootIsDecorated(False)
        for c, w in enumerate([260, 90, 90, 380, 200]):
            self.tree.setColumnWidth(c, w)
        self.footer = Footer(tr("Wyłącz"))
        lay.addWidget(self.tree)
        lay.addWidget(self.footer)
        self.tree.currentItemChanged.connect(lambda *_: self._button())
        self.entries = {}

    def reload(self):
        self.entries = {e["file"]: e for e in autostart_entries()}
        self.tree.sync({k: {"parent": None, "icon": icon(e["icon"]),
                            "text": [e["name"], (tr("Włączony") if e["enabled"] else tr("Wyłączony")) if e["applies"]
                                     else tr("Nie dotyczy"), e["source"], e["exec"],
                                     e["path"]],
                            "sort": [e["name"].lower(), e["enabled"], e["source"], e["exec"], e["path"]]}
                        for k, e in self.entries.items()})
        self._button()

    def current(self):
        return self.entries.get(self.tree.current_key())

    def _button(self):
        e = self.current()
        self.footer.action.setEnabled(e is not None)
        self.footer.action.setText(tr("Włącz") if e and not e["enabled"] else tr("Wyłącz"))


class ServicesTab(QWidget):
    HEAD = [tr(h) for h in ["Nazwa", "PID", "Opis", "Stan", "Uruchamianie", "Zakres"]]
    STATE = {k: tr(v) for k, v in {"active": "Uruchomiona", "inactive": "Zatrzymana", "failed": "Błąd",
             "activating": "Uruchamiana", "deactivating": "Zatrzymywanie", "reloading": "Przeładowanie"}.items()}

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.tree = LiveTree(self.HEAD)
        self.tree.setRootIsDecorated(False)
        for c, w in enumerate([260, 70, 380, 110, 110, 100]):
            self.tree.setColumnWidth(c, w)
        self.footer = Footer("")
        self.footer.action.hide()
        lay.addWidget(self.tree)
        lay.addWidget(self.footer)
        self.data = {}

    def set_services(self, system, user):
        self.data, rows = {}, {}
        for scope, lst in (("System", system), ("Użytkownik", user)):
            for s in lst:
                key = (scope, s["name"])
                self.data[key] = s
                rows[key] = {"parent": None, "text": [
                    s["name"], str(s["pid"]) if s["pid"] else "", s["desc"], self.STATE.get(s["active"], s["active"]),
                    s.get("state", ""), tr(scope)],
                    "sort": [s["name"].lower(), s["pid"], s["desc"].lower(), s["active"], s.get("state", ""), scope]}
        self.tree.sync(rows)

    def current(self):
        k = self.tree.current_key()
        return (k, self.data[k]) if k in self.data else (None, None)


# ---------- Wydajność ----------

COLORS = {"cpu": "#117dbb", "mem": "#8b12ae", "disk": "#4da60c", "net": "#a74f01", "gpu": "#0078d7"}


def fmt_cache(size):
    """sysfs podaje "32K" / "20480K"; Windows pokazuje "32 KB" / "20,0 MB"."""
    if not (size.endswith("K") and size[:-1].isdigit()):
        return size
    kb = int(size[:-1])
    return f"{kb} KB" if kb < 1024 else fmt_bytes(kb * 1024)


class ElidedLabel(QLabel):
    """Każda linia skracana "…" do szerokości etykiety, zamiast wychodzić poza wąską listę."""

    def __init__(self):
        super().__init__()
        self.full = ""
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def setText(self, text):
        self.full = text
        self._elide()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()

    def _elide(self):
        fm, w = self.fontMetrics(), self.width()
        super().setText("\n".join(fm.elidedText(line, Qt.ElideRight, w) for line in self.full.split("\n")))


class SideEntry(QWidget):
    def __init__(self, kind, title):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.graph = Graph(COLORS[kind], mini=True)
        self.graph.setFixedSize(70, 48)
        lay.addWidget(self.graph)
        col = QVBoxLayout()
        self.title = QLabel(title)
        f = self.title.font()
        f.setPointSizeF(f.pointSizeF() * 1.25)
        self.title.setFont(f)
        self.sub = ElidedLabel()
        self.sub.setStyleSheet("color:#555")
        col.setSpacing(0)
        col.addWidget(self.title)
        col.addWidget(self.sub)
        col.addStretch()
        lay.addLayout(col, 1)

    def height_needed(self):
        """Tytuł + dwie linie podpisu (dysk, sieć, GPU) przy bieżącej czcionce."""
        return max(64, self.title.sizeHint().height() + 2 * self.sub.fontMetrics().lineSpacing() + 10)


class Panel(QWidget):
    def __init__(self, kind, title, model):
        super().__init__()
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        t = QLabel(title)
        f = t.font()
        f.setPointSizeF(f.pointSizeF() * 2)
        t.setFont(f)
        m = QLabel(model)
        f2 = m.font()
        f2.setPointSizeF(f2.pointSizeF() * 1.2)
        m.setFont(f2)
        top.addWidget(t)
        top.addStretch()
        top.addWidget(m)
        lay.addLayout(top)
        self.caption = QLabel("")
        self.caption.setStyleSheet("color:#555")
        lay.addWidget(self.caption)
        self.graph = Graph(COLORS[kind])
        self.graph.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        lay.addWidget(self.graph, 1)
        foot = QHBoxLayout()
        self.dyn = QGridLayout()
        self.dyn.setHorizontalSpacing(28)  # bez odstępu wartości obok siebie czytały się jak jedna
        self.stat = QGridLayout()
        self.stat.setHorizontalSpacing(12)
        foot.addLayout(self.dyn)
        foot.addSpacing(30)
        foot.addLayout(self.stat)
        foot.addStretch()
        lay.addLayout(foot)
        self.labels = {}

    def set_stats(self, dynamic, static):
        for i, (k, v) in enumerate(dynamic):
            key = f"d{i}"  # puste ("", "") to odstępy w siatce, więc kluczem jest pozycja
            if key not in self.labels:
                name, val = QLabel(k), QLabel()
                name.setStyleSheet("color:#555")
                f = val.font()
                f.setPointSizeF(f.pointSizeF() * 1.5)
                val.setFont(f)
                self.dyn.addWidget(name, (i // 3) * 2, i % 3)
                self.dyn.addWidget(val, (i // 3) * 2 + 1, i % 3)
                self.labels[key] = val
            self.labels[key].setText(v)
        for i, (k, v) in enumerate(static):
            key = "s:" + k
            if key not in self.labels:
                name, val = QLabel(k + ":"), QLabel()
                name.setStyleSheet("color:#555")
                self.stat.addWidget(name, i, 0)
                self.stat.addWidget(val, i, 1)
                self.labels[key] = val
            self.labels[key].setText(v)


class PerformanceTab(QWidget):
    def __init__(self):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.side = QListWidget()
        self.side.setFixedWidth(230)
        self.side.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.stack = QStackedWidget()
        lay.addWidget(self.side)
        lay.addWidget(self.stack, 1)
        self.side.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.devkeys = None
        self.entries = {}

    def _rebuild(self, snap, keys):
        cur = self.side.currentRow()
        self.side.clear()
        while self.stack.count():
            w = self.stack.widget(0)
            self.stack.removeWidget(w)
            w.deleteLater()
        self.entries = {}
        st = snap["static"]
        parts = {}
        for p in psutil.disk_partitions():
            dev = os.path.basename(p.device)
            for d in st["disks"]:
                if dev.startswith(d):
                    parts.setdefault(d, []).append(p.mountpoint)
        for key in keys:
            kind, title, model = key[0], key[1], key[2]
            if kind == "disk" and parts.get(key[3]):
                mounts = sorted(set(parts[key[3]]), key=len)
                title += f" ({mounts[0]}{', …' if len(mounts) > 1 else ''})"  # jak "Dysk 0 (C:)" w Windows
            entry, panel = SideEntry(kind, title), Panel(kind, title.split(" (")[0], model)
            if kind == "net":
                entry.graph.autoscale = panel.graph.autoscale = True
            it = QListWidgetItem()
            it.setSizeHint(QSize(200, entry.height_needed()))
            self.side.addItem(it)
            self.side.setItemWidget(it, entry)
            self.stack.addWidget(panel)
            self.entries[key] = (entry, panel)
        self.side.setCurrentRow(max(0, min(cur, self.side.count() - 1)))

    def update(self, snap):
        perf, st = snap["perf"], snap["static"]
        keys = [("cpu", "CPU", st["cpu_model"]), ("mem", tr("Pamięć"), fmt_bytes(perf["mem"]["total"]))]
        keys += [("disk", tr("Dysk {}").format(i), st["disks"][d]["model"], d) for i, d in enumerate(perf["disks"])]
        keys += [("net", "Wi-Fi" if n["wifi"] else "Ethernet", name, name) for name, n in perf["nets"].items()]
        keys += [("gpu", f"GPU {i}", g["name"], g["key"]) for i, g in enumerate(perf["gpus"])]
        if keys != self.devkeys:
            self._rebuild(snap, keys)
            self.devkeys = keys
        for key, (entry, panel) in self.entries.items():
            getattr(self, "_" + key[0])(key, entry, panel, perf, st)

    def _cpu(self, key, e, p, perf, st):
        e.graph.push(perf["cpu"])
        p.graph.push(perf["cpu"])
        ghz = num(f"{perf['mhz'] / 1000:.2f} GHz") if perf["mhz"] else "—"
        e.sub.setText(f"{perf['cpu']:.0f}% {ghz}")
        p.caption.setText(tr("% wykorzystania w ciągu 60 sekund"))
        p.set_stats([(tr("Wykorzystanie"), f"{perf['cpu']:.0f}%"), (tr("Szybkość"), ghz), ("", ""),
                     (tr("Procesy"), str(perf["nprocs"])), (tr("Wątki"), str(perf["nthreads"])), ("", ""),
                     (tr("Czas działania"), fmt_uptime(perf["uptime"]))],
                    [(tr("Szybkość podstawowa"), num(f"{st['base_mhz'] / 1000:.2f} GHz")
                      if st["base_mhz"] else "—"), (tr("Gniazda"), str(st["sockets"])),
                     (tr("Rdzenie"), str(st["cores"])), (tr("Procesory logiczne"), str(st["logical"])),
                     (tr("Wirtualizacja"), tr("Obsługiwana") if st["virt"] else tr("Nieobsługiwana"))]
                    + [(tr("Pamięć podręczna {}").format(k), fmt_cache(v)) for k, v in sorted(st["caches"].items())])

    def _mem(self, key, e, p, perf, st):
        m = perf["mem"]
        pct = m["used"] / m["total"] * 100
        e.graph.push(pct)
        p.graph.push(pct)
        used, total = fmt_bytes(m["used"]).split(), fmt_bytes(m["total"])
        used = used[0] if total.endswith(" " + used[1]) else " ".join(used)  # "14,6/31,2 GB" jak w Windows
        e.sub.setText(f"{used}/{total} ({pct:.0f}%)")
        p.caption.setText(tr("Użycie pamięci"))
        p.set_stats([(tr("W użyciu"), fmt_bytes(m["used"])), (tr("Dostępne"), fmt_bytes(m["avail"])), ("", ""),
                     (tr("Zatwierdzone"), f"{fmt_bytes(m['commit'])}/{fmt_bytes(m['commit_limit'])}"),
                     (tr("Buforowane"), fmt_bytes(m["cached"])),
                     (tr("Plik wymiany"), f"{fmt_bytes(m['swap_used'])}/{fmt_bytes(m['swap_total'])}")], [])

    def _disk(self, key, e, p, perf, st):
        d, info = perf["disks"][key[3]], st["disks"][key[3]]
        e.graph.push(d["active"])
        p.graph.push(d["active"])
        e.sub.setText(f"{'SSD' if info['ssd'] else 'HDD'}\n{d['active']:.0f}%")
        p.caption.setText(tr("Czas aktywności"))
        p.set_stats([(tr("Czas aktywności"), f"{d['active']:.0f}%"),
                     (tr("Średni czas odpowiedzi"), num(f"{d['resp']:.1f} ms")), ("", ""),
                     (tr("Szybkość odczytu"), fmt_bytes(d["read"], True)),
                     (tr("Szybkość zapisu"), fmt_bytes(d["write"], True))],
                    [(tr("Pojemność"), fmt_bytes(info["size"])), (tr("Typ"), "SSD" if info["ssd"] else "HDD"),
                     (tr("Urządzenie"), "/dev/" + key[3])])

    def _net(self, key, e, p, perf, st):
        n = perf["nets"][key[3]]
        kbit = lambda b: f"{b * 8 / 1000:.0f} Kb/s" if b * 8 < 1e6 else num(f"{b * 8 / 1e6:.1f} Mb/s")
        e.graph.push(n["recv"], n["sent"])
        p.graph.push(n["recv"], n["sent"])
        e.sub.setText(tr("{}\nW: {} O: {}").format(key[3], kbit(n["sent"]), kbit(n["recv"])))
        p.caption.setText(tr("Przepływność (linia ciągła: odbieranie, przerywana: wysyłanie)"))
        p.set_stats([(tr("Wysyłanie"), kbit(n["sent"])), (tr("Odbieranie"), kbit(n["recv"]))],
                    [(tr("Nazwa karty"), key[3]), (tr("Typ połączenia"), "Wi-Fi" if n["wifi"] else "Ethernet"),
                     (tr("Szybkość łącza"), f"{n['speed']} Mb/s" if n["speed"] else "—"),
                     (tr("Adres IPv4"), ", ".join(n["ip4"]) or "—"), (tr("Adres IPv6"), ", ".join(n["ip6"][:2]) or "—")])

    def _gpu(self, key, e, p, perf, st):
        g = next((x for x in perf["gpus"] if x["key"] == key[3]), None)
        if not g:
            return
        e.graph.push(g["util"])
        p.graph.push(g["util"])
        temp = f" ({g['temp']} °C)" if g["temp"] is not None else ""
        e.sub.setText(f"{g['name']}\n{fmt_pct(g['util'])}{temp}")
        p.caption.setText(tr("Wykorzystanie"))
        vram = f"{fmt_bytes(g['vram_used'])}/{fmt_bytes(g['vram_total'])}" if g["vram_total"] else "—"
        p.set_stats([(tr("Wykorzystanie"), fmt_pct(g["util"])), (tr("Dedykowana pamięć GPU"), vram),
                     (tr("Temperatura GPU"), f"{g['temp']} °C" if g["temp"] is not None else "—")], [])


class CompactView(QWidget):
    """Tryb 'Mniej szczegółów': sama lista aplikacji."""
    more = Signal()

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget()
        lay.addWidget(self.list)
        bar = QHBoxLayout()
        bar.setContentsMargins(6, 4, 6, 6)
        self.more_btn = QPushButton(tr("⌄ Więcej szczegółów"))
        self.more_btn.setFlat(True)
        self.more_btn.clicked.connect(self.more)
        self.end = QPushButton(tr("Zakończ zadanie"))
        bar.addWidget(self.more_btn)
        bar.addStretch()
        bar.addWidget(self.end)
        lay.addLayout(bar)
        self.list.currentItemChanged.connect(lambda cur, _: self.end.setEnabled(cur is not None))
        self.procs, self.items = {}, {}

    def update(self, snap):
        self.procs = snap["procs"]
        apps = {p["pid"]: p["app"] for p in self.procs.values() if "app" in p}
        for pid in [p for p in self.items if p not in apps]:
            self.list.takeItem(self.list.row(self.items.pop(pid)))
        for pid, (name, ic) in apps.items():
            if pid not in self.items:
                it = QListWidgetItem(name)
                ico = icon(ic)
                if ico:
                    it.setIcon(ico)
                it.setData(Qt.UserRole, pid)
                self.list.addItem(it)
                self.items[pid] = it
        self.list.sortItems()
        self.end.setEnabled(self.list.currentItem() is not None)

    def selected_pids(self):
        it = self.list.currentItem()
        return app_members(self.procs, it.data(Qt.UserRole)) if it else []
