"""Główne okno: menu, skróty klawiszowe, akcje, przełączanie trybów."""
import os
import shlex
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QEvent, QObject, QSettings, Qt, QThread, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox, QGridLayout, QInputDialog,
                               QLineEdit, QMainWindow, QMenu, QMessageBox, QSizePolicy, QStackedWidget, QStyleFactory,
                               QTabWidget, QVBoxLayout, QWidget)

from . import system
from .i18n import tr
from .sampler import NCPU, Sampler
from .tabs import (CompactView, DetailsTab, PerformanceTab, ProcessesTab, ServicesTab, StartupTab, UsersTab,
                   descendants)

TITLE = tr("Menedżer zadań")

SPEEDS = [(tr("&Wysoka"), 500), (tr("&Normalna"), 1000), (tr("&Niska"), 4000), (tr("W&strzymana"), 0)]
TAB_NAMES = [tr("Procesy"), tr("Wydajność"), tr("Autostart"), tr("Użytkownicy"), tr("Szczegóły"), tr("Usługi")]  # bez &: kolidowały z Alt+P/W menu


class Async(QObject):
    """Blokujące akcje (pkexec, systemctl) w tle; wynik wraca do wątku UI."""
    done = Signal(object, object, object)

    def __init__(self):
        super().__init__()
        self.pool = ThreadPoolExecutor(2)
        self.done.connect(lambda cb, res, err: cb(res, err))

    def run(self, fn, cb):
        def job():
            try:
                self.done.emit(cb, fn(), None)
            except Exception as e:  # błąd pokazujemy użytkownikowi zamiast gubić go w wątku
                self.done.emit(cb, None, e)
        self.pool.submit(job)


