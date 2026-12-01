from PySide6.QtCore import QAbstractListModel, QMimeData, QModelIndex, QSize, Qt, Signal
from PySide6.QtGui import QColor, QDragLeaveEvent, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QListView

from extrator.core.models import Motivo, PaginaEncontrada
from extrator.ui.render import ZM_MINI, Renderizador

MIME = "application/x-extrator-linhas"
TAM_ICONE = QSize(96, 132)


def motivo_texto(p: PaginaEncontrada) -> str:
    if p.motivo is Motivo.MATRICULA:
        return "matrícula exata"
    if p.motivo is Motivo.NOME:
        return f"nome com escore {p.escore:.0f}"
    return "incluída por duplex"


class ModeloPaginas(QAbstractListModel):
    def __init__(self, render: Renderizador, paginas: list[PaginaEncontrada], parent=None):
        super().__init__(parent)
        self.render = render
        self.itens = list(paginas)
        self._pix: dict[tuple, QPixmap] = {}
        self._vazio = QPixmap(TAM_ICONE)
        self._vazio.fill(QColor("#d0d0d0"))
        render.pronto.connect(self._ao_render)

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.itens)

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        p = self.itens[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return f"{p.arquivo.name}\npágina {p.pagina + 1}\n{motivo_texto(p)}"
        if role == Qt.ItemDataRole.DecorationRole:
            k = (str(p.arquivo), p.pagina)
            pix = self._pix.get(k)
            if pix is None:
                img = self.render.mini(p.arquivo, p.pagina)
                if img is None:
                    return self._vazio
                pix = self._pix[k] = QPixmap.fromImage(img).scaled(
                    TAM_ICONE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            return pix
        if role == Qt.ItemDataRole.ToolTipRole:
            return p.linha or motivo_texto(p)
        return None

    def _ao_render(self, k: tuple, _img) -> None:
        if k[2] != ZM_MINI:
            return
        for i, p in enumerate(self.itens):
            if str(p.arquivo) == k[0] and p.pagina == k[1]:
                idx = self.index(i)
                self.dataChanged.emit(idx, idx, [Qt.ItemDataRole.DecorationRole])

    def definir(self, itens: list[PaginaEncontrada]) -> None:
        self.beginResetModel()
        self.itens = list(itens)
        self.endResetModel()

    def flags(self, index: QModelIndex):
        base = super().flags(index)
        if index.isValid():
            return base | Qt.ItemFlag.ItemIsDragEnabled
        return base | Qt.ItemFlag.ItemIsDropEnabled

    def supportedDropActions(self):
        return Qt.DropAction.MoveAction

    def mimeTypes(self) -> list[str]:
        return [MIME]

    def mimeData(self, indexes) -> QMimeData:
        m = QMimeData()
        m.setData(MIME, ",".join(str(i.row()) for i in indexes).encode())
        return m


def mover(itens: list, linhas: list[int], destino: int) -> list:
    linhas = sorted(set(linhas))
    movidos = [itens[i] for i in linhas]
    restantes = [x for i, x in enumerate(itens) if i not in set(linhas)]
    pos = destino - sum(1 for i in linhas if i < destino)
    return restantes[:pos] + movidos + restantes[pos:]


class ListaMiniaturas(QListView):
    mover_pedido = Signal(list, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDropIndicatorShown(True)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setIconSize(TAM_ICONE)
        self.setSpacing(3)
        self.setUniformItemSizes(True)
        self.setWordWrap(True)
        self.setMinimumWidth(300)

    def linhas_selecionadas(self) -> list[int]:
        return sorted(i.row() for i in self.selectionModel().selectedRows())

    def dropEvent(self, e) -> None:
        if e.source() is not self:
            e.ignore()
            return
        idx = self.indexAt(e.position().toPoint())
        if not idx.isValid():
            destino = self.model().rowCount()
        else:
            ret = self.visualRect(idx)
            destino = idx.row() + (1 if e.position().y() > ret.center().y() else 0)
        linhas = self.linhas_selecionadas()
        e.setDropAction(Qt.DropAction.IgnoreAction)
        e.accept()
        super().dragLeaveEvent(QDragLeaveEvent())
        if linhas:
            self.mover_pedido.emit(linhas, destino)
