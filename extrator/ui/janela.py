import logging
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMessageBox, QStackedWidget

from extrator.core import onedrive, perfil as mod_perfil
from extrator.core.filtros import Varredura, varrer
from extrator.core.indice import Indice, chave as _chave
from extrator.core.models import ConfigBusca, Funcionario, Origem
from extrator.core.progresso import formatar_bytes
from extrator.ui.tela_busca import TelaBusca
from extrator.ui.tela_config import DialogoConfig
from extrator.ui.tela_editor import TelaEditor
from extrator.ui.tela_progresso import TelaProgresso

log = logging.getLogger(__name__)


class Janela(QMainWindow):
    def __init__(self, caminho_perfil: Path = mod_perfil.CAMINHO_PADRAO, indice: Indice | None = None):
        super().__init__()
        self.setWindowTitle("Extrator de Papeletas")
        self.resize(1280, 820)
        self.caminho_perfil = caminho_perfil
        self.perfil = mod_perfil.carregar(caminho_perfil)
        self.indice = indice or Indice()
        self.varredura: Varredura | None = None

        self.tela_busca = TelaBusca(self.indice)
        self.tela_progresso = TelaProgresso()
        self.tela_editor = TelaEditor()
        self.pilha = QStackedWidget()
        for t in (self.tela_busca, self.tela_progresso, self.tela_editor):
            self.pilha.addWidget(t)
        self.setCentralWidget(self.pilha)

        barra = self.addToolBar("Principal")
        barra.setMovable(False)
        self.acao_config = QAction("Configurações", self)
        self.acao_config.triggered.connect(self.abrir_config)
        self.acao_indexar = QAction("Carregar índices", self)
        self.acao_indexar.setToolTip("Lê todos os PDFs de uma pasta e grava o texto no índice, sem buscar nada")
        self.acao_indexar.triggered.connect(self.carregar_indices)
        self.acoes = (self.acao_config, self.acao_indexar, self.tela_busca.acao_diag)
        for a in self.acoes:
            barra.addAction(a)

        self.tela_busca.buscar.connect(self._buscar)
        self.tela_progresso.concluido.connect(self._busca_concluida)
        self.tela_progresso.pausou.connect(self._pausou)
        self.tela_editor.continuar.connect(self._continuar)
        self.tela_editor.parar.connect(self._parar)
        self.tela_editor.salvo.connect(self._salvo)
        self.tela_editor.descartado.connect(self.ir_busca)
        self.pilha.currentChanged.connect(lambda _: self._atualizar_acoes())
        self.ir_busca()

    def _salvar_perfil(self) -> None:
        try:
            mod_perfil.salvar(self.perfil, self.caminho_perfil)
        except OSError as e:
            QMessageBox.warning(self, "Perfil", f"Não foi possível gravar o perfil:\n{e}")

    def _ocupado(self) -> bool:
        return self.pilha.currentWidget() in (self.tela_progresso, self.tela_editor)

    def _atualizar_acoes(self) -> None:
        livre = not self._ocupado()
        for a in (self.acao_config, self.acao_indexar):
            a.setEnabled(livre)
        if self.tela_busca.acao_diag.text() == "Diagnosticar página":
            self.tela_busca.acao_diag.setEnabled(livre)

    def ir_busca(self) -> None:
        self.tela_busca.carregar(self.perfil)
        self.pilha.setCurrentWidget(self.tela_busca)

    def abrir_config(self) -> None:
        if self._ocupado():
            return
        self.tela_busca.preencher()
        if DialogoConfig(self.perfil, self.indice, self).exec():
            self._salvar_perfil()
            self.ir_busca()

    def carregar_indices(self) -> None:
        if self._ocupado():
            return
        self.tela_busca.preencher()
        self._salvar_perfil()
        p = self.perfil
        d = QFileDialog.getExistingDirectory(self, "Pasta para carregar no índice", p.ultima_pasta or str(Path.home()))
        if not d:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            v = varrer(Path(d), "", "", False)
            ja = self.indice.indexados(((c.caminho, c.tamanho, c.mtime_ns) for c in v.candidatos), p.usar_ocr)
        except OSError as e:
            QMessageBox.warning(self, "Carregar índices", f"Erro ao listar a pasta:\n{e}")
            return
        finally:
            QApplication.restoreOverrideCursor()
        if not v.candidatos:
            QMessageBox.information(self, "Carregar índices", "Nenhum PDF nesta pasta.")
            return
        faltam = [c for c in v.candidatos if _chave(c.caminho) not in ja]
        if not faltam:
            QMessageBox.information(self, "Carregar índices", f"Os {len(v.candidatos)} PDFs desta pasta já estão no índice.")
            return
        na_nuvem = sum(1 for c in faltam if c.na_nuvem)
        texto = (
            f"{d}\n\n{len(v.candidatos)} PDFs, {formatar_bytes(v.total_bytes)}\n"
            f"Já no índice: {len(v.candidatos) - len(faltam)}\n"
            f"A ler: {len(faltam)}, {formatar_bytes(sum(c.tamanho for c in faltam))}"
            + (f" ({na_nuvem} na nuvem, serão baixados)" if na_nuvem else "")
            + f"\nOCR: {'ligado' if p.usar_ocr else 'desligado'}\n\nIniciar?"
        )
        if QMessageBox.question(self, "Carregar índices", texto) != QMessageBox.StandardButton.Yes:
            return
        v.candidatos = faltam
        cfg = ConfigBusca(Path(d), Funcionario(matricula="0"), max_workers=p.max_workers, usar_ocr=p.usar_ocr)
        self.varredura = v
        self.pilha.setCurrentWidget(self.tela_progresso)
        self.tela_progresso.iniciar(v, cfg, self.indice, p.prioridade_baixa, False, so_indexar=True)

    def _buscar(self, varredura: Varredura) -> None:
        self._salvar_perfil()
        p = self.perfil
        cfg = ConfigBusca(
            Path(p.ultima_pasta), p.funcionario(), p.exata, p.limiar_aproximada, p.duplex,
            p.filtro_nome, p.filtro_faixa, p.max_workers, p.usar_ocr,
        )
        self.varredura = varredura
        self.pilha.setCurrentWidget(self.tela_progresso)
        self.tela_progresso.iniciar(
            varredura, cfg, self.indice if p.usar_indice else None, p.prioridade_baixa, p.pausar_ao_encontrar
        )

    def _pausou(self, paginas: list) -> None:
        self.tela_editor.mostrar_previa(paginas)
        self.pilha.setCurrentWidget(self.tela_editor)

    def _continuar(self, perguntar: bool) -> None:
        self.tela_editor.fechar_render()
        self.pilha.setCurrentWidget(self.tela_progresso)
        self.tela_progresso.continuar(perguntar)

    def _parar(self) -> None:
        self.tela_editor.fechar_render()
        self.pilha.setCurrentWidget(self.tela_progresso)
        self.tela_progresso.parar()

    def _indexacao_concluida(self, resultados: list, cancelado: bool) -> None:
        gravados = self.indice.indexados(
            ((c.caminho, c.tamanho, c.mtime_ns) for c in self.varredura.candidatos), self.perfil.usar_ocr
        )
        completos = [r for r in resultados if r.origem is not Origem.INDICE and not r.erro and not r.cancelado]
        lidos = [r for r in completos if _chave(r.arquivo) in gravados]
        erros = [r for r in resultados if r.erro]
        msg = (
            ("Indexação cancelada." if cancelado else "Indexação concluída.")
            + f"\n{len(lidos)} arquivos lidos, {sum(r.total_paginas for r in lidos)} páginas gravadas no índice."
        )
        if len(lidos) < len(completos):
            msg += f"\n{len(completos) - len(lidos)} arquivos foram lidos mas não gravados no índice. Veja o extrator.log."
        if erros:
            msg += f"\n{len(erros)} arquivos com erro:\n" + "\n".join(f"{r.arquivo.name}: {r.erro}" for r in erros[:10])
        if self.perfil.devolver_nuvem:
            msg += "\n\n" + self._devolver_nuvem()
        QMessageBox.information(self, "Carregar índices", msg)
        self.ir_busca()

    def _busca_concluida(self, resultados: list, cancelado: bool) -> None:
        if self.tela_progresso.so_indexar:
            self._indexacao_concluida(resultados, cancelado)
            return
        paginas = [pg for r in resultados for pg in r.paginas]
        erros = [r for r in resultados if r.erro]
        if not paginas:
            msg = "Busca cancelada." if cancelado else "Nenhuma página encontrada."
            if erros:
                msg += f"\n{len(erros)} arquivos com erro. Veja o log antes de voltar."
            QMessageBox.information(self, "Busca", msg)
            self.ir_busca()
            return
        if erros:
            QMessageBox.warning(self, "Busca", f"{len(erros)} arquivos com erro não foram lidos:\n"
                                + "\n".join(f"{r.arquivo.name}: {r.erro}" for r in erros[:10]))
        self.tela_editor.carregar(paginas, self.perfil.ultimo_nome_arquivo, self.perfil.pasta_saida)
        self.pilha.setCurrentWidget(self.tela_editor)

    def _salvo(self, destino: Path) -> None:
        self.perfil.ultimo_nome_arquivo = destino.name
        self.perfil.pasta_saida = str(destino.parent)
        self._salvar_perfil()
        msg = f"Arquivo salvo:\n{destino}"
        if self.perfil.devolver_nuvem:
            msg += "\n\n" + self._devolver_nuvem()
        QMessageBox.information(self, "Salvo", msg)
        self.ir_busca()

    def _devolver_nuvem(self) -> str:
        if sys.platform != "win32" or not self.varredura:
            return "Devolução à nuvem: não disponível neste sistema."
        feitos = falhas = 0
        for c in self.varredura.candidatos:
            if not c.na_nuvem or onedrive.estado(c.caminho) is not False:
                continue
            try:
                r = onedrive.devolver_a_nuvem(c.caminho)
                log.info("Devolver à nuvem: %s: %s", c.caminho, r)
                feitos += 1
            except Exception as e:
                log.warning("Devolver à nuvem falhou: %s: %s", c.caminho, e)
                falhas += 1
        return f"Devolução à nuvem: {feitos} arquivos marcados, {falhas} falhas."

    def closeEvent(self, e) -> None:
        if self.tela_progresso.rodando:
            if QMessageBox.question(self, "Sair", "Há uma busca em andamento. Cancelar e sair?") != QMessageBox.StandardButton.Yes:
                e.ignore()
                return
            self.tela_progresso.cancelar_e_esperar()
        self.tela_busca.encerrar()
        self.tela_editor.fechar_render()
        self.indice.fechar()
        super().closeEvent(e)
