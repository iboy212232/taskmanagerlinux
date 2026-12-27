"""Wspólne widżety: drzewo aktualizowane w miejscu, wykres, formatowanie."""
from collections import deque

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTreeWidget, QTreeWidgetItem, QWidget

KEY = Qt.UserRole + 2


def fmt_bytes(n, rate=False):
    if n is None:
        return "—"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            s = f"{n:.1f}".replace(".", ",") if unit != "B" else str(int(n))
            return f"{s} {unit}/s" if rate else f"{s} {unit}"
        n /= 1024


def fmt_rate_mb(n):
    """Kolumna Dysk w Windows: zawsze MB/s."""
    return "—" if n is None else f"{n / 1048576:.1f} MB/s".replace(".", ",")


def fmt_pct(v):
    return "—" if v is None else f"{v:.1f}%".replace(".", ",")


def fmt_mem_mb(n):
    return f"{n / 1048576:,.1f} MB".replace(",", " ").replace(".", ",")  # "11 211,8 MB" jak w Szczegółach


def fmt_uptime(sec):
    sec = int(sec)
    return f"{sec // 86400}:{sec % 86400 // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def heat(frac):
    """Kolor komórki jak w Windows 10: od jasnożółtego do pomarańczowego (wartości przybliżone)."""
    frac = max(0.0, min(1.0, frac))
    lo, hi = (255, 244, 196), (255, 167, 38)
    return QColor(*(round(a + (b - a) * frac) for a, b in zip(lo, hi)))


class Item(QTreeWidgetItem):
    sk = ()      # klucze sortowania per kolumna (atrybut Pythona: szybciej niż data(SORT))
    order = None

    def __lt__(self, other):
        tw = self.treeWidget()
        col, desc = tw.sort_col, tw.sort_desc
        oa, ob = self.order, other.order
        if oa is not None and ob is not None:  # nagłówki grup mają stałą kolejność niezależnie od sortowania
            return (oa > ob) if desc else (oa < ob)
        a = self.sk[col] if col < len(self.sk) else None
        b = other.sk[col] if col < len(other.sk) else None
        if a is None or b is None:
            if a is None and b is None:
                return self.text(col).lower() < other.text(col).lower()
            return a is None
        return a < b


