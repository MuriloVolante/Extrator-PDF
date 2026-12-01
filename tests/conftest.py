from pathlib import Path

import pymupdf
import pytest


def criar_pdf(caminho: Path, paginas: list[str]) -> Path:
    doc = pymupdf.open()
    for texto in paginas:
        pg = doc.new_page()
        pg.insert_text((50, 72), texto, fontsize=11)
    doc.save(caminho)
    doc.close()
    return caminho


@pytest.fixture
def pdf(tmp_path):
    def fazer(nome: str, paginas: list[str]) -> Path:
        return criar_pdf(tmp_path / nome, paginas)

    return fazer
