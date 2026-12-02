import os
import threading
from collections.abc import Sequence
from pathlib import Path

import pymupdf

TRAVA_PDF = threading.RLock()


def gravar_pdf(paginas: Sequence[tuple[Path, int]], destino: Path) -> int:
    destino = Path(destino)
    if not paginas:
        raise ValueError("Nenhuma página para salvar.")
    if destino.exists():
        raise FileExistsError(f"Já existe um arquivo com esse nome: {destino}")
    tmp = destino.with_name(destino.name + ".tmp")
    fontes: dict[Path, pymupdf.Document] = {}
    with TRAVA_PDF:
        saida = pymupdf.open()
        try:
            for caminho, idx in paginas:
                src = fontes.get(caminho)
                if src is None:
                    src = fontes[caminho] = pymupdf.open(caminho)
                if not 0 <= idx < len(src):
                    raise IndexError(f"Página {idx + 1} não existe em {Path(caminho).name}")
                saida.insert_pdf(src, from_page=idx, to_page=idx)
            if len(saida) != len(paginas):
                raise RuntimeError(f"PDF montado com {len(saida)} páginas, esperado {len(paginas)}")
            saida.save(tmp, garbage=3, deflate=True)
        finally:
            saida.close()
            for d in fontes.values():
                d.close()
    os.replace(tmp, destino)
    return len(paginas)
