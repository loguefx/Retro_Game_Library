"""The saves window: which games on the card have saves, how each compares with
the player's save on the NAS, and a button to copy the ticked ones."""
import os
import threading
import time

from PySide6 import QtCore, QtGui, QtWidgets

from . import cachy, nas, watch

STATUS = {
    "new": ("Not on the NAS yet", True, "#2e7d32"),
    "newer": ("Newer on the card", True, "#2e7d32"),
    "older": ("The NAS has a newer save", False, "#b26a00"),
    "same": ("Already on the NAS", False, "#777777"),
    "unusable": ("No emulator here can use this save", False, "#777777"),
}
KINDS = {"battery": "game save", "gci": "GameCube save", "wii": "Wii save", "psp": "PSP save"}


def when(t):
    return time.strftime("%d %b %Y, %H:%M", time.localtime(t)) if t else "—"


class Signals(QtCore.QObject):
    planned = QtCore.Signal(object)
    copied = QtCore.Signal(int, str, bool)
    finished = QtCore.Signal()


class Window(QtWidgets.QWidget):
    def __init__(self, card, label, block=None, ours=False):
        super().__init__()
        self.card, self.label, self.block, self.ours = card, label, block, ours
        self.g = cachy.mod()
        self.cfg = self.g.config()
        self.rows, self.unmatched, self.found = [], [], {}
        self.parsers = None
        self.sig = Signals()
        self.sig.planned.connect(self.show_plan)
        self.sig.copied.connect(self.row_done)
        self.sig.finished.connect(self.all_done)
        self.copying = False

        self.setWindowTitle(f"Game saves on {label}")
        self.resize(900, 560)
        lay = QtWidgets.QVBoxLayout(self)
        self.head = QtWidgets.QLabel(f"Looking for game saves on {label}…")
        f = self.head.font()
        f.setPointSizeF(f.pointSizeF() * 1.3)
        f.setBold(True)
        self.head.setFont(f)
        self.head.setWordWrap(True)
        lay.addWidget(self.head)
        self.sub = QtWidgets.QLabel("")
        self.sub.setWordWrap(True)
        lay.addWidget(self.sub)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("Copy as player:"))
        self.player = QtWidgets.QComboBox()
        self.player.setMinimumWidth(180)
        self.player.currentTextChanged.connect(self.player_changed)
        top.addWidget(self.player)
        top.addStretch(1)
        self.all_btn = QtWidgets.QPushButton("Tick all newer saves")
        self.all_btn.clicked.connect(self.tick_newer)
        top.addWidget(self.all_btn)
        self.upd_btn = QtWidgets.QPushButton("")
        self.upd_btn.clicked.connect(self.offer_updates)
        self.upd_btn.setVisible(False)
        top.addWidget(self.upd_btn)
        lay.addLayout(top)
        self.updates = {}
        self.offered = False

        self.tree = QtWidgets.QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["Game", "Console", "On the card", "On the NAS"])
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(False)
        self.tree.itemChanged.connect(lambda *_: self.update_buttons())
        hdr = self.tree.header()
        hdr.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        for i in (1, 2, 3):
            hdr.setSectionResizeMode(i, QtWidgets.QHeaderView.ResizeToContents)
        lay.addWidget(self.tree, 1)

        self.note = QtWidgets.QLabel("")
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color: #777;")
        lay.addWidget(self.note)

        bottom = QtWidgets.QHBoxLayout()
        self.eject = QtWidgets.QPushButton("Safely remove the card")
        self.eject.clicked.connect(self.safely_remove)
        self.eject.setVisible(bool(block))
        bottom.addWidget(self.eject)
        bottom.addStretch(1)
        self.close_btn = QtWidgets.QPushButton("Close")
        self.close_btn.clicked.connect(self.close)
        bottom.addWidget(self.close_btn)
        self.copy_btn = QtWidgets.QPushButton("Copy to the NAS")
        self.copy_btn.setDefault(True)
        self.copy_btn.clicked.connect(self.copy)
        bottom.addWidget(self.copy_btn)
        lay.addLayout(bottom)
        self.copy_btn.setEnabled(False)
        self.all_btn.setEnabled(False)
        self.player.setEnabled(False)

    # ---- looking -------------------------------------------------------
    def start(self, on_empty=None):
        self.on_empty = on_empty
        threading.Thread(target=self._plan, daemon=True).start()

    def _plan(self):
        try:
            roots = [r for r in self.g.saves_roots(self.cfg)]
            if not roots or not self.g.reachable(roots[0]):
                self.sig.planned.emit(("nas", None))
                return
            players = self.g.load_players(self.cfg)
            games = self.g.read_library()
            try:
                self.parsers = self.g.load_parsers()
            except Exception:  # noqa: BLE001
                self.parsers = []
            player = players[0] if players else ""
            rows, unmatched, found = nas.plan(self.card, games, player, self.cfg, self.parsers)
            self.sig.planned.emit(("ok", (players, rows, unmatched, found)))
        except Exception as exc:  # noqa: BLE001
            self.sig.planned.emit(("error", str(exc)))

    def show_plan(self, res):
        what, data = res
        if what == "nas":
            self.head.setText("The NAS isn't connected")
            self.sub.setText("Saves can be copied once the NAS's saves folder is reachable "
                             "from this PC. Nothing was changed.")
            self.show()
            return
        if what == "error":
            self.head.setText("Couldn't read the card")
            self.sub.setText(data)
            self.show()
            return
        players, self.rows, self.unmatched, self.found = data
        if not self.rows and not self.unmatched and not self.found["shared"]:
            if self.on_empty:
                self.on_empty()
                return
            self.head.setText(f"No game saves on {self.label}")
            self.show()
            return
        self.player.blockSignals(True)
        self.player.addItems(players or ["Player 1"])
        self.player.blockSignals(False)
        self.player.setEnabled(len(players) > 1)
        self.fill()
        self.show()
        self.raise_()
        self.activateWindow()
        if self.updates and not self.offered:
            self.offered = True
            QtCore.QTimer.singleShot(300, self.offer_updates)

    def fill(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        n = len(self.rows)
        self.head.setText(f"Found saves for {n} game{'s' if n != 1 else ''} on {self.label}"
                          if n else f"No saves for games in your library on {self.label}")
        self.sub.setText("Tick the games to copy to the NAS. A save the NAS already has is "
                         "kept in its history, so nothing is lost. Nothing on the card is changed unless you ask.")
        for i, row in enumerate(self.rows):
            text, tick, color = STATUS[row.status]
            item = QtWidgets.QTreeWidgetItem([
                row.game["title"], self.g.DISPLAY.get(row.game["system"], row.game["system"]),
                when(row.updated), text if row.status not in ("older", "same") or not row.nas_updated
                else f"{text} ({when(row.nas_updated)})"])
            item.setData(0, QtCore.Qt.UserRole, i)
            if row.status in ("same", "unusable"):
                item.setFlags(item.flags() & ~QtCore.Qt.ItemIsUserCheckable)
                for c in range(4):
                    item.setForeground(c, QtGui.QBrush(QtGui.QColor("#888")))
            else:
                item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable)
                item.setCheckState(0, QtCore.Qt.Checked if tick else QtCore.Qt.Unchecked)
            item.setForeground(3, QtGui.QBrush(QtGui.QColor(color)))
            item.setToolTip(0, "\n".join(e["path"] for e in row.entries))
            if row.status == "unusable" and row.why:
                item.setText(3, row.why)
                item.setToolTip(3, row.why)
            for e in row.entries:
                child = QtWidgets.QTreeWidgetItem([e["path"], KINDS.get(e["kind"], ""),
                                                   when(e["updated"]), ""])
                child.setFlags(QtCore.Qt.ItemIsEnabled)
                child.setForeground(0, QtGui.QBrush(QtGui.QColor("#888")))
                item.addChild(child)
            self.tree.addTopLevelItem(item)
            if len(row.cands) > 1 and row.status != "same":
                box = QtWidgets.QComboBox()
                for c in row.cands:
                    box.addItem(f"{c['title']}  ·  {os.path.basename(c['rel'])}", c["id"])
                box.setCurrentIndex(next(j for j, c in enumerate(row.cands)
                                         if c["id"] == row.game["id"]))
                box.currentIndexChanged.connect(lambda _j, r=row, b=box: self.pick_game(r, b))
                box.setToolTip("More than one game in your library has this name: "
                               "pick the one this save is for.")
                pick = QtWidgets.QTreeWidgetItem(["", "", "", "Which game is this save for?"])
                pick.setFlags(QtCore.Qt.ItemIsEnabled)
                item.insertChild(0, pick)
                self.tree.setItemWidget(pick, 0, box)
                item.setExpanded(True)
        others = self.unmatched + self.found["shared"]
        if others:
            top = QtWidgets.QTreeWidgetItem([f"Not copied ({len(others)})", "", "", ""])
            top.setFlags(QtCore.Qt.ItemIsEnabled)
            for e in others:
                why = e.get("why") or "No game in your library has this name"
                c = QtWidgets.QTreeWidgetItem([e["path"], KINDS.get(e["kind"], ""),
                                               when(e["updated"]), why])
                c.setFlags(QtCore.Qt.ItemIsEnabled)
                c.setForeground(3, QtGui.QBrush(QtGui.QColor("#777")))
                top.addChild(c)
            self.tree.addTopLevelItem(top)
        notes = []
        if self.found.get("states"):
            notes.append(f"{self.found['states']} save state(s) were left on the card: a save "
                         "state only loads in the exact same emulator, so in-game saves are "
                         "what's copied.")
        self.note.setText(" ".join(notes))
        self.tree.blockSignals(False)
        self.all_btn.setEnabled(any(r.status in ("new", "newer", "older") for r in self.rows))
        player = self.player.currentText()
        self.updates = {}
        for i, r in enumerate(self.rows):
            try:
                ch = nas.card_updates(r, player, self.cfg)
            except OSError:
                ch = {}
            if ch:
                self.updates[i] = ch
        n = len(self.updates)
        self.upd_btn.setText(f"Get {n} newer save{'s' if n != 1 else ''} from the NAS")
        self.upd_btn.setVisible(bool(n) and not self.copying)
        self.update_buttons()

    def pick_game(self, row, box):
        gid = box.currentData()
        row.game = next(c for c in row.cands if c["id"] == gid)
        row.resolve(self.player.currentText(), self.card, self.cfg, self.parsers)
        QtCore.QTimer.singleShot(0, self.fill)      # not while the box itself is busy

    def player_changed(self, name):
        if self.copying:
            return
        for r in self.rows:
            r.resolve(name, self.card, self.cfg, self.parsers)
        self.fill()

    def tick_newer(self):
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            idx = item.data(0, QtCore.Qt.UserRole)
            if idx is None or not (item.flags() & QtCore.Qt.ItemIsUserCheckable):
                continue
            item.setCheckState(0, QtCore.Qt.Checked if self.rows[idx].status in ("new", "newer")
                               else QtCore.Qt.Unchecked)

    def ticked(self):
        out = []
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            idx = item.data(0, QtCore.Qt.UserRole)
            if idx is not None and item.flags() & QtCore.Qt.ItemIsUserCheckable and \
                    item.checkState(0) == QtCore.Qt.Checked:
                out.append((idx, item))
        return out

    def update_buttons(self):
        n = len(self.ticked())
        self.copy_btn.setEnabled(n > 0 and not self.copying)
        self.copy_btn.setText(f"Copy {n} save{'s' if n != 1 else ''} to the NAS" if n
                              else "Copy to the NAS")

    # ---- copying -------------------------------------------------------
    def copy(self):
        picked = self.ticked()
        older = [self.rows[i].game["title"] for i, _ in picked if self.rows[i].status == "older"]
        if older:
            ask = QtWidgets.QMessageBox.question(
                self, "The NAS has a newer save",
                "The NAS has a newer save than the card for:\n\n  " + "\n  ".join(older) +
                "\n\nCopy the card's save anyway? The NAS's save is kept in its history, "
                "so it can be brought back.")
            if ask != QtWidgets.QMessageBox.Yes:
                return
        self.copying = True
        self.upd_btn.setVisible(False)
        self.player.setEnabled(False)
        self.all_btn.setEnabled(False)
        self.copy_btn.setEnabled(False)
        self.close_btn.setEnabled(False)
        self.eject.setEnabled(False)
        for _, item in picked:
            item.setText(3, "Copying…")
            item.setFlags(item.flags() & ~QtCore.Qt.ItemIsUserCheckable)
        player = self.player.currentText()
        device = f"SD card ({self.label})"
        jobs = [i for i, _ in picked]

        def run():
            for idx in jobs:
                try:
                    msg = nas.copy(self.rows[idx], player, device, self.cfg)
                    self.sig.copied.emit(idx, msg, True)
                except Exception as exc:  # noqa: BLE001
                    self.sig.copied.emit(idx, f"Not copied: {exc}", False)
            self.sig.finished.emit()
        self.done_ok = self.done_bad = 0
        threading.Thread(target=run, daemon=True).start()

    def row_done(self, idx, msg, ok):
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            if item.data(0, QtCore.Qt.UserRole) == idx:
                item.setText(3, ("✓ " if ok else "✗ ") + msg)
                item.setForeground(3, QtGui.QBrush(QtGui.QColor("#2e7d32" if ok else "#c62828")))
        if ok:
            self.done_ok += 1
        else:
            self.done_bad += 1

    def all_done(self):
        self.copying = False
        self.close_btn.setEnabled(True)
        self.eject.setEnabled(True)
        player = self.player.currentText()
        text = f"{self.done_ok} save{'s' if self.done_ok != 1 else ''} copied to the NAS for {player}."
        if self.done_bad:
            text += f" {self.done_bad} couldn't be copied (see the list); they're still on the card."
        self.head.setText(text)
        self.sub.setText("They'll be there the next time this player starts those games, on "
                         "any device.")
        self.copy_btn.setVisible(False)

    # ---- newer saves from the NAS onto the card -------------------------
    def offer_updates(self):
        if not self.updates:
            return
        player = self.player.currentText()
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("Newer saves on the NAS")
        lay = QtWidgets.QVBoxLayout(dlg)
        n = len(self.updates)
        head = QtWidgets.QLabel(
            f"{n} game save{'s are' if n != 1 else ' is'} out of date on this card.\n"
            f"The NAS has newer saves for {player}. Get the newest versions?")
        f = head.font()
        f.setBold(True)
        head.setFont(f)
        lay.addWidget(head)
        lst = QtWidgets.QTreeWidget()
        lst.setHeaderLabels(["Game", "On the card", "On the NAS"])
        lst.setRootIsDecorated(False)
        for i, ch in self.updates.items():
            r = self.rows[i]
            it = QtWidgets.QTreeWidgetItem([r.game["title"], when(r.updated), when(r.nas_updated)])
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(0, QtCore.Qt.Checked)
            it.setData(0, QtCore.Qt.UserRole, i)
            lst.addTopLevelItem(it)
        lst.header().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        for c in (1, 2):
            lst.header().setSectionResizeMode(c, QtWidgets.QHeaderView.ResizeToContents)
        lay.addWidget(lst)
        note = QtWidgets.QLabel("The card's old saves are kept on this PC first, so nothing is lost.")
        note.setStyleSheet("color: #777;")
        lay.addWidget(note)
        btns = QtWidgets.QHBoxLayout()
        later = QtWidgets.QPushButton("Not now")
        some = QtWidgets.QPushButton("Update the ticked games")
        every = QtWidgets.QPushButton(f"Update all {n}")
        every.setDefault(True)
        btns.addWidget(later)
        btns.addStretch(1)
        btns.addWidget(some)
        btns.addWidget(every)
        lay.addLayout(btns)
        choice = {}

        def pick(which):
            choice["ids"] = which
            dlg.accept()

        def ticked():
            return [lst.topLevelItem(k).data(0, QtCore.Qt.UserRole)
                    for k in range(lst.topLevelItemCount())
                    if lst.topLevelItem(k).checkState(0) == QtCore.Qt.Checked]
        later.clicked.connect(dlg.reject)
        some.clicked.connect(lambda: pick(ticked()))
        every.clicked.connect(lambda: pick(list(self.updates)))
        lst.itemChanged.connect(lambda *_: some.setEnabled(bool(ticked())))
        dlg.resize(620, 360)
        if dlg.exec() != QtWidgets.QDialog.Accepted or not choice.get("ids"):
            return
        self.apply_updates(choice["ids"])

    def apply_updates(self, ids):
        games = {self.rows[i].game["id"] for i in ids}
        if watch.read_only(self.card):
            if not self.block:
                QtWidgets.QMessageBox.warning(self, "Can't write here",
                                              "This folder is read-only, so its saves can't be updated.")
                return
            try:
                self.card = watch.mount_writable(self.block)
                self.ours = True
            except OSError as exc:
                QtWidgets.QMessageBox.warning(self, "Couldn't open the card for writing", str(exc))
                return
            # Paths changed with the new mount: look again (quick: names only).
            player = self.player.currentText()
            self.rows, self.unmatched, self.found = nas.plan(
                self.card, self.g.read_library(), player, self.cfg, self.parsers)
            self.fill()
        backup = nas.backup_dir(self.label)
        done, failed = [], []
        for i, ch in list(self.updates.items()):
            r = self.rows[i]
            if r.game["id"] not in games:
                continue
            try:
                nas.update_card(ch, backup)
                done.append(r.game["title"])
            except OSError as exc:
                failed.append(f"{r.game['title']}: {exc}")
        for r in self.rows:
            r.resolve(self.player.currentText(), self.card, self.cfg, self.parsers)
        self.fill()
        text = f"Updated {len(done)} save{'s' if len(done) != 1 else ''} on the card."
        if failed:
            text += "\n\nNot updated (the card's save is unchanged):\n" + "\n".join(failed)
        if done:
            text += f"\n\nThe card's old saves are kept on this PC in\n{backup}"
        QtWidgets.QMessageBox.information(self, "Card updated", text)

    # ---- the card ------------------------------------------------------
    def safely_remove(self):
        if watch.unmount(self.block):
            self.ours = False
            self.head.setText("You can take the card out now.")
            self.sub.setText("")
            self.eject.setEnabled(False)
        else:
            QtWidgets.QMessageBox.warning(self, "The card is still in use",
                                          "Close anything that has files open on the card, "
                                          "then try again.")

    def closeEvent(self, ev):
        if self.copying:
            ev.ignore()
            return
        self.release()
        ev.accept()

    def release(self):
        # Mounted read-only just to look: let the desktop have it back as normal.
        if self.ours and self.block:
            watch.unmount(self.block)
            self.ours = False


def run(card, label, block=None, ours=False, quiet_if_empty=False):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    app.setApplicationName("Retro Game Library")
    app.setDesktopFileName("rgl-card")
    win = Window(card, label, block, ours)

    def empty():
        win.release()
        app.quit()
    win.start(on_empty=empty if quiet_if_empty else None)
    if not quiet_if_empty:
        win.show()
    return app.exec()
