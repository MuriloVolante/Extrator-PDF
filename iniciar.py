import importlib
import importlib.util
import site
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
PACOTES = {"pymupdf": "pymupdf", "rapidfuzz": "rapidfuzz", "PySide6": "PySide6", "psutil": "psutil"}
PACOTES_OCR = {
    "winrt.windows.foundation": "winrt-Windows.Foundation",
    "winrt.windows.foundation.collections": "winrt-Windows.Foundation.Collections",
    "winrt.windows.globalization": "winrt-Windows.Globalization",
    "winrt.windows.graphics.imaging": "winrt-Windows.Graphics.Imaging",
    "winrt.windows.media.ocr": "winrt-Windows.Media.Ocr",
    "winrt.windows.storage.streams": "winrt-Windows.Storage.Streams",
}


def _existe(modulo: str) -> bool:
    try:
        return importlib.util.find_spec(modulo) is not None
    except ModuleNotFoundError:
        return False


def faltando(pacotes: dict = PACOTES) -> list[str]:
    return [pacote for modulo, pacote in pacotes.items() if not _existe(modulo)]


def instalar(pacotes: list[str]) -> bool:
    if sys.stdout is not None:
        print("Instalando dependências:", ", ".join(pacotes))
    cmd = [sys.executable, "-m", "pip", "install", "--upgrade", *pacotes]
    if sys.prefix == sys.base_prefix:
        cmd.insert(4, "--user")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.stdout is None else 0
    if subprocess.run(cmd, creationflags=flags).returncode != 0:
        return False
    site.addsitedir(site.getusersitepackages())
    importlib.invalidate_caches()
    return True


if __name__ == "__main__":
    if sys.version_info < (3, 12) and sys.stdout is not None:
        print(f"Aviso: o projeto foi feito para Python 3.12 ou superior. Versão atual: {sys.version.split()[0]}")
    pendentes = faltando()
    if pendentes and (not instalar(pendentes) or faltando()):
        msg = "Não foi possível instalar: " + ", ".join(faltando()) + "\nVerifique se a rede da empresa permite acesso ao pypi.org."
        if sys.stdout is None:
            raise RuntimeError(msg)
        print(msg)
        input("Pressione Enter para fechar...")
        sys.exit(1)
    if sys.platform == "win32" and faltando(PACOTES_OCR):
        if not instalar(faltando(PACOTES_OCR)) and sys.stdout is not None:
            print("Aviso: pacotes do OCR do Windows não instalados. A busca funciona, mas sem OCR.")
    sys.path.insert(0, str(RAIZ))
    from extrator.ui.app import main

    sys.exit(main())