class TotalsHeader(QHeaderView):
    """Nagłówek z sumami nad nazwą kolumny ("54%" / "CPU"), jak w Windows.

    Sumy są rysowane w paintSection, nie wpisywane w model: zmiana danych nagłówka przelicza układ całej
    tabeli (~2% CPU co tick), a tu przerysowuje się tylko pasek nagłówka.
    """

    def __init__(self, parent=None):
        super().__init__(Qt.Horizontal, parent)
        self.totals = {}

    def set_totals(self, totals):
        if totals != self.totals:
            self.totals = totals
            self.viewport().update()

    def paintSection(self, painter, rect, index):
        super().paintSection(painter, rect, index)
        t = self.totals.get(index)
        if t:
            painter.save()
            f = painter.font()
            f.setPointSizeF(f.pointSizeF() * 1.3)
            painter.setFont(f)
            painter.drawText(rect.adjusted(4, 2, -6, -rect.height() // 2), Qt.AlignRight | Qt.AlignVCenter, t)
            painter.restore()


class LiveTree(QTreeWidget):
    """Drzewo aktualizowane w miejscu (zachowuje zaznaczenie, rozwinięcia i przewinięcie).

    Wiersz: key -> dict(parent=key|None, text=[...], sort=[...], heat={kolumna: 0..1}, icon=QIcon|None,
    order=int|None, bold=bool). Sortowanie jest ręczne: tylko gdy zmieniła się kolumna sortowania.
    """

    def __init__(self, headers, parent=None, right=()):
        super().__init__(parent)
        self.right = right  # kolumny liczbowe wyrównane do prawej
        self.setHeaderLabels(headers)
        self.setUniformRowHeights(True)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        h = self.header()
        h.setSectionResizeMode(QHeaderView.Interactive)
        h.setStretchLastSection(False)
        h.setSectionsClickable(True)
        h.setSortIndicatorShown(True)
        h.sectionClicked.connect(self._clicked)
        self.items, self.rows = {}, {}
        self.sort_col, self.sort_desc = 0, False
        h.setSortIndicator(0, Qt.AscendingOrder)
        for c in right:  # nagłówek nad liczbami wyrównany jak same liczby
            self.headerItem().setTextAlignment(c, Qt.AlignRight | Qt.AlignVCenter)
        self.verticalScrollBar().valueChanged.connect(self.flush)
        self.itemExpanded.connect(self.flush)
        self.itemCollapsed.connect(self.flush)

    def _clicked(self, col):
        # pierwsze kliknięcie kolumny liczbowej sortuje malejąco, jak w Windows
        self.sort_desc = (not self.sort_desc) if col == self.sort_col else col != 0
        self.set_sort(col, self.sort_desc)

    def set_sort(self, col, desc):
        self.sort_col, self.sort_desc = col, desc
        self.header().setSortIndicator(col, Qt.DescendingOrder if desc else Qt.AscendingOrder)
        self.sortItems(col, Qt.DescendingOrder if desc else Qt.AscendingOrder)
        self.flush()

    def _drop(self, key):
        it = self.items.pop(key, None)
        if it is None:
            return
        stack = [it]
        while stack:
            cur = stack.pop()
            for i in range(cur.childCount()):
                ch = cur.child(i)
                self.items.pop(ch.data(0, KEY), None)
                self.rows.pop(ch.data(0, KEY), None)
                stack.append(ch)
        self.rows.pop(key, None)
        parent = it.parent()
        if parent:
            parent.removeChild(it)
        else:
            self.takeTopLevelItem(self.indexOfTopLevelItem(it))

    def sync(self, rows):
        # bez setUpdatesEnabled(False/True): ponowne włączenie przerysowuje cały widżet co tick (~3% CPU);
        # same setText/setBackground odświeżają tylko zmienione wiersze
        dirty = False
        for key in [k for k in self.items if k not in rows or rows[k]["parent"] != self.rows[k]["parent"]]:
            self._drop(key)
        pending = [k for k in rows if k not in self.items]
        dirty = bool(pending)
        while pending:
            rest = []
            for k in pending:
                par = rows[k]["parent"]
                if par is not None and par not in self.items:
                    if par in rows:
                        rest.append(k)
                        continue
                    par = None  # rodzica nie ma w danych: pokaż na górze
                it = Item()
                it.setData(0, KEY, k)
                it.order = rows[k].get("order")
                for c in self.right:
                    it.setTextAlignment(c, Qt.AlignRight | Qt.AlignVCenter)
                if par is None:
                    self.addTopLevelItem(it)
                else:
                    self.items[par].addChild(it)
                self.items[k] = it
                self.rows[k] = {"parent": rows[k]["parent"], "text": (), "heat": {}}
            if len(rest) == len(pending):
                break
            pending = rest
        col = self.sort_col
        for k, r in rows.items():
            it, old = self.items.get(k), self.rows.get(k)
            if it is None:
                continue
            sk = r.get("sort", ())
            if not dirty and (col < len(sk)) and (col >= len(it.sk) or it.sk[col] != sk[col]):
                dirty = True
            it.sk = sk
            old["wt"], old["wh"] = r["text"], r.get("heat", {})
            if old.get("t0") != r["text"][0]:  # nazwa zawsze: z niej korzysta wyszukiwanie klawiaturą
                it.setText(0, r["text"][0])
                old["t0"] = r["text"][0]
            if r.get("icon") is not None and not old.get("icon_set"):
                it.setIcon(0, r["icon"])
                old["icon_set"] = True
            if r.get("bold") and not old.get("bold"):
                f = self.font()
                f.setBold(True)
                it.setFont(0, f)
                old["bold"] = True
        if dirty:
            self.sortItems(col, Qt.DescendingOrder if self.sort_desc else Qt.AscendingOrder)
        self.flush()

    def flush(self):
        """Wpisuje wartości tylko do widocznych wierszy (~35 z kilkuset); reszta przy przewinięciu/rozwinięciu."""
        it = self.itemAt(0, 0)
        if it is None:
            return
        n = self.viewport().height() // max(1, self.visualItemRect(it).height()) + 2
        while it is not None and n:
            self._apply(self.rows.get(it.data(0, KEY)), it)
            it = self.itemBelow(it)
            n -= 1

    def flush_all(self):
        for k, it in self.items.items():
            self._apply(self.rows[k], it)

    @staticmethod
    def _apply(old, it):
        if old is None:
            return
        wt, wh, ot, oh = old.get("wt", ()), old.get("wh", {}), old["text"], old["heat"]
        if ot != wt:
            for c in range(1, len(wt)):  # tylko zmienione komórki: mniej przerysowań
                if c >= len(ot) or ot[c] != wt[c]:
                    it.setText(c, wt[c])
            old["text"] = wt
        if oh != wh:
            for c in set(oh) | set(wh):
                if oh.get(c) != wh.get(c):
                    it.setBackground(c, QBrush(heat(wh[c])) if c in wh else QBrush())
            old["heat"] = wh

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.flush()

    def current_key(self):
        it = self.currentItem()
        return it.data(0, KEY) if it else None

    def select_key(self, key):
        it = self.items.get(key)
        if it:
            self.setCurrentItem(it)
            self.scrollToItem(it)


class Graph(QWidget):
    """Wykres historii (60 próbek) rysowany ręcznie: tańszy niż QtCharts."""

    def __init__(self, color, n=60, mini=False, parent=None):
        super().__init__(parent)
        self.color = QColor(color)
        self.mini = mini
        self.series = [deque([0.0] * n, maxlen=n)]
        self.second = None
        self.maximum = 100.0
        self.autoscale = False
        self.setMinimumSize(60, 40) if mini else self.setMinimumSize(200, 150)

    def push(self, v, v2=None):
        self.series[0].append(v or 0.0)
        if v2 is not None:
            if self.second is None:
                self.second = deque([0.0] * self.series[0].maxlen, maxlen=self.series[0].maxlen)
            self.second.append(v2)
        if self.autoscale:
            peak = max(max(self.series[0]), max(self.second) if self.second else 0)
            m = 1024.0
            while m < peak:
                m *= 2
            self.maximum = m
        if self.isVisible():
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        w, h = self.width() - 1, self.height() - 1
        p.fillRect(self.rect(), Qt.white)
        grid = QColor(self.color)
        grid.setAlpha(40)
        p.setPen(QPen(grid, 1))
        if not self.mini:
            for i in range(1, 10):
                p.drawLine(0, round(h * i / 10), w, round(h * i / 10))
            for i in range(1, 20):
                p.drawLine(round(w * i / 20), 0, round(w * i / 20), h)
        p.setRenderHint(QPainter.Antialiasing)
        for data, dashed in ((self.second, True), (self.series[0], False)):
            if not data:
                continue
            n = len(data) - 1
            pts = [QPointF(w * i / n, h - h * min(1.0, v / self.maximum)) for i, v in enumerate(data)]
            path = QPainterPath(QPointF(0, h))
            for pt in pts:
                path.lineTo(pt)
            path.lineTo(w, h)
            fill = QColor(self.color)
            fill.setAlpha(0 if dashed else 35)
            p.fillPath(path, fill)
            pen = QPen(self.color, 1, Qt.DashLine if dashed else Qt.SolidLine)
            p.setPen(pen)
            p.drawPolyline(pts)
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setPen(QPen(self.color, 1))
        p.drawRect(0, 0, w, h)
