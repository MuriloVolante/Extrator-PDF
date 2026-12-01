import uuid
from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, Qt, QThread, Signal
from PySide6.QtGui import QKeySequence, QShortcut, QUndoCommand, QUndoStack
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSplitter, QVBoxLayout, QWidget,
)

from extrator.core.documento import gravar_pdf
from extrator.core.models import PaginaEncontrada
from extrator.ui.render import Renderizador
from extrator.ui.widgets.miniaturas import ListaMiniaturas, ModeloPaginas, mover
from extrator.ui.widgets.visualizador import Visualizador


class _ComandoLista(QUndoCommand):
    def __init__(self, tela: "TelaEditor", antes: list, depois: list, selecao: list, texto: str):
        super().__init__(texto)
        self.tela, self.antes, self.depois, self.selecao = tela, antes, depois, selecao

    def redo(self) -> None:
        self.tela._aplicar(self.depois, self.selecao)

    def undo(self) -> None:
        self.tela._aplicar(self.antes, self.selecao)


class _ThreadSalvar(QThread):
    terminou = Signal(str)

    def __init__(self, paginas: list[tuple[Path, int]], destino: Path, parent=None):
        super().__init__(parent)
        self.paginas, self.destino = paginas, destino

    def run(self) -> None:
        try:
            gravar_pdf(self.paginas, self.destino)
            self.terminou.emit("")
        except Exception as e:
            self.terminou.emit(f"{type(e).__name__}: {e}")


def _botao(texto: str, slot, dica: str = "") -> QPushButton:
    b = QPushButton(texto)
    b.clicked.connect(slot)
    if dica:
        b.setToolTip(dica)
    return b


