from pathlib import Path

from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFontDatabase
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QInputDialog,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from extrator.core.busca import Alvo, diagnosticar
from extrator.core.models import ConfigBusca, Funcionario

from extrator.core.filtros import Varredura, varrer
from extrator.core.indice import Indice
from extrator.core.perfil import Perfil
from extrator.core.progresso import formatar_bytes


class _ThreadVarredura(QThread):
    pronta = Signal(object, object, int)

    def __init__(self, params: tuple, indice: Indice | None, com_ocr: bool, parent=None):
        super().__init__(parent)
        self.params, self.indice, self.com_ocr = params, indice, com_ocr

    def run(self) -> None:
        pasta, filtro, matr, faixa = self.params
        try:
            v = varrer(Path(pasta), filtro, matr, faixa)
            n_idx = 0
            if self.indice is not None:
                n_idx = len(
                    self.indice.indexados(((c.caminho, c.tamanho, c.mtime_ns) for c in v.candidatos), self.com_ocr)
                )
            self.pronta.emit(self.params, v, n_idx)
        except Exception as e:
            self.pronta.emit(self.params, e, 0)


class _ThreadDiagnostico(QThread):
    pronto = Signal(str)

    def __init__(self, caminho: Path, pagina: int, alvo: Alvo, parent=None):
        super().__init__(parent)
        self.caminho, self.pagina, self.alvo = caminho, pagina, alvo

    def run(self) -> None:
        try:
            self.pronto.emit(diagnosticar(self.caminho, self.pagina, self.alvo))
        except Exception as e:
            self.pronto.emit(f"Erro ao ler o arquivo: {type(e).__name__}: {e}")


