from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QGraphicsPixmapItem, QGraphicsScene, QGraphicsView

from extrator.ui.render import ZOOM_MINI, Renderizador

ZOOM_MIN, ZOOM_MAX = 0.1, 4.0


class Visualizador(QGraphicsView):
    navegar = Signal(int)
    zoom_mudou = Signal(int)

    def __init__(self, render: Renderizador, parent=None):
        super().__init__(parent)
        self.render = render
        self.setScene(QGraphicsScene(self))
        self.item = QGraphicsPixmapItem()
        self.item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.scene().addItem(self.item)
        self.setBackgroundBrush(QColor("#808080"))
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.atual: tuple[Path, int] | None = None
        self.zoom = 1.0
        self.modo: str | None = "pagina"
        self._zoom_pix = 1.0
        self._timer = QTimer(self, singleShot=True, interval=150)
        self._timer.timeout.connect(self._pedir)
        render.pronto.connect(self._ao_render)

    def trocar_render(self, render: Renderizador) -> None:
        self.render.pronto.disconnect(self._ao_render)
        self.render = render
        render.pronto.connect(self._ao_render)
        self.limpar()

    def limpar(self) -> None:
        self.atual = None
        self.item.setPixmap(QPixmap())

    def _escala_100(self) -> float:
        return self.logicalDpiX() / 72

    def percentual(self) -> int:
        return round(100 * self.zoom / self._escala_100())

    def mostrar(self, caminho: Path, pagina: int) -> None:
        self.atual = (caminho, pagina)
        self._aplicar_modo()
        self._pedir()

    def _aplicar_modo(self) -> bool:
        if not self.atual or not self.modo:
            return False
        tam = self.render.tamanhos.get((str(self.atual[0]), self.atual[1]))
        if not tam:
            return False
        vw = max(self.viewport().width() - 24, 50)
        vh = max(self.viewport().height() - 24, 50)
        z = vw / tam[0] if self.modo == "largura" else min(vw / tam[0], vh / tam[1])
        self.zoom = min(max(z, ZOOM_MIN), ZOOM_MAX)
        return True

    def _zoom_render(self) -> float:
        return round(self.zoom * self.devicePixelRatioF(), 2)

    def _pedir(self) -> None:
        if not self.atual:
            return
        caminho, pagina = self.atual
        img = self.render.obter(caminho, pagina, self._zoom_render(), prioridade=10)
        if img is not None:
            self._exibir(img, self._zoom_render())
            return
        mini = self.render.mini(caminho, pagina)
        if mini is not None:
            self._exibir(mini, ZOOM_MINI)

    def _exibir(self, img, zoom_img: float) -> None:
        self.item.setPixmap(QPixmap.fromImage(img))
        self._zoom_pix = zoom_img
        self._reescalar()

    def _reescalar(self) -> None:
        self.item.setScale(self.zoom / self._zoom_pix)
        self.scene().setSceneRect(self.item.sceneBoundingRect())
        self.zoom_mudou.emit(self.percentual())

    def _ao_render(self, k: tuple, img) -> None:
        if not self.atual or k[0] != str(self.atual[0]) or k[1] != self.atual[1]:
            return
        alvo = Renderizador.chave(Path(), 0, self._zoom_render())[2]
        if self.modo and self._aplicar_modo():
            alvo = Renderizador.chave(Path(), 0, self._zoom_render())[2]
            if k[2] != alvo:
                self._pedir()
                return
        if k[2] == alvo or self.item.pixmap().isNull():
            self._exibir(img, k[2] / 1000)

    def definir_zoom(self, z: float) -> None:
        self.modo = None
        self.zoom = min(max(z, ZOOM_MIN), ZOOM_MAX)
        if not self.item.pixmap().isNull():
            self._reescalar()
        self._timer.start()

    def mais(self) -> None:
        self.definir_zoom(self.zoom * 1.2)

    def menos(self) -> None:
        self.definir_zoom(self.zoom / 1.2)

    def cem(self) -> None:
        self.definir_zoom(self._escala_100())

    def ajustar(self, modo: str) -> None:
        self.modo = modo
        if self._aplicar_modo():
            self.definir_zoom_mantendo_modo()

    def definir_zoom_mantendo_modo(self) -> None:
        modo = self.modo
        self.definir_zoom(self.zoom)
        self.modo = modo

    def wheelEvent(self, e) -> None:
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.mais() if e.angleDelta().y() > 0 else self.menos()
            e.accept()
            return
        super().wheelEvent(e)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if self.modo and self._aplicar_modo():
            self.definir_zoom_mantendo_modo()

    def keyPressEvent(self, e) -> None:
        passo = {
            Qt.Key.Key_PageDown: 1, Qt.Key.Key_Right: 1, Qt.Key.Key_Space: 1,
            Qt.Key.Key_PageUp: -1, Qt.Key.Key_Left: -1, Qt.Key.Key_Backspace: -1,
        }.get(e.key())
        if passo:
            self.navegar.emit(passo)
            return
        super().keyPressEvent(e)
