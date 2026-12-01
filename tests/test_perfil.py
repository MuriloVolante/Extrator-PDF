import json

from extrator.core import perfil
from extrator.core.models import ConfigBusca, Funcionario, LIMIAR_EXATA
from pathlib import Path

import pytest


def test_padrao_quando_ausente(tmp_path):
    p = perfil.carregar(tmp_path / "nao.json")
    assert p.usar_indice and not p.devolver_nuvem and p.exata
    assert p.pasta_saida


def test_roundtrip(tmp_path):
    arq = tmp_path / "perfil.json"
    p = perfil.Perfil(nome="Fulano", matricula="123", duplex=True, ultimo_nome_arquivo="x.pdf")
    perfil.salvar(p, arq)
    assert perfil.carregar(arq) == p


def test_migra_formato_antigo(tmp_path):
    arq = tmp_path / "perfil.json"
    arq.write_text(json.dumps({"nome": "A", "matricula": "1", "precisao": 0.75, "duplex": True, "filtro": "FILIAIS"}))
    p = perfil.carregar(arq)
    assert (p.exata, p.duplex, p.filtro_nome) == (False, True, "FILIAIS")


def test_arquivo_corrompido(tmp_path):
    arq = tmp_path / "perfil.json"
    arq.write_text("{")
    assert perfil.carregar(arq) == perfil.Perfil()


def test_validacao():
    assert perfil.Perfil().validar()
    assert not perfil.Perfil(matricula="1").validar()
    assert perfil.Perfil(nome="A", max_workers=0).validar()


def test_funcionario_e_limiar():
    with pytest.raises(ValueError):
        Funcionario("  ", "abc")
    assert Funcionario("", "12.345").matricula_limpa == "12345"
    cfg = ConfigBusca(Path("."), Funcionario("A"), exata=True)
    assert cfg.limiar == LIMIAR_EXATA
    cfg.exata = False
    assert cfg.limiar == 75
