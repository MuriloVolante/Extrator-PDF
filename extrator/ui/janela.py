import logging
import sys
from pathlib import Path

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMainWindow, QMessageBox, QStackedWidget

from extrator.core import onedrive, perfil as mod_perfil
from extrator.core.filtros import Varredura
from extrator.core.indice import Indice
from extrator.core.models import ConfigBusca
from extrator.ui.tela_busca import TelaBusca
from extrator.ui.tela_editor import TelaEditor
from extrator.ui.tela_perfil import TelaPerfil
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

        self.tela_perfil = TelaPerfil(self.indice)
        self.tela_busca = TelaBusca(self.indice)
        self.tela_progresso = TelaProgresso()
        self.tela_editor = TelaEditor()
        self.pilha = QStackedWidget()
        for t in (self.tela_perfil, self.tela_busca, self.tela_progresso, self.tela_editor):
            self.pilha.addWidget(t)
        self.setCentralWidget(self.pilha)

        barra = self.addToolBar("Principal")
        barra.setMovable(False)
        self.acao_perfil = QAction("Perfil", self)
        self.acao_perfil.triggered.connect(self.ir_perfil)
        barra.addAction(self.acao_perfil)

        self.tela_perfil.concluido.connect(self._perfil_ok)
        self.tela_busca.editar_perfil.connect(self.ir_perfil)
        self.tela_busca.buscar.connect(self._buscar)
        self.tela_progresso.concluido.connect(self._busca_concluida)
        self.tela_progresso.pausou.connect(self._pausou)
        self.tela_editor.continuar.connect(self._continuar)
        self.tela_editor.parar.connect(self._parar)
        self.tela_editor.salvo.connect(self._salvo)
        self.tela_editor.descartado.connect(self.ir_busca)
        self.ir_perfil()

    def _salvar_perfil(self) -> None:
        try:
            mod_perfil.salvar(self.perfil, self.caminho_perfil)
        except OSError as e:
            QMessageBox.warning(self, "Perfil", f"Não foi possível gravar o perfil:\n{e}")

    def _ocupado(self) -> bool:
        return self.pilha.currentWidget() in (self.tela_progresso, self.tela_editor)

    def ir_perfil(self) -> None:
        if self._ocupado():
            QMessageBox.information(self, "Perfil", "Termine ou descarte a busca atual antes de editar o perfil.")
            return
        self.tela_perfil.carregar(self.perfil)
        self.pilha.setCurrentWidget(self.tela_perfil)

    def ir_busca(self) -> None:
        self.tela_busca.carregar(self.perfil)
        self.pilha.setCurrentWidget(self.tela_busca)

    def _perfil_ok(self) -> None:
        self._salvar_perfil()
        self.ir_busca()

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

    def _busca_concluida(self, resultados: list, cancelado: bool) -> None:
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
