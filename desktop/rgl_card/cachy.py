"""Cachy Console's own game-library and save code, used as it is.

The card helper writes saves to the NAS exactly the way Cachy Console does
(same folders, save.json, history, conflicts) by calling its functions. Two
things are kept apart for a card copy:

- This PC's own memory of which save it last had for each game: a save copied
  from a card is not on this PC, so that memory must not change. (If it did,
  this PC would think it already had the card's save and play an old one.)
- "Carry on where you left off" offers: copying an old save from a card is not
  playing the game, so other devices are not told to offer it.
"""
import contextlib
import importlib.machinery
import importlib.util
import os
import shutil
import tempfile

HOME = os.path.expanduser("~")
CANDIDATES = (
    os.path.join(HOME, ".local", "bin", "cachy-console-games"),
    os.path.join(HOME, "Documents", "CachyOS_SteamOS", "bin", "cachy-console-games"),
)
_MOD = None


def tool_path():
    env = os.environ.get("RGL_CACHY_GAMES")
    if env:
        return env
    for path in CANDIDATES:
        if os.path.isfile(path):
            return path
    raise FileNotFoundError("Cachy Console's cachy-console-games was not found; "
                            "is Cachy Console installed?")


def mod():
    """cachy-console-games as a module, loaded once."""
    global _MOD
    if _MOD is None:
        path = tool_path()
        loader = importlib.machinery.SourceFileLoader("cachy_console_games", path)
        spec = importlib.util.spec_from_loader("cachy_console_games", loader)
        m = importlib.util.module_from_spec(spec)
        loader.exec_module(m)
        _MOD = m
    return _MOD


@contextlib.contextmanager
def card_copy(device):
    """Inside: saves sent by Cachy Console's push name `device` as where they
    came from, start from the NAS's current version (a card has no memory of
    one), and leave this PC's own save memory and the carry-on list alone."""
    g = mod()
    tmp = tempfile.mkdtemp(prefix="rgl-card-state-")
    saved = (g.LOCAL_STATE, g.device_name, g.note_recent)
    g.LOCAL_STATE = os.path.join(tmp, "state.json")
    g.device_name = lambda: device
    g.note_recent = lambda *a, **k: None
    try:
        yield g
    finally:
        g.LOCAL_STATE, g.device_name, g.note_recent = saved
        shutil.rmtree(tmp, ignore_errors=True)