class TelaEditor(QWidget):
    salvo = Signal(Path)
    descartado = Signal()
    continuar = Signal(bool)
    parar = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.render = Renderizador(self)
        self.modelo: ModeloPaginas | None = None
        self.pilha = QUndoStack(self)
        self.previa = False
        self._salvando: _ThreadSalvar | None = None

        self.lista = ListaMiniaturas()
        self.lista.mover_pedido.connect(self.mover)
        self.visual = Visualizador(self.render)
        self.visual.navegar.connect(self._navegar)
        self.rot_zoom = QLabel()
        self.visual.zoom_mudou.connect(lambda p: self.rot_zoom.setText(f"{p} %"))

        self.bt_desfazer = _botao("Desfazer", self.pilha.undo, "Ctrl+Z")
        self.bt_refazer = _botao("Refazer", self.pilha.redo, "Ctrl+Y")
        self.pilha.canUndoChanged.connect(self.bt_desfazer.setEnabled)
        self.pilha.canRedoChanged.connect(self.bt_refazer.setEnabled)
        barra_lista = QHBoxLayout()
        for b in (
            _botao("Remover", self.remover, "Delete"),
            _botao("Subir", lambda: self._deslocar(-1), "Ctrl+Seta para cima"),
            _botao("Descer", lambda: self._deslocar(1), "Ctrl+Seta para baixo"),
            self.bt_desfazer,
            self.bt_refazer,
        ):
            barra_lista.addWidget(b)
        col_lista = QWidget()
        lc = QVBoxLayout(col_lista)
        lc.setContentsMargins(0, 0, 0, 0)
        lc.addLayout(barra_lista)
        lc.addWidget(self.lista)

        barra_zoom = QHBoxLayout()
        for b in (
            _botao("-", self.visual.menos, "Ctrl+roda do mouse"),
            _botao("+", self.visual.mais, "Ctrl+roda do mouse"),
            _botao("Largura", lambda: self.visual.ajustar("largura")),
            _botao("Página", lambda: self.visual.ajustar("pagina")),
            _botao("100%", self.visual.cem),
        ):
            barra_zoom.addWidget(b)
        barra_zoom.addWidget(self.rot_zoom)
        barra_zoom.addStretch()
        col_visual = QWidget()
        lv = QVBoxLayout(col_visual)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addLayout(barra_zoom)
        lv.addWidget(self.visual)

        div = QSplitter()
        div.addWidget(col_lista)
        div.addWidget(col_visual)
        div.setStretchFactor(1, 1)
        div.setSizes([340, 900])

        self.nome = QLineEdit()
        self.destino = QLineEdit()
        bt_destino = _botao("...", self._escolher_destino)
        self.contador = QLabel()
        self.bt_salvar = _botao("Salvar", self.salvar)
        self.bt_descartar = _botao("Descartar", self.descartar)
        rodape = QHBoxLayout()
        rodape.addWidget(QLabel("Nome do arquivo"))
        rodape.addWidget(self.nome, 2)
        rodape.addWidget(QLabel("Destino"))
        rodape.addWidget(self.destino, 2)
        rodape.addWidget(bt_destino)
        rodape.addWidget(self.contador)
        rodape.addWidget(self.bt_salvar)
        rodape.addWidget(self.bt_descartar)

        self.faixa_previa = QWidget()
        self.faixa_previa.setStyleSheet("background:#fff4c2; color:#000;")
        self.rot_previa = QLabel()
        fp = QHBoxLayout(self.faixa_previa)
        fp.addWidget(self.rot_previa, 1)
        for texto, slot in (
            ("É o suficiente, parar a busca", self.parar.emit),
            ("Continuar buscando", lambda: self.continuar.emit(True)),
            ("Continuar sem perguntar de novo", lambda: self.continuar.emit(False)),
        ):
            fp.addWidget(_botao(texto, slot))
        self.faixa_previa.hide()
        self._editaveis = [col_lista.layout().itemAt(0).layout(), rodape]

        lay = QVBoxLayout(self)
        lay.addWidget(self.faixa_previa)
        lay.addWidget(div, 1)
        lay.addLayout(rodape)

        for tecla, slot in (
            (QKeySequence.StandardKey.Undo, self.pilha.undo),
            (QKeySequence.StandardKey.Redo, self.pilha.redo),
            (QKeySequence("Ctrl+Y"), self.pilha.redo),
            (QKeySequence.StandardKey.Delete, self.remover),
            (QKeySequence("Ctrl+Up"), lambda: self._deslocar(-1)),
            (QKeySequence("Ctrl+Down"), lambda: self._deslocar(1)),
        ):
            QShortcut(tecla, self, slot, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)

    def _definir_previa(self, previa: bool) -> None:
        self.previa = previa
        self.faixa_previa.setVisible(previa)
        for layout in self._editaveis:
            for i in range(layout.count()):
                w = layout.itemAt(i).widget()
                if w is not None:
                    w.setEnabled(not previa)
        self.lista.setDragEnabled(not previa)
        if not previa:
            self.bt_desfazer.setEnabled(self.pilha.canUndo())
            self.bt_refazer.setEnabled(self.pilha.canRedo())
            self._atualizar_contador()

    def mostrar_previa(self, paginas: list[PaginaEncontrada]) -> None:
        self.carregar(paginas, "", "")
        self.rot_previa.setText(
            f"Busca pausada. Encontrei {len(paginas)} páginas até agora. Confira e escolha se a busca continua."
        )
        self._definir_previa(True)

    def carregar(self, paginas: list[PaginaEncontrada], ultimo_nome: str, pasta_saida: str) -> None:
        self._definir_previa(False)
        self.fechar_render()
        self.render = Renderizador(self)
        self.visual.trocar_render(self.render)
        self.modelo = ModeloPaginas(self.render, paginas, self)
        self.lista.setModel(self.modelo)
        self.lista.selectionModel().currentChanged.connect(self._ao_mudar_atual)
        self.pilha.clear()
        self.nome.setText(ultimo_nome or f"{uuid.uuid4().hex[:8]}.pdf")
        self.destino.setText(pasta_saida)
        self.visual.modo = "pagina"
        self._atualizar_contador()
        if paginas:
            self.lista.setCurrentIndex(self.modelo.index(0))
        self.lista.setFocus()

    def itens(self) -> list[PaginaEncontrada]:
        return list(self.modelo.itens) if self.modelo else []

    def _atualizar_contador(self) -> None:
        n = len(self.itens())
        self.contador.setText(f"{n} páginas")
        self.bt_salvar.setEnabled(n > 0)

    def _aplicar(self, itens: list, selecao: list) -> None:
        atual = self.lista.currentIndex()
        atual_item = self.modelo.itens[atual.row()] if atual.isValid() and atual.row() < len(self.modelo.itens) else None
        self.modelo.definir(itens)
        sm = self.lista.selectionModel()
        primeira = None
        for i, p in enumerate(itens):
            if p in selecao:
                sm.select(self.modelo.index(i), QItemSelectionModel.SelectionFlag.Select)
                primeira = i if primeira is None else primeira
        if atual_item in itens:
            alvo = itens.index(atual_item)
        elif primeira is not None:
            alvo = primeira
        else:
            alvo = min(atual.row() if atual.isValid() else 0, len(itens) - 1)
        if alvo >= 0:
            sm.setCurrentIndex(self.modelo.index(alvo), QItemSelectionModel.SelectionFlag.NoUpdate)
            self._ao_mudar_atual(self.modelo.index(alvo))
        else:
            self.visual.limpar()
        self._atualizar_contador()

    def remover(self) -> None:
        if self.previa:
            return
        linhas = self.lista.linhas_selecionadas()
        if not linhas:
            return
        antes = self.itens()
        depois = [p for i, p in enumerate(antes) if i not in set(linhas)]
        self.pilha.push(_ComandoLista(self, antes, depois, [], f"Remover {len(linhas)} páginas"))

    def mover(self, linhas: list[int], destino: int) -> None:
        if self.previa:
            return
        antes = self.itens()
        depois = mover(antes, linhas, destino)
        if depois != antes:
            self.pilha.push(_ComandoLista(self, antes, depois, [antes[i] for i in linhas], "Reordenar"))

    def _deslocar(self, passo: int) -> None:
        linhas = self.lista.linhas_selecionadas()
        if not linhas:
            return
        destino = linhas[0] - 1 if passo < 0 else linhas[-1] + 2
        if destino < 0 or destino > len(self.itens()):
            return
        self.mover(linhas, destino)

    def _ao_mudar_atual(self, idx, _ant=None) -> None:
        if idx.isValid() and self.modelo:
            p = self.modelo.itens[idx.row()]
            self.visual.mostrar(p.arquivo, p.pagina)

    def _navegar(self, passo: int) -> None:
        if not self.modelo or not self.modelo.itens:
            return
        atual = self.lista.currentIndex().row()
        novo = min(max(atual + passo, 0), len(self.modelo.itens) - 1)
        self.lista.setCurrentIndex(self.modelo.index(novo))

    def _escolher_destino(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Destino", self.destino.text())
        if d:
            self.destino.setText(d)

    def caminho_saida(self) -> Path | None:
        nome = self.nome.text().strip()
        if not nome:
            return None
        if not nome.lower().endswith(".pdf"):
            nome += ".pdf"
        return Path(self.destino.text().strip()) / nome

    def salvar(self) -> None:
        destino = self.caminho_saida()
        if destino is None:
            QMessageBox.warning(self, "Salvar", "Informe o nome do arquivo.")
            return
        if any(c in destino.name for c in '<>:"/\\|?*'):
            QMessageBox.warning(self, "Salvar", 'O nome não pode conter < > : " / \\ | ? *')
            return
        if not destino.parent.is_dir():
            QMessageBox.warning(self, "Salvar", f"A pasta de destino não existe:\n{destino.parent}")
            return
        if destino.exists():
            QMessageBox.warning(self, "Salvar", f"Já existe um arquivo com esse nome:\n{destino}\n\nAltere o nome.")
            return
        self._habilitar(False)
        self.bt_salvar.setText("Salvando...")
        self._salvando = _ThreadSalvar([(p.arquivo, p.pagina) for p in self.itens()], destino, self)
        self._salvando.terminou.connect(lambda erro: self._salvou(destino, erro))
        self._salvando.start()

    def _habilitar(self, sim: bool) -> None:
        for w in (self.bt_salvar, self.bt_descartar, self.lista, self.nome, self.destino):
            w.setEnabled(sim)

    def _salvou(self, destino: Path, erro: str) -> None:
        self._salvando.wait()
        self._salvando = None
        self.bt_salvar.setText("Salvar")
        self._habilitar(True)
        if erro:
            QMessageBox.critical(self, "Salvar", f"Não foi possível salvar:\n{erro}")
            return
        self.fechar_render()
        self.salvo.emit(destino)

    def descartar(self) -> None:
        r = QMessageBox.question(self, "Descartar", "Descartar as páginas encontradas sem salvar?")
        if r == QMessageBox.StandardButton.Yes:
            self.fechar_render()
            self.descartado.emit()

    def fechar_render(self) -> None:
        if self.modelo:
            self.lista.setModel(None)
            self.modelo.deleteLater()
            self.modelo = None
        self.visual.limpar()
        self.render.fechar()
