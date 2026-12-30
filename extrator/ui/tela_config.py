import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from extrator.core.indice import Indice
from extrator.core.perfil import Perfil
from extrator.core.progresso import formatar_bytes

RAIZ = Path(__file__).resolve().parents[2]


class DialogoConfig(QDialog):
    def __init__(self, perfil: Perfil, indice: Indice, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configurações")
        self.resize(720, 420)
        self.perfil, self.indice = perfil, indice

        self.limiar = QSpinBox(minimum=50, maximum=100, suffix=" %")
        self.workers = QSpinBox(minimum=1, maximum=16)
        self.usar_indice = QCheckBox("Usar índice")
        self.usar_ocr = QCheckBox("Usar OCR do Windows nas páginas sem texto (lento na primeira leitura de cada arquivo)")
        self.pausar = QCheckBox("Pausar a busca ao encontrar um grupo de páginas, para eu conferir")
        self.prioridade = QCheckBox("Aplicar prioridade baixa ao processo durante a busca")
        aba_busca = QWidget()
        fb = QFormLayout(aba_busca)
        fb.addRow("Limiar da busca aproximada", self.limiar)
        fb.addRow("Arquivos em paralelo", self.workers)
        for w in (self.usar_indice, self.usar_ocr, self.pausar, self.prioridade):
            fb.addRow("", w)

        self.saida = QLineEdit()
        bt_saida = QPushButton("Escolher...")
        bt_saida.clicked.connect(self._escolher_saida)
        linha_saida = QHBoxLayout()
        linha_saida.addWidget(self.saida)
        linha_saida.addWidget(bt_saida)
        self.devolver = QCheckBox("Devolver à nuvem os arquivos baixados pela busca ou pela indexação (experimental)")
        ultimo = QLabel(perfil.ultimo_nome_arquivo or "-")
        ultimo.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        aba_arquivos = QWidget()
        fa = QFormLayout(aba_arquivos)
        fa.addRow("Pasta de saída padrão", linha_saida)
        fa.addRow("Último arquivo salvo", ultimo)
        fa.addRow("", self.devolver)

        self.info_indice = QLabel()
        self.info_indice.setWordWrap(True)
        self.info_indice.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        bt_limpar = QPushButton("Remover entradas de arquivos que não existem mais")
        bt_limpar.clicked.connect(self._limpar_orfaos)
        aba_indice = QWidget()
        li = QVBoxLayout(aba_indice)
        li.addWidget(self.info_indice)
        li.addWidget(bt_limpar, alignment=Qt.AlignmentFlag.AlignLeft)
        li.addStretch()

        alvo_atalho = f'"{Path(sys.executable).with_name("pythonw.exe")}" "{RAIZ / "iniciar.pyw"}"'
        campo_atalho = QLineEdit(alvo_atalho, readOnly=True)
        bt_copiar = QPushButton("Copiar")
        bt_copiar.clicked.connect(lambda: QApplication.clipboard().setText(alvo_atalho))
        aba_atalho = QWidget()
        la = QVBoxLayout(aba_atalho)
        la.addWidget(QLabel(
            "Área de trabalho > botão direito > Novo > Atalho > cole o texto abaixo > Avançar > nome \"Extrator\" > Concluir.\n"
            "Depois, botão direito no atalho > Mostrar mais opções > Fixar na barra de tarefas."
        ))
        linha_atalho = QHBoxLayout()
        linha_atalho.addWidget(campo_atalho)
        linha_atalho.addWidget(bt_copiar)
        la.addLayout(linha_atalho)
        la.addStretch()

        self.abas = QTabWidget()
        self.abas.addTab(aba_busca, "Busca")
        self.abas.addTab(aba_arquivos, "Arquivos")
        self.abas.addTab(aba_indice, "Índice")
        self.abas.addTab(aba_atalho, "Atalho")
        botoes = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        botoes.accepted.connect(self.accept)
        botoes.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(self.abas)
        lay.addWidget(botoes)

        self.limiar.setValue(perfil.limiar_aproximada)
        self.workers.setValue(perfil.max_workers)
        self.usar_indice.setChecked(perfil.usar_indice)
        self.usar_ocr.setChecked(perfil.usar_ocr)
        self.pausar.setChecked(perfil.pausar_ao_encontrar)
        self.prioridade.setChecked(perfil.prioridade_baixa)
        self.saida.setText(perfil.pasta_saida)
        self.devolver.setChecked(perfil.devolver_nuvem)
        self._atualizar_indice()

    def _atualizar_indice(self) -> None:
        try:
            e = self.indice.estatisticas()
            self.info_indice.setText(
                f"{e['arquivos']} arquivos, {e['paginas']} páginas, {formatar_bytes(e['bytes'])}\n{self.indice.caminho}"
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

    def accept(self) -> None:
        p = self.perfil
        p.limiar_aproximada = self.limiar.value()
        p.max_workers = self.workers.value()
        p.usar_indice = self.usar_indice.isChecked()
        p.usar_ocr = self.usar_ocr.isChecked()
        p.pausar_ao_encontrar = self.pausar.isChecked()
        p.prioridade_baixa = self.prioridade.isChecked()
        p.pasta_saida = self.saida.text().strip()
        p.devolver_nuvem = self.devolver.isChecked()
        super().accept()
