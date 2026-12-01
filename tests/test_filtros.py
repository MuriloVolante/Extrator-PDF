import logging

from extrator.core.filtros import faixa_no_nome, passa_filtro_nome, varrer


def test_filtro_so_no_nome_do_arquivo(pdf, tmp_path):
    pasta = tmp_path / "filiais"
    pasta.mkdir()
    (pasta / "EMPRESA. CIDADE 06-2025.pdf").write_bytes(b"x")
    (pasta / "FILIAIS - EMPRESA - JUNHO 2025.pdf").write_bytes(b"x")
    v = varrer(pasta, "filiais")
    assert [c.caminho.name for c in v.candidatos] == ["FILIAIS - EMPRESA - JUNHO 2025.pdf"]
    assert v.fora_do_filtro == 1
    assert passa_filtro_nome("Cidadão.pdf", "CIDADAO")


def test_faixa(tmp_path, caplog):
    for n in ("10000-19999.pdf", "20000 – 29999.pdf", "06-2025.pdf", "80000 - MES.pdf", "x.txt"):
        (tmp_path / n).write_bytes(b"x")
    with caplog.at_level(logging.INFO):
        v = varrer(tmp_path, matricula_limpa="12345")
    assert sorted(c.caminho.name for c in v.candidatos) == ["06-2025.pdf", "10000-19999.pdf", "80000 - MES.pdf"]
    assert [p.name for p, _ in v.fora_da_faixa] == ["20000 – 29999.pdf"]
    assert "20000 – 29999.pdf" in caplog.text
    assert len(varrer(tmp_path, matricula_limpa="12345", usar_faixa=False).candidatos) == 4
    assert len(varrer(tmp_path).candidatos) == 4


def test_faixa_invertida_ignorada():
    assert faixa_no_nome("2025-1999.pdf") is None
    assert faixa_no_nome("123456-1234567.pdf") is None


def test_metadados_sem_abrir(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"12345")
    v = varrer(tmp_path)
    assert v.total_bytes == 5
    assert v.qtd_desconhecido + v.qtd_local + v.qtd_nuvem == 1
