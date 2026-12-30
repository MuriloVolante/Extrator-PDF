import html
import logging
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar, QPushButton, QVBoxLayout, QWidget

from extrator.core.busca import executar_busca, indexar
from extrator.core.filtros import Varredura
from extrator.core.indice import Indice
from extrator.core.models import ConfigBusca, Origem, PaginaEncontrada, ResultadoArquivo
from extrator.core.progresso import Estimador, formatar_tempo

log = logging.getLogger(__name__)

ORIGEM_TEXTO = {
    Origem.INDICE: "índice",
    Origem.LOCAL: "disco local",
    Origem.NUVEM: "nuvem",
    Origem.DESCONHECIDA: "estado desconhecido",
}


def aplicar_prioridade(baixa: bool) -> None:
    try:
        import psutil

        p = psutil.Process()
        if sys.platform == "win32":
            p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if baixa else psutil.NORMAL_PRIORITY_CLASS)
        elif baixa:
            p.nice(10)
    except Exception as e:
        log.warning("Prioridade não aplicada: %s", e)


class ThreadBusca(QThread):
    resultado = Signal(object)
    falha = Signal(str)
    pausou = Signal(list)

    def __init__(
        self, varredura: Varredura, cfg: ConfigBusca, indice: Indice | None, prioridade_baixa: bool,
        perguntar: bool, so_indexar: bool = False, parent=None,
    ):
        super().__init__(parent)
        self.so_indexar = so_indexar
        self.varredura, self.cfg, self.indice, self.prioridade_baixa = varredura, cfg, indice, prioridade_baixa
        self.perguntar = perguntar
        self.cancelar = threading.Event()
        self.pausa = threading.Event()
        self.resultados: list[ResultadoArquivo] = []
        self._avancos: dict[Path, float] = {}
        self._concluidos: dict[Path, ResultadoArquivo] = {}
        self._parciais: dict[Path, list[PaginaEncontrada]] = {}
        self._trava = threading.Lock()

    def _ao_resultado(self, r: ResultadoArquivo) -> None:
        with self._trava:
            self._concluidos[r.arquivo] = r
        self.resultado.emit(r)

    def _ao_grupo(self, arquivo: Path | None, paginas: list[PaginaEncontrada]) -> None:
        with self._trava:
            if arquivo is not None:
                self._parciais[arquivo] = paginas
            if not self.perguntar or self.cancelar.is_set() or self.pausa.is_set():
                return
            self.pausa.set()
            todas = [p for r in self._concluidos.values() for p in r.paginas]
            todas += [p for a, ps in self._parciais.items() if a not in self._concluidos for p in ps]
        todas.sort(key=lambda p: (str(p.arquivo).lower(), p.pagina))
        self.pausou.emit(todas)

    def _avanco(self, caminho: Path, fracao: float) -> None:
        with self._trava:
            self._avancos[caminho] = fracao

    def tomar_avancos(self) -> dict[Path, float]:
        with self._trava:
            d, self._avancos = self._avancos, {}
        return d

    def run(self) -> None:
        if self.prioridade_baixa:
            aplicar_prioridade(True)
        try:
            if self.so_indexar:
                self.resultados = indexar(
                    self.varredura.candidatos, self.cfg.usar_ocr, self.cfg.max_workers, self.cancelar, self.indice,
                    self._ao_resultado, self._avanco, self.pausa,
                )
                return
            self.resultados = executar_busca(
                self.varredura.candidatos, self.cfg, self.cancelar, self._ao_resultado, self.indice, self._avanco,
                self.pausa, self._ao_grupo,
            )
        except Exception as e:
            log.exception("Falha na busca")
            self.falha.emit(f"{type(e).__name__}: {e}")
        finally:
            if self.prioridade_baixa:
                aplicar_prioridade(False)