class TelaBusca(QWidget):
    buscar = Signal(object)

    def __init__(self, indice: Indice, parent=None):
        super().__init__(parent)
        self.indice = indice
        self.perfil: Perfil | None = None
        self.pasta = ""
        self.varredura: Varredura | None = None
        self._params_varredura = None
        self._threads: list[QThread] = []

        self.nome = QLineEdit()
        self.matricula = QLineEdit()
        self.modo = QComboBox()
        self.modo.addItems(["Exata (95%)", "Aproximada"])
        self.duplex = QCheckBox("Duplex: incluir a página seguinte (verso) de cada página encontrada")
        self.resumo = QLabel()
        self.resumo.setStyleSheet("color: #666666")
        grupo_func = QGroupBox("Funcionário")
        fg = QFormLayout(grupo_func)
        fg.addRow("Nome", self.nome)
        fg.addRow("Matrícula", self.matricula)
        fg.addRow("Busca do nome", self.modo)
        fg.addRow("", self.duplex)
        fg.addRow("", self.resumo)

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
        self.lista_arquivos = QListWidget()
        self.lista_arquivos.setToolTip("Duplo clique usa o nome do arquivo como filtro")
        self.lista_arquivos.itemDoubleClicked.connect(lambda it: self.filtro.setText(it.data(256)))
        self.acao_diag = QAction("Diagnosticar página", self)
        self.acao_diag.setToolTip("Mostra o texto que o programa lê de uma página e por que ela casa ou não com o funcionário")
        self.acao_diag.triggered.connect(self._diagnosticar)
        self.bt_buscar = QPushButton("Buscar")
        self.bt_buscar.setDefault(True)
        self.bt_buscar.clicked.connect(self._buscar)

        self._debounce = QTimer(self, singleShot=True, interval=400)
        self._debounce.timeout.connect(self._atualizar_previa)
        self.filtro.textChanged.connect(lambda _: self._agendar())
        self.faixa.toggled.connect(lambda _: self._agendar())
        self.matricula.textChanged.connect(lambda _: self._agendar())

        lay = QVBoxLayout(self)
        lay.addWidget(grupo_func)
        lay.addLayout(l2)
        lay.addWidget(QLabel("Filtro por nome do arquivo"))
        lay.addWidget(self.filtro)
        lay.addWidget(self.faixa)
        lay.addWidget(self.previa)
        lay.addWidget(QLabel("PDFs na pasta (em cinza: fora do filtro ou da faixa; duplo clique usa o nome como filtro)"))
        lay.addWidget(self.lista_arquivos, 1)
        lay.addWidget(self.bt_buscar)

    def carregar(self, perfil: Perfil) -> None:
        self.perfil = perfil
        for w in (self.filtro, self.faixa, self.matricula):
            w.blockSignals(True)
        self.nome.setText(perfil.nome)
        self.matricula.setText(perfil.matricula)
        self.modo.setCurrentIndex(0 if perfil.exata else 1)
        self.duplex.setChecked(perfil.duplex)
        self.filtro.setText(perfil.filtro_nome)
        self.faixa.setChecked(perfil.filtro_faixa)
        for w in (self.filtro, self.faixa, self.matricula):
            w.blockSignals(False)
        self.modo.setItemText(1, f"Aproximada ({perfil.limiar_aproximada}%)")
        self.resumo.setText(" | ".join([
            "com índice" if perfil.usar_indice else "sem índice",
            "com OCR" if perfil.usar_ocr else "sem OCR",
            f"{perfil.max_workers} arquivos em paralelo",
            "pausa ao encontrar" if perfil.pausar_ao_encontrar else "sem pausa",
        ]) + "  (Configurações para alterar)")
        self.pasta = perfil.ultima_pasta
        self.rotulo_pasta.setText(self.pasta or "Nenhuma pasta selecionada")
        self._atualizar_previa()

    def preencher(self) -> None:
        p = self.perfil
        p.nome = self.nome.text().strip()
        p.matricula = self.matricula.text().strip()
        p.exata = self.modo.currentIndex() == 0
        p.duplex = self.duplex.isChecked()
        p.ultima_pasta = self.pasta
        p.filtro_nome = self.filtro.text().strip()
        p.filtro_faixa = self.faixa.isChecked()

    def _params(self) -> tuple:
        matr = Funcionario("x", self.matricula.text()).matricula_limpa
        return (self.pasta, self.filtro.text().strip(), matr, self.faixa.isChecked())

    def _estado_buscar(self, habilitado: bool, dica: str) -> None:
        self.bt_buscar.setEnabled(habilitado)
        self.bt_buscar.setToolTip(dica)

    def _agendar(self) -> None:
        self._estado_buscar(False, "Atualizando a contagem de arquivos...")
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
        if not self.pasta:
            self.previa.setText("Selecione a pasta das papeletas.")
            self._estado_buscar(False, "Selecione a pasta das papeletas.")
            return
        if not Path(self.pasta).is_dir():
            self.previa.setText("A pasta selecionada não existe.")
            self._estado_buscar(False, "A pasta selecionada não existe. Selecione outra.")
            return
        self.previa.setText("Contando arquivos...")
        self._estado_buscar(False, "Contando arquivos...")
        self.lista_arquivos.clear()
        t = _ThreadVarredura(
            self._params(), self.indice if self.perfil.usar_indice else None, self.perfil.usar_ocr, self
        )
        t.pronta.connect(self._previa_pronta)
        t.finished.connect(lambda: self._threads.remove(t))
        self._threads.append(t)
        t.start()

    def _previa_pronta(self, params, v, n_idx: int) -> None:
        if params != self._params():
            return
        if isinstance(v, Exception):
            self.previa.setText(f"Erro ao listar a pasta: {v}")
            self._estado_buscar(False, f"Erro ao listar a pasta: {v}")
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
        candidatos = {c.caminho for c in v.candidatos}
        motivos = {p: f"Descartado pela faixa: {m}. Para incluir, desmarque a opção da faixa." for p, m in v.fora_da_faixa}
        filtro = params[1]
        self.lista_arquivos.clear()
        for p in v.todos:
            try:
                nome = str(p.relative_to(self.pasta))
            except ValueError:
                nome = p.name
            it = QListWidgetItem(nome)
            it.setData(256, p.stem)
            if p in candidatos:
                it.setToolTip("Será pesquisado. Duplo clique usa o nome como filtro.")
            else:
                it.setForeground(QColor("#888888"))
                it.setToolTip(motivos.get(p, f'Fora do filtro: o nome não contém "{filtro}".'))
            self.lista_arquivos.addItem(it)
        if v.candidatos:
            self._estado_buscar(True, f"Pesquisar em {len(v.candidatos)} arquivos.")
            return
        if not v.todos:
            dica = "Nenhum PDF nesta pasta."
        else:
            partes = []
            if v.fora_do_filtro:
                partes.append(f'{v.fora_do_filtro} com nome que não contém o filtro "{filtro}": altere ou apague o filtro')
            if v.fora_da_faixa:
                partes.append(
                    f"{len(v.fora_da_faixa)} descartados porque a faixa de matrícula no nome do arquivo não inclui "
                    f"a matrícula {params[2]}: desmarque \"Descartar arquivos cuja faixa...\" para incluir"
                )
            dica = "Nenhum arquivo para pesquisar.\n" + "\n".join(partes)
        self._estado_buscar(False, dica)

    def _buscar(self) -> None:
        if not self.varredura or self._params_varredura != self._params():
            return
        self.preencher()
        erros = self.perfil.validar()
        if erros:
            QMessageBox.warning(self, "Busca", "\n".join(erros))
            return
        self.buscar.emit(self.varredura)

    def _diagnosticar(self) -> None:
        arq, _ = QFileDialog.getOpenFileName(self, "PDF para diagnosticar", self.pasta or str(Path.home()), "PDF (*.pdf)")
        if not arq:
            return
        pagina, ok = QInputDialog.getInt(self, "Página", "Número da página:", 1, 1, 100000)
        if not ok:
            return
        self.preencher()
        p = self.perfil
        try:
            cfg = ConfigBusca(
                Path(self.pasta or "."), p.funcionario(), p.exata, p.limiar_aproximada, p.duplex, usar_ocr=p.usar_ocr
            )
        except ValueError as e:
            QMessageBox.warning(self, "Diagnóstico", str(e))
            return
        self.acao_diag.setEnabled(False)
        self.acao_diag.setText("Diagnosticando (pode baixar da nuvem e fazer OCR)...")
        t = _ThreadDiagnostico(Path(arq), pagina - 1, Alvo.de(cfg), self)
        t.pronto.connect(self._mostrar_diagnostico)
        t.finished.connect(lambda: self._threads.remove(t))
        self._threads.append(t)
        t.start()

    def _mostrar_diagnostico(self, texto: str) -> None:
        self.acao_diag.setEnabled(True)
        self.acao_diag.setText("Diagnosticar página")
        d = QDialog(self)
        d.setWindowTitle("Diagnóstico")
        d.resize(900, 650)
        caixa = QPlainTextEdit(texto, readOnly=True)
        caixa.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        copiar = QPushButton("Copiar")
        copiar.clicked.connect(lambda: QApplication.clipboard().setText(texto))
        lay = QVBoxLayout(d)
        lay.addWidget(caixa)
        lay.addWidget(copiar)
        d.exec()

    def encerrar(self) -> None:
        for t in list(self._threads):
            t.wait()
