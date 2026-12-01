from pathlib import Path

from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from extrator.core.filtros import Varredura, varrer
from extrator.core.indice import Indice
from extrator.core.perfil import Perfil
from extrator.core.progresso import formatar_bytes


class _ThreadVarredura(QThread):
    pronta = Signal(object, object, int)

    def __init__(self, params: tuple, indice: Indice | None, parent=None):
        super().__init__(parent)
        self.params, self.indice = params, indice

    def run(self) -> None:
        pasta, filtro, matr, faixa = self.params
        try:
            v = varrer(Path(pasta), filtro, matr, faixa)
            n_idx = 0
            if self.indice is not None:
                n_idx = len(self.indice.indexados((c.caminho, c.tamanho, c.mtime_ns) for c in v.candidatos))
            self.pronta.emit(self.params, v, n_idx)
        except Exception as e:
            self.pronta.emit(self.params, e, 0)


class TelaBusca(QWidget):
    editar_perfil = Signal()
    buscar = Signal(object)

    def __init__(self, indice: Indice, parent=None):
        super().__init__(parent)
        self.indice = indice
        self.perfil: Perfil | None = None
        self.pasta = ""
        self.varredura: Varredura | None = None
        self._params_varredura = None
        self._threads: list[QThread] = []

        self.resumo = QLabel()
        bt_editar = QPushButton("Editar perfil")
        bt_editar.clicked.connect(self.editar_perfil)
        l1 = QHBoxLayout()
        l1.addWidget(self.resumo, 1)
        l1.addWidget(bt_editar)

        self.rotulo_pasta = QLabel("Nenhuma pasta selecionada")
        self.rotulo_pasta.setWordWrap(True)
        bt_pasta = QPushButton("Selecionar pasta")
        bt_pasta.clicked.connect(self._selecionar_pasta)
        l2 = QHBoxLayout()
        l2.addWidget(bt_pasta)
        l2.addWidget(self.rotulo_pasta, 1)

        self.filtro = QLineEdit()
        self.filtro.setPlaceholderText("Filtro por nome do arquivo (vazio = todos)")
        self.faixa = QCheckBox("Descartar arquivos cuja faixa de matrícula no nome não inclui a matrícula")
        self.previa = QLabel()
        self.previa.setWordWrap(True)
        self.bt_buscar = QPushButton("Buscar")
        self.bt_buscar.setDefault(True)
        self.bt_buscar.clicked.connect(self._buscar)

        self._debounce = QTimer(self, singleShot=True, interval=400)
        self._debounce.timeout.connect(self._atualizar_previa)
        self.filtro.textChanged.connect(lambda _: self._agendar())
        self.faixa.toggled.connect(lambda _: self._agendar())

        lay = QVBoxLayout(self)
        lay.addLayout(l1)
        lay.addLayout(l2)
        lay.addWidget(QLabel("Filtro por nome do arquivo"))
        lay.addWidget(self.filtro)
        lay.addWidget(self.faixa)
        lay.addWidget(self.previa)
        lay.addStretch()
        lay.addWidget(self.bt_buscar)

    def carregar(self, perfil: Perfil) -> None:
        self.perfil = perfil
        partes = [x for x in (perfil.nome, perfil.matricula and f"matrícula {perfil.matricula}") if x]
        modo = "exata" if perfil.exata else f"aproximada {perfil.limiar_aproximada}%"
        extras = [modo, "duplex" if perfil.duplex else "simplex", "com índice" if perfil.usar_indice else "sem índice"]
        self.resumo.setText(" | ".join([" ".join(partes)] + extras))
        self.pasta = perfil.ultima_pasta
        self.rotulo_pasta.setText(self.pasta or "Nenhuma pasta selecionada")
        self.filtro.blockSignals(True)
        self.faixa.blockSignals(True)
        self.filtro.setText(perfil.filtro_nome)
        self.faixa.setChecked(perfil.filtro_faixa)
        self.filtro.blockSignals(False)
        self.faixa.blockSignals(False)
        self._atualizar_previa()

    def _params(self) -> tuple:
        matr = self.perfil.funcionario().matricula_limpa if self.perfil else ""
        return (self.pasta, self.filtro.text().strip(), matr, self.faixa.isChecked())

    def _agendar(self) -> None:
        self.bt_buscar.setEnabled(False)
        self._debounce.start()

    def _selecionar_pasta(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Pasta das papeletas", self.pasta or str(Path.home()))
        if not d or d == self.pasta:
            return
        self.pasta = d
        self.rotulo_pasta.setText(d)
        r = QMessageBox.question(
            self, "Filtro", f"Pasta alterada.\nFiltro atual: \"{self.filtro.text() or '(vazio)'}\"\n\nQuer ajustar o filtro antes de buscar?"
        )
        self._atualizar_previa()
        if r == QMessageBox.StandardButton.Yes:
            self.filtro.setFocus()
            self.filtro.selectAll()

    def _atualizar_previa(self) -> None:
        self.bt_buscar.setEnabled(False)
        if not self.pasta:
            self.previa.setText("Selecione a pasta das papeletas.")
            return
        if not Path(self.pasta).is_dir():
            self.previa.setText("A pasta selecionada não existe.")
            return
        self.previa.setText("Contando arquivos...")
        t = _ThreadVarredura(self._params(), self.indice if self.perfil.usar_indice else None, self)
        t.pronta.connect(self._previa_pronta)
        t.finished.connect(lambda: self._threads.remove(t))
        self._threads.append(t)
        t.start()

    def _previa_pronta(self, params, v, n_idx: int) -> None:
        if params != self._params():
            return
        if isinstance(v, Exception):
            self.previa.setText(f"Erro ao listar a pasta: {v}")
            return
        self.varredura, self._params_varredura = v, params
        linhas = [
            f"{len(v.candidatos)} arquivos candidatos, {formatar_bytes(v.total_bytes)}",
            f"Na nuvem: {v.qtd_nuvem} | Locais: {v.qtd_local}"
            + (f" | Estado desconhecido: {v.qtd_desconhecido}" if v.qtd_desconhecido else ""),
        ]
        if self.perfil.usar_indice:
            linhas.append(f"Já no índice (não serão abertos): {n_idx}")
        linhas.append(f"Fora do filtro: {v.fora_do_filtro} | Fora da faixa de matrícula: {len(v.fora_da_faixa)}")
        self.previa.setText("\n".join(linhas))
        self.previa.setToolTip("\n".join(f"{p.name}: {m}" for p, m in v.fora_da_faixa))
        self.bt_buscar.setEnabled(bool(v.candidatos))

    def _buscar(self) -> None:
        if not self.varredura or self._params_varredura != self._params():
            return
        self.perfil.ultima_pasta = self.pasta
        self.perfil.filtro_nome = self.filtro.text().strip()
        self.perfil.filtro_faixa = self.faixa.isChecked()
        self.buscar.emit(self.varredura)

    def encerrar(self) -> None:
        for t in list(self._threads):
            t.wait()