class TelaProgresso(QWidget):
    concluido = Signal(list, bool)
    pausou = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.barra = QProgressBar(minimum=0, maximum=1000, textVisible=False)
        self.pct = QLabel("0,0 %")
        self.eta = QLabel()
        self.contadores = QLabel()
        self.atual = QLabel()
        self.atual.setWordWrap(True)
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setMaximumBlockCount(5000)
        self.bt_cancelar = QPushButton("Cancelar")
        self.bt_cancelar.clicked.connect(self._cancelar)

        l1 = QHBoxLayout()
        l1.addWidget(self.barra, 1)
        l1.addWidget(self.pct)
        lay = QVBoxLayout(self)
        lay.addLayout(l1)
        lay.addWidget(self.eta)
        lay.addWidget(self.contadores)
        lay.addWidget(self.atual)
        lay.addWidget(self.log, 1)
        lay.addWidget(self.bt_cancelar)

        self._timer = QTimer(self, interval=250)
        self._timer.timeout.connect(self._tick)
        self.thread: ThreadBusca | None = None
        self.so_indexar = False

    @property
    def rodando(self) -> bool:
        return self.thread is not None and self.thread.isRunning()

    def iniciar(
        self, varredura: Varredura, cfg: ConfigBusca, indice: Indice | None, prioridade_baixa: bool,
        perguntar: bool = True, so_indexar: bool = False,
    ) -> None:
        self.so_indexar = so_indexar
        self.est = Estimador(varredura.candidatos, cfg.max_workers)
        self.origem = {c.caminho: c for c in varredura.candidatos}
        self.em_andamento: dict[Path, float] = {}
        self.n_total = len(varredura.candidatos)
        self.n_feitos = self.n_erros = self.n_paginas = 0
        self.log.clear()
        for p, motivo in varredura.fora_da_faixa:
            self._linha(f"[descartado] {p.name}: {motivo}")
        self.barra.setValue(0)
        self.bt_cancelar.setEnabled(True)
        self.bt_cancelar.setText("Cancelar")
        self.thread = ThreadBusca(varredura, cfg, indice, prioridade_baixa, perguntar, so_indexar, self)
        self._inicio_pausa: float | None = None
        self.thread.pausou.connect(self._pausou)
        self.thread.resultado.connect(self._resultado)
        self.thread.falha.connect(lambda m: self._linha(f"[falha geral] {m}", erro=True))
        self.thread.finished.connect(self._fim)
        self.thread.start()
        self._timer.start()
        self._tick()

    def _linha(self, texto: str, erro: bool = False) -> None:
        t = html.escape(texto)
        self.log.appendHtml(f'<span style="color:#b00020">{t}</span>' if erro else t)

    def _resultado(self, r: ResultadoArquivo) -> None:
        self.em_andamento.pop(r.arquivo, None)
        if r.origem is Origem.INDICE:
            self.est.debitar(r.arquivo)
        else:
            self.est.concluir(r.arquivo, medir=not (r.erro or r.cancelado))
        if r.cancelado and not r.paginas:
            return
        self.n_feitos += 1
        self.n_paginas += r.total_paginas if self.so_indexar else len(r.paginas)
        origem = ORIGEM_TEXTO[r.origem]
        if r.erro:
            self.n_erros += 1
            self._linha(f"[erro] {r.arquivo.name} ({origem}): {r.erro}", erro=True)
        else:
            detalhes = []
            if r.segundos_download:
                detalhes.append(f"download {r.segundos_download:.0f} s")
            if r.origem is not Origem.INDICE:
                detalhes.append(f"leitura {r.segundos_leitura:.0f} s")
            if r.paginas_ocr:
                detalhes.append(f"OCR em {r.paginas_ocr} páginas")
            if r.paginas_reaproveitadas:
                detalhes.append(f"{r.paginas_reaproveitadas} páginas reaproveitadas do índice")
            if r.cancelado:
                detalhes.append("busca interrompida neste arquivo")
            sufixo = f" ({', '.join(detalhes)})" if detalhes else ""
            if not self.so_indexar:
                self._linha(f"[{origem}] {r.arquivo.name}: {len(r.paginas)} páginas{sufixo}")
            elif r.origem is Origem.INDICE:
                self._linha(f"[índice] {r.arquivo.name}: já estava no índice")
            else:
                self._linha(f"[{origem}] {r.arquivo.name}: {r.total_paginas} páginas indexadas{sufixo}")

    def _tick(self) -> None:
        if self.thread is None:
            return
        for caminho, fracao in self.thread.tomar_avancos().items():
            self.est.avancar(caminho, fracao)
            self.em_andamento[caminho] = fracao
        pct = self.est.percentual()
        self.barra.setValue(round(pct * 10))
        self.pct.setText(f"{pct:.1f} %".replace(".", ","))
        if self.rodando:
            seg = self.est.restante_s()
            ajuste = "" if any(self.est.medido.values()) else ", ainda sem medição"
            self.eta.setText(f"Tempo restante estimado: {formatar_tempo(seg)}{ajuste}")
        self.contadores.setText(
            f"Arquivos: {self.n_feitos}/{self.n_total} | "
            f"{'Páginas indexadas' if self.so_indexar else 'Páginas encontradas'}: {self.n_paginas} | Com erro: {self.n_erros}"
        )
        if self.em_andamento:
            partes = []
            for caminho, fracao in list(self.em_andamento.items())[:4]:
                c = self.origem.get(caminho)
                estado = "nuvem" if c and c.na_nuvem else ("disco local" if c and c.na_nuvem is False else "estado desconhecido")
                partes.append(f"{caminho.name} ({estado}, {fracao * 100:.0f}%)")
            self.atual.setText("Processando: " + "; ".join(partes))
        else:
            self.atual.setText("")

    def _pausou(self, paginas: list) -> None:
        self._inicio_pausa = time.monotonic()
        self._timer.stop()
        self.eta.setText("Pausado: aguardando você conferir as páginas encontradas.")
        self.pausou.emit(paginas)

    def continuar(self, perguntar: bool) -> None:
        if self._inicio_pausa is not None:
            self.est.deslocar(time.monotonic() - self._inicio_pausa)
            self._inicio_pausa = None
        self.thread.perguntar = perguntar
        self._timer.start()
        self.thread.pausa.clear()

    def parar(self) -> None:
        self._inicio_pausa = None
        self._timer.start()
        self._cancelar()

    def _cancelar(self) -> None:
        if self.rodando:
            self.thread.cancelar.set()
            self.bt_cancelar.setEnabled(False)
            self.bt_cancelar.setText("Cancelando, aguardando o arquivo atual...")

    def cancelar_e_esperar(self) -> None:
        if self.rodando:
            self.thread.cancelar.set()
            self.thread.wait()

    def _fim(self) -> None:
        self._tick()
        self._timer.stop()
        cancelado = self.thread.cancelar.is_set()
        self.eta.setText("Cancelado." if cancelado else "Concluído.")
        self.bt_cancelar.setEnabled(False)
        self.bt_cancelar.setText("Cancelado" if cancelado else "Concluído")
        self.atual.setText("")
        self.concluido.emit(self.thread.resultados, cancelado)
