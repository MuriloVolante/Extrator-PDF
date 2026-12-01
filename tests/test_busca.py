import threading
from pathlib import Path

import pymupdf

from extrator.core.busca import Alvo, analisar_pdf, casar_pagina, escore_nome, executar_busca
from extrator.core.filtros import Candidato
from extrator.core.models import ConfigBusca, Funcionario, Motivo
from extrator.core.texto import normalizar


def alvo(nome="", matricula="", exata=True, duplex=False, limiar=75):
    cfg = ConfigBusca(Path("."), Funcionario(nome, matricula), exata=exata, limiar_aproximada=limiar, duplex=duplex)
    return Alvo.de(cfg)


def casa(texto, a):
    return casar_pagina(normalizar(texto), a)


def test_matricula_com_fronteira():
    a = alvo(matricula="1234")
    assert casa("MATRICULA 12345 FULANO", a) is None
    assert casa("MATRICULA 912340", a) is None
    assert casa("MATRICULA:1234.", a)[0] is Motivo.MATRICULA
    assert casa("MATR 1234\nOUTRA", a)[2] == "matr 1234"


def test_matricula_ocr_so_em_token_com_digito():
    a = alvo(matricula="10140")
    assert casa("MAT 1O14O", a)[0] is Motivo.MATRICULA
    assert casa("MAT l0140", a)[0] is Motivo.MATRICULA
    b = alvo(matricula="1")
    assert casa("JOAO LIMA", b) is None


def test_ocr_nao_altera_texto_do_nome():
    a = alvo(nome="Joao Lima Oliveira")
    assert casa("JOAO LIMA OLIVEIRA 123", a)[0] is Motivo.NOME


def test_nome_com_acento():
    assert casa("JOSÉ DA CONCEIÇÃO SILVA", alvo(nome="Jose da Conceicao Silva"))[0] is Motivo.NOME
    assert casa("JOSE DA CONCEICAO SILVA", alvo(nome="José da Conceição Silva"))[0] is Motivo.NOME


def test_nome_falso_positivo():
    a = alvo(nome="Marcos Pereira de Souza", exata=False)
    assert casa("MARCOS\nA\nB\nC\nD\nE\nF\nPEREIRA\nSOUZA", a) is None
    assert casa("DE", a) is None
    assert casa("MARCOS SANTOS DE SOUZA", a) is None
    assert casa("MARIA PEREIRA", a) is None
    r = casa("CODIGO 55 MARCOS PEREIRA DE SOUZA MOTORISTA", a)
    assert r[0] is Motivo.NOME and r[1] == 100.0


def test_limiar_exata_e_aproximada():
    texto = "MARCUS PERERA DE SOUZ"
    e = escore_nome(alvo(nome="Marcos Pereira de Souza").tokens_nome, normalizar(texto))
    assert 75 <= e < 95
    assert casa(texto, alvo(nome="Marcos Pereira de Souza", exata=True)) is None
    assert casa(texto, alvo(nome="Marcos Pereira de Souza", exata=False))[0] is Motivo.NOME


def test_duplex_inclui_verso_sem_ler(pdf):
    p = pdf("d.pdf", ["X 5555", "verso X 5555", "OUTRO", "verso", "Y 5555", "verso Y"])
    res, textos = analisar_pdf(p, alvo(matricula="5555", duplex=True), threading.Event())
    assert [(x.pagina, x.motivo) for x in res.paginas] == [
        (0, Motivo.MATRICULA), (1, Motivo.MATRICULA), (2, Motivo.DUPLEX), (4, Motivo.MATRICULA), (5, Motivo.DUPLEX)
    ]
    assert len(textos) == 6


def test_duplex_acerto_em_pagina_par_ou_impar(pdf):
    p = pdf("i.pdf", ["capa", "A 5555", "verso A", "B", "verso B", "C", "D 5555", "verso D", "E"])
    res, _ = analisar_pdf(p, alvo(matricula="5555", duplex=True), threading.Event())
    assert [(x.pagina, x.motivo) for x in res.paginas] == [
        (1, Motivo.MATRICULA), (2, Motivo.DUPLEX), (6, Motivo.MATRICULA), (7, Motivo.DUPLEX)
    ]


def test_sem_duplex_le_todas(pdf):
    p = pdf("n.pdf", ["A", "5555", "B", "5555"])
    res, _ = analisar_pdf(p, alvo(matricula="5555"), threading.Event())
    assert [x.pagina for x in res.paginas] == [1, 3]


def test_duplex_ultima_pagina_sem_verso(pdf):
    p = pdf("u.pdf", ["A", "B", "5555"])
    res, _ = analisar_pdf(p, alvo(matricula="5555", duplex=True), threading.Event())
    assert [x.pagina for x in res.paginas] == [2]


