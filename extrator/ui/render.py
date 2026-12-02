import threading
from collections import OrderedDict
from pathlib import Path

import pymupdf
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QImage

from extrator.core.documento import TRAVA_PDF

ZOOM_MINI = 0.22
LIMITE_CACHE_BYTES = 300 * 1024 * 1024
ZM_MINI = max(1, round(ZOOM_MINI * 1000))


class _Tarefa(QRunnable):
    def __init__(self, dono: "Renderizador", chave: tuple):
        super().__init__()
        self.dono, self.chave = dono, chave

    def run(self) -> None:
        caminho, pagina, zm = self.chave
        z = zm / 1000
        try:
            with TRAVA_PDF:
                if self.dono.fechado:
                    return
                doc = self.dono._docs.get(caminho)
                if doc is None:
                    doc = self.dono._docs[caminho] = pymupdf.open(caminho)
                pg = doc[pagina]
                tamanho = (pg.rect.width, pg.rect.height)
                pix = pg.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
                img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
        except Exception as e:
            self.dono._concluir(self.chave, None, None, f"{type(e).__name__}: {e}")
            return
        self.dono._concluir(self.chave, img, tamanho, "")


class Renderizador(QObject):
    pronto = Signal(object, QImage)
    falhou = Signal(object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.fechado = False
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)
        self._docs: dict[str, pymupdf.Document] = {}
        self._minis: dict[tuple, QImage] = {}
        self._cache: OrderedDict[tuple, QImage] = OrderedDict()
        self._bytes = 0
        self._pendentes: set[tuple] = set()
        self._trava = threading.Lock()
        self.tamanhos: dict[tuple[str, int], tuple[float, float]] = {}

    @staticmethod
    def chave(caminho: Path, pagina: int, zoom: float) -> tuple:
        return (str(caminho), pagina, max(1, round(zoom * 1000)))

    def obter(self, caminho: Path, pagina: int, zoom: float, prioridade: int = 0) -> QImage | None:
        k = self.chave(caminho, pagina, zoom)
        with self._trava:
            img = self._minis.get(k) or self._cache.get(k)
            if img is not None:
                if k in self._cache:
                    self._cache.move_to_end(k)
                return img
            if k in self._pendentes or self.fechado:
                return None
            self._pendentes.add(k)
        self._pool.start(_Tarefa(self, k), prioridade)
        return None

    def mini(self, caminho: Path, pagina: int) -> QImage | None:
        return self.obter(caminho, pagina, ZOOM_MINI)

    def _concluir(self, k: tuple, img: QImage | None, tamanho, erro: str) -> None:
        with self._trava:
            self._pendentes.discard(k)
            if img is not None:
                self.tamanhos[(k[0], k[1])] = tamanho
                if k[2] == ZM_MINI:
                    self._minis[k] = img
                else:
                    self._cache[k] = img
                    self._bytes += img.sizeInBytes()
                    while self._bytes > LIMITE_CACHE_BYTES and len(self._cache) > 1:
                        _, velho = self._cache.popitem(last=False)
                        self._bytes -= velho.sizeInBytes()
        if img is None:
            self.falhou.emit(k, erro)
        else:
            self.pronto.emit(k, img)

    def fechar(self) -> None:
        self.fechado = True
        self._pool.clear()
        self._pool.waitForDone()
        with TRAVA_PDF:
            for d in self._docs.values():
                d.close()
            self._docs.clear()
