"""rgl-card: copy game saves from a handheld's SD card to the NAS.

  rgl-card watch            open the saves window whenever a card goes in
  rgl-card open [FOLDER]    the saves window for a card or folder (asks if none)
  rgl-card scan FOLDER      list what would be found, without copying (--player)
  rgl-card updates FOLDER   while a card is in: asks whenever the NAS has newer saves for it
  rgl-card switch           Switch keys and firmware from the NAS for Ryujinx / Eden
                            (--ask: only open when an emulator here lacks them)
"""
import argparse
import os
import sys


def cmd_scan(args):
    from . import cachy, nas
    g = cachy.mod()
    cfg = g.config()
    games = g.read_library()
    players = g.load_players(cfg)
    player = args.player or (players[0] if players else "")
    try:
        parsers = g.load_parsers()
    except Exception:  # noqa: BLE001
        parsers = []
    rows, unmatched, found = nas.plan(args.folder, games, player, cfg, parsers)
    for r in rows:
        print(f"{r.status:9} {r.game['title']} [{r.game['system']}] -> {r.emu or '-'}: "
              + (", ".join(sorted(r.files)) or r.why))
    for e in unmatched:
        print(f"{'nomatch':9} {e['path']}")
    for e in found["shared"]:
        print(f"{'skipped':9} {e['path']}: {e['why']}")
    print(f"{found['states']} save state(s) left on the card")
    return 0


def cmd_open(args):
    from . import ui
    folder = args.folder
    if not folder:
        from PySide6 import QtWidgets
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            None, "The card or folder with game saves", "/run/media/" + os.environ.get("USER", ""))
        if not folder:
            return 0
    label = args.label or os.path.basename(os.path.normpath(folder)) or folder
    return ui.run(folder, label, args.block, args.quiet_if_empty)


def cmd_updates(args):
    from . import updates_ui
    return updates_ui.run(args.folder, args.label or os.path.basename(
        os.path.normpath(args.folder)), args.block)


def cmd_switch(args):
    from . import switch_ui
    return switch_ui.run(ask_only=args.ask)


def cmd_watch(_args):
    from . import watch
    watch.main()
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="rgl-card", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("folder")
    s.add_argument("--player")
    s.set_defaults(fn=cmd_scan)
    o = sub.add_parser("open")
    o.add_argument("folder", nargs="?")
    o.add_argument("--label")
    o.add_argument("--block", help=argparse.SUPPRESS)
    # (passed by a watcher from before an update, until the next login)
    o.add_argument("--ours", action="store_true", help=argparse.SUPPRESS)
    o.add_argument("--quiet-if-empty", action="store_true", help=argparse.SUPPRESS)
    o.set_defaults(fn=cmd_open)
    u = sub.add_parser("updates")
    u.add_argument("folder")
    u.add_argument("--label")
    u.add_argument("--block", help=argparse.SUPPRESS)
    u.set_defaults(fn=cmd_updates)
    sw = sub.add_parser("switch")
    sw.add_argument("--ask", action="store_true")
    sw.set_defaults(fn=cmd_switch)
    w = sub.add_parser("watch")
    w.set_defaults(fn=cmd_watch)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
