from pathlib import Path

from extrator.core.filtros import Candidato
from extrator.core.progresso import Estimador, formatar_tempo


class Relogio:
    t = 0.0

    def __call__(self):
        return self.t


def c(nome, tam, nuvem):
    return Candidato(Path(nome), tam, 0, 0x400000 if nuvem else 0)


def test_percentual_nao_regride_e_debito():
    r = Relogio()
    e = Estimador([c("a", 100, False), c("b", 300, True), c("idx", 600, True)], workers=1, relogio=r)
    e.avancar(Path("a"), 0.5)
    p1 = e.percentual()
    assert round(p1, 1) == 5.0
    e.debitar(Path("idx"))
    p2 = e.percentual()
    assert p2 > p1 and round(p2, 1) == 12.5
    e.avancar(Path("a"), 0.2)
    assert e.percentual() == p2


def test_taxas_separadas_e_correcao():
    r = Relogio()
    e = Estimador([c("l", 100e6, False), c("n1", 10e6, True), c("n2", 10e6, True)], workers=1, relogio=r)
    eta0 = e.restante_s()
    e.avancar(Path("n1"), 0.0)
    r.t = 1.0
    e.concluir(Path("n1"))
    assert e.taxa[True] == 10e6
    assert e.restante_s() < eta0
    e.avancar(Path("l"), 0.0)
    r.t = 2.0
    e.concluir(Path("l"))
    assert e.taxa[False] == 100e6 and e.taxa[True] == 10e6


def test_formatar_tempo():
    assert formatar_tempo(30) == "menos de 1 min"
    assert formatar_tempo(3900) == "cerca de 1 h 05 min"
