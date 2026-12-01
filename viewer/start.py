"""Bootstrap only inside fieldwork's private runtime."""
from pathlib import Path
import os
import runpy
import sys

base = Path(sys.base_prefix)
win = sys.platform == "win32"
tk_root = base / ("tcl" if win else "lib")
if not win and os.environ.get("FIELDWORK_TK_ROOT") == str(base / "desktop"):
    import ctypes
    tk_root = base / "desktop"
    ctypes.CDLL(str(tk_root / "libtcl8.6.so"), mode=ctypes.RTLD_GLOBAL)
    ctypes.CDLL(str(tk_root / "libtk8.6.so"), mode=ctypes.RTLD_GLOBAL)
os.environ["TCL_LIBRARY"] = str(tk_root / "tcl8.6")
os.environ["TK_LIBRARY"] = str(tk_root / "tk8.6")
os.environ.pop("TCLLIBPATH", None)
os.environ["MPLBACKEND"] = "TkAgg"

source = Path(__file__).resolve().parent
sys.path.insert(0, str(source))
if win:
    import ctypes
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        ctypes.windll.user32.SetProcessDPIAware()
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Fieldwork.Viewer")
    except OSError:
        pass

if sys.argv[1:] == ["--self-test"]:
    import unittest
    import test_fields
    import test_viewer
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m) for m in (test_fields,test_viewer))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
else:
    try:
        if sys.platform.startswith("linux"):
            from linux_desktop import register
            register(source.parent)
        runpy.run_path(str(source / "viewer.py"), run_name="__main__")
    except Exception as error:
        if win:
            ctypes.windll.user32.MessageBoxW(None, str(error), "fieldwork could not start", 16)
        raise
