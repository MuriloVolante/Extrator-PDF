import sqlite3
import threading

import pymupdf
import pytest

from extrator.core import busca, ocr
from extrator.core.filtros import varrer
from extrator.core.indice import Indice
from extrator.core.models import ConfigBusca, Funcionario, Origem


def pdf_imagem(caminho, paginas=3):
    d = pymupdf.open()
    pix = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 40, 40), 0)
    for _ in range(paginas):
        pg = d.new_page()
        pg.insert_image(pg.rect, pixmap=pix)
    d.save(caminho)
    return caminho


@pytest.fixture
def ocr_falso(monkeypatch):
    chamadas = []

    def reconhecer(dados, w, h):
        chamadas.append((w, h))
        return "MATRICULA\n92513\nMARCOS PEREIRA\nDE SOUZA" if len(chamadas) == 2 else "OUTRO"

    monkeypatch.setattr(ocr, "reconhecer", reconhecer)
    monkeypatch.setattr(ocr, "dimensao_maxima", lambda: 10000)
    return chamadas


def cfg(pasta, usar_ocr=True):
    return ConfigBusca(pasta, Funcionario("Marcos Pereira de Souza", "92513"), usar_ocr=usar_ocr)


def test_ocr_em_pagina_sem_texto(tmp_path, ocr_falso):
    pdf_imagem(tmp_path / "a.pdf")
    r = busca.executar_busca(varrer(tmp_path).candidatos, cfg(tmp_path), threading.Event())
    assert [p.pagina for p in r[0].paginas] == [1]
    assert r[0].paginas_ocr == 3 and len(ocr_falso) == 3
    assert ocr_falso[0][0] == round(595 * 200 / 72)


def test_sem_ocr_reprocessa_quando_ligar(tmp_path, ocr_falso):
    pdf_imagem(tmp_path / "a.pdf")
    idx = Indice(tmp_path / "i.db")
    r1 = busca.executar_busca(varrer(tmp_path).candidatos, cfg(tmp_path, False), threading.Event(), indice=idx)
    assert not r1[0].paginas and not ocr_falso
    r2 = busca.executar_busca(varrer(tmp_path).candidatos, cfg(tmp_path, False), threading.Event(), indice=idx)
    assert r2[0].origem is Origem.INDICE
    r3 = busca.executar_busca(varrer(tmp_path).candidatos, cfg(tmp_path), threading.Event(), indice=idx)
    assert r3[0].origem is not Origem.INDICE and [p.pagina for p in r3[0].paginas] == [1]
    r4 = busca.executar_busca(varrer(tmp_path).candidatos, cfg(tmp_path), threading.Event(), indice=idx)
    assert r4[0].origem is Origem.INDICE and [p.pagina for p in r4[0].paginas] == [1]
    assert len(ocr_falso) == 3
    idx.fechar()


def test_ocr_indisponivel_vira_erro_sem_indexar(tmp_path, monkeypatch):
    def falha(*a):
        raise ocr.OcrIndisponivel("sem idioma")

    monkeypatch.setattr(ocr, "reconhecer", falha)
    monkeypatch.setattr(ocr, "dimensao_maxima", lambda: 10000)
    pdf_imagem(tmp_path / "a.pdf")
    idx = Indice(tmp_path / "i.db")
    r = busca.executar_busca(varrer(tmp_path).candidatos, cfg(tmp_path), threading.Event(), indice=idx)
    assert "sem idioma" in r[0].erro
    assert idx.estatisticas()["arquivos"] == 0
    idx.fechar()


def test_diagnostico_com_ocr(tmp_path, ocr_falso):
    p = pdf_imagem(tmp_path / "a.pdf")
    alvo = busca.Alvo.de(cfg(tmp_path))
    busca.diagnosticar(p, 0, alvo)
    r = busca.diagnosticar(p, 0, alvo)
    assert "OCR do Windows" in r and "ENCONTRADA por matricula" in r


def test_migracao_v1_calcula_sem_texto(tmp_path):
    from extrator.core.indice import chave

    a, b = tmp_path / "a.pdf", tmp_path / "b.pdf"
    caminho = tmp_path / "i.db"
    con = sqlite3.connect(caminho)
    con.executescript(
        """
        CREATE TABLE arquivos(id INTEGER PRIMARY KEY, caminho TEXT NOT NULL UNIQUE, tamanho INTEGER NOT NULL,
            mtime_ns INTEGER NOT NULL, total_paginas INTEGER NOT NULL, indexado_em REAL NOT NULL);
        CREATE VIRTUAL TABLE paginas_fts USING fts5(texto, arquivo_id UNINDEXED, pagina UNINDEXED,
            tokenize='unicode61 remove_diacritics 2');
        INSERT INTO arquivos VALUES (1, 'CA', 1, 1, 2, 0);
        INSERT INTO paginas_fts(rowid, texto, arquivo_id, pagina) VALUES (1048576, '', 1, 0), (1048577, 'x', 1, 1);
        INSERT INTO arquivos VALUES (2, 'CB', 1, 1, 1, 0);
        INSERT INTO paginas_fts(rowid, texto, arquivo_id, pagina) VALUES (2097152, 'y', 2, 0);
        PRAGMA user_version=1;
        """.replace("CA", chave(a).replace("'", "''")).replace("CB", chave(b).replace("'", "''"))
    )
    con.close()
    idx = Indice(caminho)
    assert idx.localizar(a, 1, 1) == 1 and idx.localizar(a, 1, 1, com_ocr=True) is None
    assert idx.localizar(b, 1, 1, com_ocr=True) == 2
    idx.fechar()
