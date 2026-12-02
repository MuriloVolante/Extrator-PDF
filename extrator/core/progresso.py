import time
from dataclasses import dataclass
from pathlib import Path

from extrator.core.filtros import Candidato

TAXA_INICIAL_LOCAL = 40e6
TAXA_INICIAL_NUVEM = 1.5e6
ALFA = 0.35


@dataclass
class _Arquivo:
    tamanho: int
    nuvem: bool
    fracao: float = 0.0
    inicio: float | None = None
    fim: bool = False
    debitado: bool = False


class Estimador:
    def __init__(self, candidatos: list[Candidato], workers: int, relogio=time.monotonic):
        self._relogio = relogio
        self.workers = max(1, workers)
        self.arquivos = {c.caminho: _Arquivo(c.tamanho, c.na_nuvem is not False) for c in candidatos}
        self.taxa = {False: TAXA_INICIAL_LOCAL, True: TAXA_INICIAL_NUVEM}
        self.medido = {False: False, True: False}
        self._ultimo_pct = 0.0
        self._ultima_eta: float | None = None

    @property
    def total(self) -> int:
        return sum(a.tamanho for a in self.arquivos.values() if not a.debitado)

    @property
    def feito(self) -> float:
        return sum(a.tamanho * a.fracao for a in self.arquivos.values() if not a.debitado)

    def debitar(self, caminho: Path) -> None:
        a = self.arquivos.get(caminho)
        if a:
            a.debitado = a.fim = True
            a.fracao = 1.0

    def avancar(self, caminho: Path, fracao: float) -> None:
        a = self.arquivos.get(caminho)
        if not a or a.fim:
            return
        if a.inicio is None:
            a.inicio = self._relogio()
        a.fracao = max(a.fracao, min(fracao, 1.0))

    def concluir(self, caminho: Path, medir: bool = True) -> None:
        a = self.arquivos.get(caminho)
        if not a or a.fim:
            return
        agora = self._relogio()
        a.fim, a.fracao = True, 1.0
        if medir and a.inicio is not None and agora > a.inicio and a.tamanho > 0:
            amostra = a.tamanho / (agora - a.inicio)
            if self.medido[a.nuvem]:
                self.taxa[a.nuvem] = ALFA * amostra + (1 - ALFA) * self.taxa[a.nuvem]
            else:
                self.taxa[a.nuvem] = amostra
                self.medido[a.nuvem] = True

    def deslocar(self, segundos: float) -> None:
        for a in self.arquivos.values():
            if a.inicio is not None and not a.fim:
                a.inicio += segundos

    def percentual(self) -> float:
        total = self.total
        pct = 100.0 if total == 0 else 100.0 * self.feito / total
        self._ultimo_pct = max(self._ultimo_pct, min(pct, 100.0))
        return self._ultimo_pct

    def restante_s(self) -> float:
        segundos = sum(
            a.tamanho * (1 - a.fracao) / self.taxa[a.nuvem] for a in self.arquivos.values() if not a.fim
        )
        return segundos / self.workers


def formatar_tempo(segundos: float) -> str:
    if segundos < 60:
        return "menos de 1 min"
    minutos = round(segundos / 60)
    if minutos < 60:
        return f"cerca de {minutos} min"
    return f"cerca de {minutos // 60} h {minutos % 60:02d} min"


def formatar_bytes(n: float) -> str:
    for unidade in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidade == "GB":
            return f"{n:.0f} {unidade}" if unidade == "B" else f"{n:.1f} {unidade}"
        n /= 1024
    return f"{n:.1f} GB"
