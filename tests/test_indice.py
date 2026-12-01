import threading

import pytest

from extrator.core import busca
from extrator.core.filtros import varrer
from extrator.core.indice import Indice
from extrator.core.models import ConfigBusca, Funcionario, Origem


@pytest.fixture
def indice(tmp_path):
    i = Indice(tmp_path / "dados" / "indice.db")
    yield i
    i.fechar()


def test_gravar_localizar_textos(indice, tmp_path):
    arq = tmp_path / "x.pdf"
    aid = indice.gravar(arq, 10, 20, ["pagina um 1234", "pagina dois"])
    assert indice.localizar(arq, 10, 20) == aid
    assert indice.localizar(arq, 11, 20) is None
    assert indice.localizar(arq, 10, 21) is None
    assert indice.textos(aid) == ["pagina um 1234", "pagina dois"]
    assert [p for _, p in indice.buscar_termo("1234")] == [0]
    aid2 = indice.gravar(arq, 11, 21, ["nova"])
    assert indice.textos(aid2) == ["nova"]
    assert indice.estatisticas()["paginas"] == 1
    assert indice.estatisticas()["arquivos"] == 1


def test_migracao_idempotente(tmp_path):
    caminho = tmp_path / "i.db"
    Indice(caminho).fechar()
    i = Indice(caminho)
    assert i.estatisticas()["arquivos"] == 0
    i.fechar()


def test_limpar_orfaos(indice, pdf, tmp_path):
    p = pdf("a.pdf", ["x"])
    indice.gravar(p, 1, 1, ["x"])
    indice.gravar(tmp_path / "sumiu.pdf", 1, 1, ["y"])
    assert indice.limpar_orfaos() == 1
    assert indice.estatisticas()["arquivos"] == 1
    assert indice.buscar_termo("y") == []


def test_segunda_busca_nao_abre_arquivo(indice, pdf, tmp_path, monkeypatch):
    pasta = tmp_path / "papeletas"
    pasta.mkdir()
    for n in range(3):
        (pasta / f"f{n}.pdf").write_bytes((pdf(f"tmp{n}.pdf", ["MARCOS PEREIRA SOUZA", "verso", f"OUTRO {n}"])).read_bytes())
    aberturas = {"pdf": 0, "leitura": 0}
    abrir_real, hidratar_real = busca.pymupdf.open, busca._hidratar

    def abrir(*a, **k):
        aberturas["pdf"] += 1
        return abrir_real(*a, **k)

    def hidratar(*a, **k):
        aberturas["leitura"] += 1
        return hidratar_real(*a, **k)

    monkeypatch.setattr(busca.pymupdf, "open", abrir)
    monkeypatch.setattr(busca, "_hidratar", hidratar)

    cands = varrer(pasta).candidatos
    cfg = ConfigBusca(pasta, Funcionario("Marcos Pereira Souza"))
    r1 = busca.executar_busca(cands, cfg, threading.Event(), indice=indice)
    assert aberturas["pdf"] == 3
    assert all(r.origem is not Origem.INDICE for r in r1)

    aberturas.update(pdf=0, leitura=0)
    cfg2 = ConfigBusca(pasta, Funcionario("", "9999"), duplex=True)
    r2 = busca.executar_busca(varrer(pasta).candidatos, ConfigBusca(pasta, Funcionario("Marcos Pereira Souza")), threading.Event(), indice=indice)
    r3 = busca.executar_busca(varrer(pasta).candidatos, cfg2, threading.Event(), indice=indice)
    assert aberturas == {"pdf": 0, "leitura": 0}
    assert all(r.origem is Origem.INDICE for r in r2 + r3)
    assert [[p.pagina for p in r.paginas] for r in r2] == [[p.pagina for p in r.paginas] for r in r1]
    assert all(r.paginas == [] for r in r3)


def test_arquivo_alterado_e_reindexado(indice, pdf, tmp_path):
    p = pdf("a.pdf", ["5555"])
    cfg = ConfigBusca(tmp_path, Funcionario("", "5555"))
    busca.executar_busca(varrer(tmp_path).candidatos, cfg, threading.Event(), indice=indice)
    pdf("a.pdf", ["nada", "5555", "x"])
    r = busca.executar_busca(varrer(tmp_path).candidatos, cfg, threading.Event(), indice=indice)
    assert r[0].origem is not Origem.INDICE and [x.pagina for x in r[0].paginas] == [1]


def test_cancelado_nao_indexa(indice, pdf, tmp_path):
    pdf("a.pdf", ["5555"])
    ev = threading.Event()
    ev.set()
    busca.executar_busca(varrer(tmp_path).candidatos, ConfigBusca(tmp_path, Funcionario("", "5555")), ev, indice=indice)
    assert indice.estatisticas()["arquivos"] == 0


def test_parcial_reaproveita_paginas(indice, pdf, tmp_path, monkeypatch):
    pdf("a.pdf", ["5555", "x", "y", "5555"])
    cfg = ConfigBusca(tmp_path, Funcionario("", "5555"))
    pausa, cancelar = threading.Event(), threading.Event()

    def parar(arq, paginas):
        cancelar.set()

    r1 = busca.executar_busca(varrer(tmp_path).candidatos, cfg, cancelar, indice=indice, pausa=pausa, ao_grupo=parar)
    assert r1[0].cancelado and [p.pagina for p in r1[0].paginas] == [0]
    c = varrer(tmp_path).candidatos[0]
    assert indice.localizar(c.caminho, c.tamanho, c.mtime_ns) is None
    assert [t.strip() for t in indice.prefixo(c.caminho, c.tamanho, c.mtime_ns)] == ["5555", "x"]

    lidas = []
    real = busca.texto_da_pagina
    monkeypatch.setattr(busca, "texto_da_pagina", lambda d, i, o: (lidas.append(i), real(d, i, o))[1])
    r2 = busca.executar_busca(varrer(tmp_path).candidatos, cfg, threading.Event(), indice=indice)
    assert lidas == [2, 3] and r2[0].paginas_reaproveitadas == 2
    assert [p.pagina for p in r2[0].paginas] == [0, 3]
    assert indice.localizar(c.caminho, c.tamanho, c.mtime_ns) is not None
    assert indice.prefixo(c.caminho, c.tamanho, c.mtime_ns) == []
