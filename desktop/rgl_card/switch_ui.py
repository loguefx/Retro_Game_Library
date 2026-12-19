"""The window that offers the NAS's Switch keys and firmware to the emulators here."""
import os
import threading

from PySide6 import QtCore, QtWidgets

from . import cachy, switch


class Signals(QtCore.QObject):
    found = QtCore.Signal(object)
    progress = QtCore.Signal(str)
    done = QtCore.Signal(object)


def describe(st):
    parts = []
    for what, ok in (("keys", st["keys"]), ("firmware", st["firmware"])):
        if ok is None:
            continue
        parts.append(f"{what} ✓" if ok else f"{what} missing or different")
    return ", ".join(parts)


def run(ask_only=False):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    app.setApplicationName("Retro Game Library")
    sig = Signals()
    win = QtWidgets.QDialog()
    win.setWindowTitle("Switch keys and firmware")
    lay = QtWidgets.QVBoxLayout(win)
    head = QtWidgets.QLabel("Looking on the NAS for Switch keys and firmware…")
    f = head.font()
    f.setBold(True)
    f.setPointSizeF(f.pointSizeF() * 1.2)
    head.setFont(f)
    head.setWordWrap(True)
    lay.addWidget(head)
    body = QtWidgets.QLabel("")
    body.setWordWrap(True)
    body.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
    lay.addWidget(body)
    checks = {}
    box = QtWidgets.QVBoxLayout()
    lay.addLayout(box)
    note = QtWidgets.QLabel("")
    note.setWordWrap(True)
    note.setStyleSheet("color: #777;")
    lay.addWidget(note)
    btns = QtWidgets.QHBoxLayout()
    later = QtWidgets.QPushButton("Not now")
    add = QtWidgets.QPushButton("Add them")
    add.setDefault(True)
    add.setEnabled(False)
    btns.addStretch(1)
    btns.addWidget(later)
    btns.addWidget(add)
    lay.addLayout(btns)
    win.resize(560, 260)
    state = {"found": None, "emus": [], "busy": False}

    def look():
        try:
            found = switch.find_on_nas()
            emus = switch.emulators()
            sig.found.emit((found, emus, switch.needs_asking(found, emus) if found else []))
        except Exception as exc:  # noqa: BLE001
            sig.found.emit(("error", str(exc), []))

    def show_found(res):
        found, emus, ask = res
        if found == "error":
            if ask_only:
                app.quit()
                return
            head.setText("Couldn't look on the NAS")
            body.setText(emus)
            win.show()
            return
        state["found"], state["emus"] = found, emus
        if ask_only and not ask:
            app.quit()
            return
        if not found:
            head.setText("No Switch keys or firmware on the NAS")
            body.setText("Put prod.keys (and title.keys) in a folder, and the firmware's .nca files "
                         "in another (for example Nintendo/Switch/Keys and Nintendo/Switch/Firmware.22.1.0), "
                         "anywhere in the Switch folder of your games share.")
            later.setText("Close")
            add.setVisible(False)
            win.show()
            return
        if not emus:
            head.setText("No Switch emulator on this PC")
            body.setText("Install Ryujinx or Eden (EmuDeck can), then open this again.")
            later.setText("Close")
            add.setVisible(False)
            win.show()
            return
        g = cachy.mod()
        roots = g.library_roots()

        def short(p):
            for r in roots:
                if p and p.startswith(r):
                    return os.path.relpath(p, r)
            return p or ""
        what = []
        if found.get("firmware"):
            what.append(f"firmware {found['version'] or ''}".strip() + f" (in {short(found['firmware'])})")
        if found.get("keys"):
            what.append(", ".join(sorted(switch.key_files(found))) + f" (in {short(found['keys'])})")
        head.setText("Found Switch firmware and keys on the NAS" if len(what) == 2 else
                     "Found Switch " + ("firmware" if found.get("firmware") else "keys") + " on the NAS")
        body.setText("\n".join(what))
        for emu in emus:
            st = switch.status(emu, found)
            need = st["keys"] is False or st["firmware"] is False
            c = QtWidgets.QCheckBox(f"Add them to {emu.name}" if need else
                                    f"{emu.name} already has them")
            c.setChecked(need)
            c.setEnabled(need)
            c.setToolTip(describe(st))
            checks[emu.key] = (c, emu)
            box.addWidget(c)
        add.setEnabled(any(c.isChecked() for c, _ in checks.values()))
        if not add.isEnabled():
            later.setText("Close")
            add.setVisible(False)
        note.setText("What the emulator has now is kept as a backup first.")
        win.show()
        win.raise_()
        win.activateWindow()

    def do_add():
        picked = [emu for c, emu in checks.values() if c.isChecked() and c.isEnabled()]
        if not picked:
            return
        state["busy"] = True
        add.setEnabled(False)
        later.setEnabled(False)

        def work():
            out = []
            for emu in picked:
                try:
                    switch.install(emu, state["found"], log=lambda m, e=emu: sig.progress.emit(f"{e.name}: {m}"))
                    out.append(f"✓ Added to {emu.name}.")
                except Exception as exc:  # noqa: BLE001
                    out.append(f"✗ Not added to {emu.name}: {exc}")
            sig.done.emit(out)
        threading.Thread(target=work, daemon=True).start()

    def finished(lines):
        state["busy"] = False
        head.setText("Done")
        note.setText("\n".join(lines))
        later.setText("Close")
        later.setEnabled(True)
        add.setVisible(False)
        for c, _ in checks.values():
            c.setEnabled(False)

    def not_now():
        if state["found"] and add.isVisible():
            fp = switch.fingerprint(state["found"])
            for c, emu in checks.values():
                if c.isEnabled():
                    switch.note_not_now(emu.key, fp)
        win.reject()

    sig.found.connect(show_found)
    sig.progress.connect(note.setText)
    sig.done.connect(finished)
    add.clicked.connect(do_add)
    later.clicked.connect(not_now)
    win.finished.connect(lambda *_: app.quit())
    threading.Thread(target=look, daemon=True).start()
    if not ask_only:
        win.show()
    return app.exec()
