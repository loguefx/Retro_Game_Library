"""While a card is in: a window that asks, whenever the NAS gets newer saves for
games on it, whether to put them on the card. It stays out of sight until there
is something to ask, and games are added to its list as their saves arrive."""
import os
import threading
import time

from PySide6 import QtCore, QtWidgets

from . import cachy, nas, watch

TICK = 3                # seconds between looks at whether the card is still in
CHECK = 10              # ... and whether this PC sent or fetched a save
FULL = 120              # ... and at the NAS for saves from other devices


class Signals(QtCore.QObject):
    found = QtCore.Signal(object)
    applied = QtCore.Signal(object)
    gone = QtCore.Signal()


class Asker(QtWidgets.QWidget):
    def __init__(self, card, label, block=None, updates=None):
        super().__init__()
        self.card, self.label, self.block = card, label, block
        self.g = cachy.mod()
        self.updates = updates or nas.Updates(card)
        self.lock = threading.Lock()    # one at a time reads or writes the card
        self.answered = set()           # (game, version) said no to, or put on the card
        self.items = []
        self.writing = self.stop = False
        self.sig = Signals()
        self.sig.found.connect(self.show_found)
        self.sig.applied.connect(self.show_applied)
        self.sig.gone.connect(self.card_gone)

        self.setWindowTitle(f"New saves for {label}")
        self.resize(640, 400)
        lay = QtWidgets.QVBoxLayout(self)
        self.head = QtWidgets.QLabel("")
        f = self.head.font()
        f.setPointSizeF(f.pointSizeF() * 1.2)
        f.setBold(True)
        self.head.setFont(f)
        self.head.setWordWrap(True)
        lay.addWidget(self.head)
        self.list = QtWidgets.QTreeWidget()
        self.list.setHeaderLabels(["Game", "Console", "Saved", "On"])
        self.list.setRootIsDecorated(False)
        self.list.header().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        for c in (1, 2, 3):
            self.list.header().setSectionResizeMode(c, QtWidgets.QHeaderView.ResizeToContents)
        self.list.itemChanged.connect(lambda *_: self.buttons())
        lay.addWidget(self.list, 1)
        self.note = QtWidgets.QLabel("")
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color: #777;")
        lay.addWidget(self.note)
        row = QtWidgets.QHBoxLayout()
        self.later = QtWidgets.QPushButton("Not now")
        self.later.clicked.connect(self.close)
        self.add = QtWidgets.QPushButton("Add to the card")
        self.add.setDefault(True)
        self.add.clicked.connect(self.apply)
        row.addWidget(self.later)
        row.addStretch(1)
        row.addWidget(self.add)
        lay.addLayout(row)

    # ---- looking ---------------------------------------------------------
    def start(self):
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self):
        mark, looked, checked = None, None, 0
        while not self.stop:
            if not os.path.isdir(self.card) or (self.block and not os.path.ismount(self.card)):
                if not self.writing:
                    self.sig.gone.emit()
                    return
            now = time.monotonic()
            if not self.writing and (looked is None or now - checked >= CHECK):
                checked, new = now, self.g.local_saves_mark()
                if looked is None or new != mark or now - looked >= FULL:
                    try:
                        with self.lock:
                            items = self.updates.pending()
                        mark, looked = new, now
                        self.sig.found.emit(items)
                        if not self.updates.pocket and not self.updates.rows:
                            self.sig.gone.emit()    # no game saves on it: nothing to ask
                            return
                    except (OSError, ValueError):
                        looked = looked or now - FULL + 30      # the NAS is off: again soon
            time.sleep(TICK)

    def show_found(self, items):
        if self.writing:
            return
        items = [i for i in items if (i["key"], i["version"]) not in self.answered]
        if not items:
            self.items = []
            if self.isVisible() and self.add.isVisible():
                self.hide()
            return
        had = {(i["key"], i["version"]) for i in self.items}
        news = any((i["key"], i["version"]) not in had for i in items)
        off = {self.list.topLevelItem(k).data(0, QtCore.Qt.UserRole)
               for k in range(self.list.topLevelItemCount())
               if self.list.topLevelItem(k).checkState(0) == QtCore.Qt.Unchecked}
        known = {i["key"] for i in self.items}
        self.items = items
        self.list.blockSignals(True)
        self.list.clear()
        for i in items:
            it = QtWidgets.QTreeWidgetItem([
                i["title"], self.g.DISPLAY.get(i["system"], i["system"]),
                time.strftime("%d %b, %H:%M", time.localtime(i["updated"])), i["from"]])
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            on = i["key"] not in off if i["key"] in known else i["sure"]
            it.setCheckState(0, QtCore.Qt.Checked if on else QtCore.Qt.Unchecked)
            it.setData(0, QtCore.Qt.UserRole, i["key"])
            if not i["sure"]:
                it.setToolTip(0, "The card has a different save for this game, and which one "
                                 "is newer goes only by the card's clock.")
            self.list.addTopLevelItem(it)
        self.list.blockSignals(False)
        n = len(items)
        self.head.setText(f"{n} new save{'s' if n != 1 else ''} on the NAS for games on {self.label}."
                          f" Add {'them' if n != 1 else 'it'} to the card?")
        unsure = " Games not ticked have a different save on the card: tick one to replace it." \
            if any(not i["sure"] for i in items) else ""
        self.note.setText("The card's old saves are kept on this PC first." + unsure)
        self.add.setVisible(True)
        self.later.setText("Not now")
        self.buttons()
        if news:
            self.show()
            self.raise_()

    def ticked(self):
        return [self.list.topLevelItem(k).data(0, QtCore.Qt.UserRole)
                for k in range(self.list.topLevelItemCount())
                if self.list.topLevelItem(k).checkState(0) == QtCore.Qt.Checked]

    def buttons(self):
        n = len(self.ticked())
        self.add.setEnabled(bool(n) and not self.writing)
        self.add.setText(f"Add {n} to the card" if n else "Add to the card")

    # ---- writing ---------------------------------------------------------
    def apply(self):
        keys = self.ticked()
        if not keys or self.writing:
            return
        self.writing = True
        self.later.setEnabled(False)
        self.buttons()
        self.head.setText("Adding the saves. Leave the card in…")

        def run():
            try:
                with self.lock:
                    if watch.read_only(self.card) and self.block:
                        self.card = self.updates.card = watch.mount_writable(self.block)
                        self.updates.rows = None
                    res = self.updates.apply(keys, self.label)
            except (OSError, ValueError) as exc:
                res = [], [str(exc)]
            self.sig.applied.emit(res)
        threading.Thread(target=run, daemon=True).start()

    def show_applied(self, res):
        done, failed = res
        self.writing = False
        self.later.setEnabled(True)
        self.later.setText("Close")
        self.add.setVisible(False)
        self.list.clear()
        for title in done:
            self.list.addTopLevelItem(QtWidgets.QTreeWidgetItem([title, "", "", "✓ on the card"]))
        for line in failed:
            self.list.addTopLevelItem(QtWidgets.QTreeWidgetItem([line, "", "", "✗ not added"]))
        self.answered |= {(i["key"], i["version"]) for i in self.items}
        self.items = []
        self.head.setText(f"{len(done)} save{'s' if len(done) != 1 else ''} added to the card."
                          + (f" {len(failed)} could not be added." if failed else ""))
        self.note.setText("Eject the card before you take it out.")

    # ---- ending ----------------------------------------------------------
    def closeEvent(self, ev):
        if self.writing:
            ev.ignore()
            return
        # Not now: not asked again for these, only when there is a newer one.
        self.answered |= {(i["key"], i["version"]) for i in self.items}
        self.items = []
        ev.accept()

    def card_gone(self):
        self.stop = True
        QtWidgets.QApplication.instance().quit()


def run(card, label, block=None):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    app.setApplicationName("Retro Game Library")
    app.setDesktopFileName("rgl-card")
    app.setQuitOnLastWindowClosed(False)
    try:
        parsers = cachy.mod().load_parsers()
    except Exception:  # noqa: BLE001
        parsers = []
    asker = Asker(card, label, block, nas.Updates(card, parsers))
    asker.start()
    return app.exec()
