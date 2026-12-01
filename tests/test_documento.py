import pymupdf
import pytest

from extrator.core.documento import gravar_pdf


def textos(caminho):
    with pymupdf.open(caminho) as d:
        return [p.get_text().strip() for p in d]


def test_paginas_nao_contiguas_em_ordem(pdf, tmp_path):
    a = pdf("a.pdf", [f"A{i}" for i in range(6)])
    b = pdf("b.pdf", [f"B{i}" for i in range(3)])
    saida = tmp_path / "out.pdf"
    n = gravar_pdf([(a, 4), (b, 2), (a, 1), (a, 3)], saida)
    assert n == 4
    assert textos(saida) == ["A4", "B2", "A1", "A3"]


def test_nao_sobrescreve(pdf, tmp_path):
    a = pdf("a.pdf", ["A0"])
    saida = tmp_path / "out.pdf"
    saida.write_bytes(b"x")
    with pytest.raises(FileExistsError):
        gravar_pdf([(a, 0)], saida)
    assert saida.read_bytes() == b"x"


def test_pagina_inexistente(pdf, tmp_path):
    a = pdf("a.pdf", ["A0"])
    with pytest.raises(IndexError):
        gravar_pdf([(a, 5)], tmp_path / "out.pdf")
    assert not (tmp_path / "out.pdf").exists()