class CancelaApos(threading.Event):
    def __init__(self, n):
        super().__init__()
        self.n = n

    def is_set(self):
        self.n -= 1
        return self.n < 0


def test_cancelamento_entre_paginas_mantem_parcial(pdf):
    p = pdf("c.pdf", ["5555", "x", "5555", "x"])
    res, textos = analisar_pdf(p, alvo(matricula="5555"), CancelaApos(2))
    assert res.cancelado and [t.strip() for t in textos] == ["5555", "x"]
    assert [x.pagina for x in res.paginas] == [0]


def test_cancelamento_na_pre_leitura(pdf):
    p = pdf("h.pdf", ["5555"])
    ev = threading.Event()
    ev.set()
    res, _ = analisar_pdf(p, alvo(matricula="5555"), ev, pre_ler=True)
    assert res.cancelado and not res.paginas


def test_erro_por_arquivo_nao_interrompe(pdf, tmp_path):
    ruim = tmp_path / "ruim.pdf"
    ruim.write_bytes(b"isto nao e pdf")
    bom = pdf("bom.pdf", ["5555"])
    cands = [Candidato(x, x.stat().st_size, 0) for x in (bom, ruim)]
    cfg = ConfigBusca(tmp_path, Funcionario("", "5555"), max_workers=2)
    vistos = []
    res = executar_busca(cands, cfg, threading.Event(), vistos.append)
    assert len(vistos) == 2
    assert res[0].arquivo == bom and res[0].ok
    assert res[1].arquivo == ruim and res[1].erro and not res[1].ok


def test_executar_busca_cancelado(pdf, tmp_path):
    cands = [Candidato(p, p.stat().st_size, 0) for p in (pdf(f"{i}.pdf", ["5555"]) for i in range(3))]
    ev = threading.Event()
    ev.set()
    res = executar_busca(cands, ConfigBusca(tmp_path, Funcionario("", "5555")), ev)
    assert all(r.cancelado and not r.paginas for r in res)


def test_matricula_ocr_exige_digito_real():
    a = alvo(matricula="101")
    assert casa("LOL", a) is None
    assert casa("MAT lO1", a)[0] is Motivo.MATRICULA
    assert casa("MAT 1011", a) is None


def test_nome_quebrado_em_linhas():
    a = alvo(nome="Marcos Pereira de Souza", exata=False)
    assert casa("MARCOS PEREIRA\nDE SOUZA", a)[0] is Motivo.NOME
    assert casa("MARCOS\nPEREIRA\nDE\nSOUZA", a)[0] is Motivo.NOME


def test_matricula_com_zeros_a_esquerda():
    a = alvo(matricula="1234")
    assert casa("MAT 001234", a)[0] is Motivo.MATRICULA
    assert casa("MAT 101234", a) is None
    assert alvo(matricula="001234").regex_matricula.search("1234")


def test_diagnostico(pdf):
    from extrator.core.busca import diagnosticar
    p = pdf("d.pdf", ["MAT 12.34 MARCOS PEREIRA", "x"])
    r = diagnosticar(p, 0, alvo(nome="Marcos Pereira de Souza", matricula="1234"))
    assert "NÃO ENCONTRADA" in r and "'12.34'" in r.replace("...", "") or "12.34" in r
    assert "não existe" in diagnosticar(p, 9, alvo(matricula="1"))


def test_grupo_dispara_e_pausa(pdf):
    p = pdf("g.pdf", ["x", "5555", "5555", "y", "z", "5555"])
    pausa, cancelar = threading.Event(), threading.Event()
    grupos = []

    def ao_grupo(arq, paginas):
        grupos.append([x.pagina for x in paginas])
        pausa.set()
        threading.Timer(0.2, pausa.clear).start()

    res, textos = analisar_pdf(p, alvo(matricula="5555"), cancelar, pausa=pausa, ao_grupo=ao_grupo)
    assert grupos == [[1, 2], [1, 2, 5]]
    assert len(textos) == 6 and not res.cancelado


def test_grupo_cancelado_durante_pausa(pdf):
    p = pdf("g.pdf", ["5555", "y", "z", "5555"])
    pausa, cancelar = threading.Event(), threading.Event()

    def ao_grupo(arq, paginas):
        pausa.set()
        threading.Timer(0.2, cancelar.set).start()

    res, textos = analisar_pdf(p, alvo(matricula="5555"), cancelar, pausa=pausa, ao_grupo=ao_grupo)
    assert res.cancelado and [x.pagina for x in res.paginas] == [0] and [t.strip() for t in textos] == ["5555", "y"]
