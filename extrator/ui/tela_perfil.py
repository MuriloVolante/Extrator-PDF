import sys
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from extrator.core.indice import Indice
from extrator.core.perfil import Perfil
from extrator.core.progresso import formatar_bytes

RAIZ = Path(__file__).resolve().parents[2]


class TelaPerfil(QWidget):
    concluido = Signal()

    def __init__(self, indice: Indice, parent=None):
        super().__init__(parent)
        self.indice = indice
        self.perfil: Perfil | None = None

        self.nome = QLineEdit()
        self.matricula = QLineEdit()
        self.modo = QComboBox()
        self.modo.addItems(["Exata (95%)", "Aproximada"])
        self.limiar = QSpinBox(minimum=50, maximum=100, suffix=" %")
        self.modo.currentIndexChanged.connect(lambda i: self.limiar.setEnabled(i == 1))
        self.duplex = QCheckBox("Incluir a página seguinte (verso) de cada página encontrada")
        self.filtro = QLineEdit()
        self.filtro.setPlaceholderText("vazio = todos os arquivos")
        self.workers = QSpinBox(minimum=1, maximum=16)
        self.saida = QLineEdit()
        bt_saida = QPushButton("Escolher...")
        bt_saida.clicked.connect(self._escolher_saida)
        linha_saida = QHBoxLayout()
        linha_saida.addWidget(self.saida)
        linha_saida.addWidget(bt_saida)
        self.ultima_pasta = QLabel()
        self.ultimo_nome = QLabel()
        for lb in (self.ultima_pasta, self.ultimo_nome):
            lb.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.prioridade = QCheckBox("Aplicar prioridade baixa ao processo durante a busca")
        self.usar_indice = QCheckBox("Usar índice")
        self.pausar = QCheckBox("Pausar a busca ao encontrar um grupo de páginas, para eu conferir")
        self.usar_ocr = QCheckBox("Usar OCR do Windows nas páginas sem texto (lento na primeira leitura de cada arquivo)")
        self.devolver = QCheckBox("Devolver à nuvem os arquivos baixados pela busca (experimental)")

        form = QFormLayout()
        form.addRow("Nome do funcionário", self.nome)
        form.addRow("Matrícula", self.matricula)
        form.addRow("Modo de busca do nome", self.modo)
        form.addRow("Limiar da aproximada", self.limiar)
        form.addRow("Duplex", self.duplex)
        form.addRow("Filtro por nome do arquivo", self.filtro)
        form.addRow("Arquivos em paralelo", self.workers)
        form.addRow("Pasta de saída", linha_saida)
        form.addRow("Última pasta pesquisada", self.ultima_pasta)
        form.addRow("Último arquivo salvo", self.ultimo_nome)
        form.addRow("", self.prioridade)
        form.addRow("", self.usar_indice)
        form.addRow("", self.usar_ocr)
        form.addRow("", self.pausar)
        form.addRow("", self.devolver)

        grupo_idx = QGroupBox("Índice")
        self.info_indice = QLabel()
        bt_limpar = QPushButton("Remover entradas de arquivos que não existem mais")
        bt_limpar.clicked.connect(self._limpar_orfaos)
        li = QVBoxLayout(grupo_idx)
        li.addWidget(self.info_indice)
        li.addWidget(bt_limpar, alignment=Qt.AlignmentFlag.AlignLeft)

        grupo_atalho = QGroupBox("Abrir sem o VS Code")
        alvo_atalho = f'"{Path(sys.executable).with_name("pythonw.exe")}" "{RAIZ / "iniciar.pyw"}"'
        campo_atalho = QLineEdit(alvo_atalho, readOnly=True)
        bt_copiar = QPushButton("Copiar")
        bt_copiar.clicked.connect(lambda: QApplication.clipboard().setText(alvo_atalho))
        la = QVBoxLayout(grupo_atalho)
        la.addWidget(QLabel(
            "Área de trabalho > botão direito > Novo > Atalho > cole o texto abaixo > Avançar > nome \"Extrator\" > Concluir.\n"
            "Depois, botão direito no atalho > Mostrar mais opções > Fixar na barra de tarefas."
        ))
        linha_atalho = QHBoxLayout()
        linha_atalho.addWidget(campo_atalho)
        linha_atalho.addWidget(bt_copiar)
        la.addLayout(linha_atalho)

        self.bt_continuar = QPushButton("Ir para a busca")
        self.bt_continuar.setDefault(True)
        self.bt_continuar.clicked.connect(self._continuar)

        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(grupo_idx)
        lay.addWidget(grupo_atalho)
        lay.addStretch()
        lay.addWidget(self.bt_continuar, alignment=Qt.AlignmentFlag.AlignRight)

    def carregar(self, perfil: Perfil) -> None:
        self.perfil = perfil
        self.nome.setText(perfil.nome)
        self.matricula.setText(perfil.matricula)
        self.modo.setCurrentIndex(0 if perfil.exata else 1)
        self.limiar.setValue(perfil.limiar_aproximada)
        self.limiar.setEnabled(not perfil.exata)
        self.duplex.setChecked(perfil.duplex)
        self.filtro.setText(perfil.filtro_nome)
        self.workers.setValue(perfil.max_workers)
        self.saida.setText(perfil.pasta_saida)
        self.ultima_pasta.setText(perfil.ultima_pasta or "-")
        self.ultimo_nome.setText(perfil.ultimo_nome_arquivo or "-")
        self.prioridade.setChecked(perfil.prioridade_baixa)
        self.usar_indice.setChecked(perfil.usar_indice)
        self.usar_ocr.setChecked(perfil.usar_ocr)
        self.pausar.setChecked(perfil.pausar_ao_encontrar)
        self.devolver.setChecked(perfil.devolver_nuvem)
        self._atualizar_indice()
        self.nome.setFocus()

    def _atualizar_indice(self) -> None:
        try:
            e = self.indice.estatisticas()
            self.info_indice.setText(
                f"{e['arquivos']} arquivos, {e['paginas']} páginas, {formatar_bytes(e['bytes'])} em {self.indice.caminho}"
            )
        except Exception as erro:
            self.info_indice.setText(f"Índice indisponível: {erro}")

    def _limpar_orfaos(self) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            n = self.indice.limpar_orfaos()
        finally:
            QApplication.restoreOverrideCursor()
        self._atualizar_indice()
        QMessageBox.information(self, "Índice", f"{n} entradas removidas.")

    def _escolher_saida(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Pasta de saída", self.saida.text())
        if d:
            self.saida.setText(d)

    def preencher(self, p: Perfil) -> None:
        p.nome = self.nome.text().strip()
        p.matricula = self.matricula.text().strip()
        p.exata = self.modo.currentIndex() == 0
        p.limiar_aproximada = self.limiar.value()
        p.duplex = self.duplex.isChecked()
        p.filtro_nome = self.filtro.text().strip()
        p.max_workers = self.workers.value()
        p.pasta_saida = self.saida.text().strip()
        p.prioridade_baixa = self.prioridade.isChecked()
        p.usar_indice = self.usar_indice.isChecked()
        p.usar_ocr = self.usar_ocr.isChecked()
        p.pausar_ao_encontrar = self.pausar.isChecked()
        p.devolver_nuvem = self.devolver.isChecked()

    def _continuar(self) -> None:
        self.preencher(self.perfil)
        erros = self.perfil.validar()
        if erros:
            QMessageBox.warning(self, "Perfil", "\n".join(erros))
            return
        self.concluido.emit()
