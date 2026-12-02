import runpy
import sys
import traceback
from pathlib import Path

try:
    runpy.run_path(str(Path(__file__).with_name("iniciar.py")), run_name="__main__")
except SystemExit:
    pass
except BaseException:
    import ctypes

    ctypes.windll.user32.MessageBoxW(None, traceback.format_exc()[-1500:], "Extrator de Papeletas", 0x10)