class MainWindow(QMainWindow):
    set_interval = Signal(int)
    refresh = Signal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle(TITLE)
        self.settings = QSettings("taskmanagerlinux", "taskmanager")
        self.async_ = Async()
        self.snap = None

        self.tabs = QTabWidget()
        self.processes, self.perf, self.startup = ProcessesTab(), PerformanceTab(), StartupTab()
        self.users, self.details, self.services = UsersTab(), DetailsTab(), ServicesTab()
        for w, name in zip([self.processes, self.perf, self.startup, self.users, self.details, self.services],
                           TAB_NAMES):
            self.tabs.addTab(w, name)
        self.compact = CompactView()
        self.stack = QStackedWidget()
        self.full = QWidget()
        fl = QVBoxLayout(self.full)
        fl.setContentsMargins(0, 0, 0, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Wpisz nazwę lub PID, aby wyszukać (Ctrl+F)"))
        self.search.setClearButtonEnabled(True)
        self.search.hide()
        fl.addWidget(self.search)
        fl.addWidget(self.tabs)
        self.stack.addWidget(self.compact)
        self.stack.addWidget(self.full)
        self.setCentralWidget(self.stack)

        self._menus()
        self._shortcuts()
        self._wire()

        self.sampler = Sampler()
        self.thread = QThread(self)
        self.sampler.moveToThread(self.thread)
        self.thread.started.connect(self.sampler.start)
        self.thread.finished.connect(self.sampler.deleteLater)
        QApplication.instance().aboutToQuit.connect(self.stop_sampler)
        self.sampler.snapshot.connect(self.on_snapshot)
        self.set_interval.connect(self.sampler.set_interval)
        self.refresh.connect(self.sampler.tick)
        speed = int(self.settings.value("speed", 1000))
        self.sampler.interval = speed
        for a in self.speed_group.actions():
            a.setChecked(a.data() == speed)

        self.restoreGeometry(self.settings.value("geometry", b""))
        if not self.settings.value("geometry"):
            self.resize(900, 650)
        self.set_details(self.settings.value("details", "false") == "true")
        self.tabs.setCurrentIndex(int(self.settings.value("tab", 0)))
        self.on_tab()
        self.thread.start()

    # ---------- budowa UI ----------
    def _menus(self):
        mb = self.menuBar()
        m = mb.addMenu(tr("&Plik"))
        m.addAction(tr("&Uruchom nowe zadanie"), self.run_task)
        m.addSeparator()
        m.addAction(tr("&Zakończ"), self.close)

        m = mb.addMenu(tr("&Opcje"))
        self.on_top = m.addAction(tr("&Zawsze na wierzchu"))
        self.on_top.setCheckable(True)
        self.on_top.toggled.connect(self.set_on_top)

        m = mb.addMenu(tr("&Widok"))
        m.addAction(tr("&Odśwież teraz"), self.refresh_now, QKeySequence("F5"))
        sp = m.addMenu(tr("&Szybkość aktualizacji"))
        self.speed_group = QActionGroup(self)
        for name, ms in SPEEDS:
            a = sp.addAction(name)
            a.setCheckable(True)
            a.setData(ms)
            self.speed_group.addAction(a)
        self.speed_group.triggered.connect(lambda a: self.change_speed(a.data()))
        m.addSeparator()
        self.group_act = m.addAction(tr("&Grupuj według typu"))
        self.group_act.setCheckable(True)
        self.group_act.setChecked(True)
        self.group_act.toggled.connect(self.set_grouping)
        m.addAction(tr("&Rozwiń wszystko"), lambda: self.processes.tree.expandAll())
        m.addAction(tr("&Zwiń wszystko"), lambda: self.processes.tree.collapseAll())

    def _shortcuts(self):
        def sc(keys, fn):
            s = QShortcut(QKeySequence(keys), self)
            s.setContext(Qt.WindowShortcut)
            s.activated.connect(fn)
        sc("Del", self.end_task)
        sc("Alt+E", self.end_task)
        sc("Ctrl+Tab", lambda: self.tabs.setCurrentIndex((self.tabs.currentIndex() + 1) % self.tabs.count()))
        sc("Ctrl+Shift+Tab", lambda: self.tabs.setCurrentIndex((self.tabs.currentIndex() - 1) % self.tabs.count()))
        sc("Ctrl+F", self.focus_search)
        sc("Esc", self.clear_search)
        sc("Shift+F10", self.keyboard_menu)
        sc("Menu", self.keyboard_menu)

    def _wire(self):
        self.tabs.currentChanged.connect(self.on_tab)
        self.search.textChanged.connect(self.on_search)
        for tab in (self.processes, self.details, self.users):
            tab.footer.action.clicked.connect(lambda: self.end_task())  # clicked(bool) dałby sig=False
            tab.footer.less.clicked.connect(lambda: self.set_details(False))
            tab.tree.customContextMenuRequested.connect(lambda pos, t=tab: self.proc_menu(t, pos))
        self.processes.tree.itemDoubleClicked.connect(lambda it, _: it.setExpanded(not it.isExpanded()))
        for tab in (self.perf, self.startup, self.services):
            if hasattr(tab, "footer"):
                tab.footer.less.clicked.connect(lambda: self.set_details(False))
        self.startup.footer.action.clicked.connect(self.toggle_startup)
        self.startup.tree.customContextMenuRequested.connect(self.startup_menu)
        self.services.tree.customContextMenuRequested.connect(self.service_menu)
        self.compact.more.connect(lambda: self.set_details(True))
        self.compact.end.clicked.connect(lambda: self.end_task())

    # ---------- dane ----------
    def on_snapshot(self, snap):
        self.snap = snap
        if self.stack.currentWidget() is self.compact:
            if "procs" in snap:
                self.compact.update(snap)
            return
        self.perf.update(snap)  # historia wykresów zbierana zawsze, jak w Windows
        tab = self.tabs.currentWidget()
        if "procs" in snap and tab in (self.processes, self.details, self.users):
            tab.update(snap)

    def on_tab(self, *_):
        tab = self.tabs.currentWidget()
        compact = self.stack.currentWidget() is self.compact
        # optymalizacja: procesy liczymy tylko, gdy są widoczne; GPU per proces tylko w zakładkach z kolumną GPU
        self.sampler.want_procs = (compact or tab in (self.processes, self.details, self.users)) \
            and not self.isMinimized()
        self.sampler.want_gpu_procs = tab in (self.processes, self.users) and not compact
        self.sampler.want_kernel = tab is self.details and not compact
        self.search.setVisible(tab in (self.processes, self.details) and not compact and
                               (self.search.isVisible() or bool(self.search.text())))
        if tab is self.startup:
            self.startup.reload()
        elif tab is self.services and not self.services.data:
            self.load_services()
        elif self.snap and "procs" in self.snap and tab in (self.processes, self.details, self.users):
            tab.update(self.snap)

    def load_services(self):
        self.async_.run(system.services,
                        lambda res, err: self.services.set_services(*res) if res else self.error(str(err)))

    def refresh_now(self):
        tab = self.tabs.currentWidget()
        if tab is self.startup:
            self.startup.reload()
        elif tab is self.services:
            self.load_services()
        self.refresh.emit()

    def change_speed(self, ms):
        self.settings.setValue("speed", ms)
        self.set_interval.emit(ms)

    def set_grouping(self, on):
        self.processes.group_by_type = on
        if self.snap and "procs" in self.snap:
            self.processes.update(self.snap)

    def set_details(self, on):
        # QStackedWidget bierze minimum ze wszystkich stron: ukryty pełny widok (~780 px) nie dałby zwęzić trybu kompaktowego
        for page in (self.full, self.compact):
            shown = page is (self.full if on else self.compact)
            page.setSizePolicy(QSizePolicy.Preferred if shown else QSizePolicy.Ignored,
                               QSizePolicy.Preferred if shown else QSizePolicy.Ignored)
        self.stack.setCurrentWidget(self.full if on else self.compact)
        self.menuBar().setVisible(on)
        if not on and self.width() > 500:
            self.resize(420, 420)
        elif on and self.width() < 600:
            self.resize(900, 650)
        self.on_tab()
        if self.thread.isRunning():
            self.refresh.emit()

    def set_on_top(self, on):
        self.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        self.show()

    def focus_search(self):
        if self.tabs.currentWidget() in (self.processes, self.details):
            self.search.show()
            self.search.setFocus()
            self.search.selectAll()

    def clear_search(self):
        if self.search.isVisible():
            self.search.clear()
            self.search.hide()

    def on_search(self, text):
        self.processes.filter = self.details.filter = text
        tab = self.tabs.currentWidget()
        if self.snap and "procs" in self.snap and tab in (self.processes, self.details):
            tab.update(self.snap)

    # ---------- akcje na procesach ----------
    def active_proc_tab(self):
        if self.stack.currentWidget() is self.compact:
            return self.compact
        tab = self.tabs.currentWidget()
        return tab if tab in (self.processes, self.details, self.users) else None

    def end_task(self, sig=signal.SIGTERM, tree=None):
        tab = self.active_proc_tab()
        if not tab:
            return
        pids = tab.selected_pids()
        if tree and pids:
            pids = descendants(tab.procs, pids[0])
        if not pids:
            return
        if tab is self.details or tree:  # Windows pyta o potwierdzenie w Szczegółach
            p = self.snap["procs"].get(pids[0], {})
            what = "drzewo procesów" if tree else "proces"  # część klucza tłumaczenia
            if QMessageBox.question(self, TITLE,
                                    tr(f"Czy chcesz zakończyć {what} „{{}}”?\n\nNiezapisane dane mogą zostać utracone.")
                                    .format(p.get("name", pids[0]))) != QMessageBox.Yes:
                return
        denied = system.send_signal(pids, sig)
        if denied:
            self.elevate(["kill", "-s", signal.Signals(sig).name[3:]] + [str(p) for p in denied])
        self.refresh.emit()

    def elevate(self, args):
        if QMessageBox.question(self, TITLE,
                                tr("Ta operacja wymaga uprawnień administratora.\nCzy kontynuować?")) != QMessageBox.Yes:
            return
        self.async_.run(lambda: system.pkexec(args), self.result)

    def result(self, res, err):
        if err or (res and not res[0]):
            self.error(str(err) if err else res[1] or tr("Operacja nie powiodła się"))
        self.refresh.emit()

    def error(self, msg):
        QMessageBox.warning(self, TITLE, msg)

    def keyboard_menu(self):
        w = self.focusWidget()
        for tab in (self.processes, self.details, self.users, self.startup, self.services):
            if w is tab.tree and tab.tree.currentItem():
                rect = tab.tree.visualItemRect(tab.tree.currentItem())
                tab.tree.customContextMenuRequested.emit(rect.center())

    def proc_menu(self, tab, pos):
        pid = tab.selected_pid()
        if pid is None or not self.snap:
            return
        p = self.snap["procs"].get(pid)
        if not p:
            return
        m = QMenu(self)
        m.addAction(tr("Zakończ zadanie") if tab is self.processes else tr("Zakończ proces"), self.end_task)
        m.addAction(tr("Zakończ drzewo procesów"), lambda: self.end_task(tree=True))
        m.addAction(tr("Wymuś zakończenie (SIGKILL)"), lambda: self.end_task(signal.SIGKILL))
        m.addSeparator()
        m.addAction(tr("Wstrzymaj (SIGSTOP)"), lambda: self.end_task(signal.SIGSTOP))
        m.addAction(tr("Wznów (SIGCONT)"), lambda: self.end_task(signal.SIGCONT))
        m.addSeparator()
        pr = m.addMenu(tr("Ustaw priorytet"))
        for name, nice in system.PRIORITIES:
            a = pr.addAction(name, lambda n=nice: self.async_.run(lambda: system.renice(pid, n), self.result))
            a.setCheckable(True)
            a.setChecked(system.priority_name(p["nice"]) == name)
        m.addAction(tr("Ustaw koligację…"), lambda: self.affinity(pid))
        m.addSeparator()
        loc = m.addAction(tr("Otwórz lokalizację pliku"), lambda: system.open_location(p["exe"]))
        loc.setEnabled(bool(p["exe"]))
        if tab is not self.details:
            m.addAction(tr("Przejdź do szczegółów"), lambda: self.goto_details(pid))
        m.exec(tab.tree.viewport().mapToGlobal(pos))

    def goto_details(self, pid):
        self.tabs.setCurrentWidget(self.details)
        self.details.tree.select_key(pid)
        self.details.tree.setFocus()

    def affinity(self, pid):
        try:
            cur = os.sched_getaffinity(pid)
        except OSError as e:
            return self.error(str(e))
        d = QDialog(self)
        d.setWindowTitle(tr("Koligacja procesora"))
        lay = QVBoxLayout(d)
        grid = QGridLayout()
        boxes = []
        all_box = QCheckBox(tr("<Wszystkie procesory>"))
        lay.addWidget(all_box)
        for i in range(NCPU):
            b = QCheckBox(f"CPU {i}")
            b.setChecked(i in cur)
            grid.addWidget(b, i // 4, i % 4)
            boxes.append(b)
        all_box.setChecked(len(cur) == NCPU)
        all_box.toggled.connect(lambda on: [b.setChecked(on) for b in boxes])
        lay.addLayout(grid)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        lay.addWidget(bb)
        if d.exec() != QDialog.Accepted:
            return
        cpus = {i for i, b in enumerate(boxes) if b.isChecked()}
        if not cpus:
            return self.error(tr("Proces musi mieć przypisany co najmniej jeden procesor."))
        self.async_.run(lambda: system.set_affinity(pid, cpus), self.result)

    def run_task(self):
        cmd, ok = QInputDialog.getText(self, tr("Uruchom nowe zadanie"),
                                       tr("Wpisz nazwę programu, a zostanie on uruchomiony:"))
        if not ok or not cmd.strip():
            return
        try:
            subprocess.Popen(shlex.split(cmd), start_new_session=True)
        except (OSError, ValueError) as e:
            self.error(tr("Nie można uruchomić „{}”:\n{}").format(cmd, e))

    # ---------- autostart i usługi ----------
    def toggle_startup(self):
        e = self.startup.current()
        if not e:
            return
        try:
            system.set_autostart(e, not e["enabled"])
        except OSError as ex:
            self.error(str(ex))
        self.startup.reload()

    def startup_menu(self, pos):
        e = self.startup.current()
        if not e:
            return
        m = QMenu(self)
        m.addAction(tr("Włącz") if not e["enabled"] else tr("Wyłącz"), self.toggle_startup)
        m.addAction(tr("Otwórz lokalizację pliku"), lambda: system.open_location(e["path"]))
        m.exec(self.startup.tree.viewport().mapToGlobal(pos))

    def service_menu(self, pos):
        key, s = self.services.current()
        if not s:
            return
        user = key[0] != "System"
        m = QMenu(self)
        running = s["active"] == "active"
        for label, action, enabled in ((tr("Uruchom"), "start", not running), (tr("Zatrzymaj"), "stop", running),
                                       (tr("Uruchom ponownie"), "restart", running)):
            m.addAction(label, lambda a=action: self.async_.run(
                lambda: system.service_action(s["name"], a, user),
                lambda res, err: (self.result(res, err), self.load_services()))).setEnabled(enabled)
        m.addSeparator()
        m.addAction(tr("Przejdź do szczegółów"), lambda: self.goto_details(s["pid"])).setEnabled(bool(s["pid"]))
        m.exec(self.services.tree.viewport().mapToGlobal(pos))

    # ---------- okno ----------
    def changeEvent(self, e):
        if e.type() == QEvent.WindowStateChange and hasattr(self, "sampler"):
            if self.isMinimized():
                self.set_interval.emit(0)
            elif e.oldState() & Qt.WindowMinimized:
                self.on_tab()
                speed = int(self.settings.value("speed", 1000))
                self.set_interval.emit(speed)
                if speed:
                    self.refresh.emit()
        super().changeEvent(e)

    def stop_sampler(self):
        self.thread.requestInterruption()
        self.thread.quit()
        self.thread.wait()

    def closeEvent(self, e):
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("details", "true" if self.stack.currentWidget() is self.full else "false")
        self.settings.setValue("tab", self.tabs.currentIndex())
        self.stop_sampler()
        super().closeEvent(e)


def light_palette(app):
    """Menedżer zadań Windows 10 jest jasny niezależnie od motywu systemu."""
    app.setStyle(QStyleFactory.create("Fusion"))
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor("#ffffff"))
    pal.setColor(QPalette.Base, QColor("#ffffff"))
    pal.setColor(QPalette.AlternateBase, QColor("#f7f7f7"))
    pal.setColor(QPalette.Text, Qt.black)
    pal.setColor(QPalette.WindowText, Qt.black)
    pal.setColor(QPalette.Button, QColor("#f0f0f0"))
    pal.setColor(QPalette.ButtonText, Qt.black)
    pal.setColor(QPalette.Highlight, QColor("#cce8ff"))
    pal.setColor(QPalette.HighlightedText, Qt.black)
    app.setPalette(pal)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(TITLE)
    app.setDesktopFileName("taskmanagerlinux")
    light_palette(app)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())
