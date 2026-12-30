import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
qt = pytest.importorskip("PySide6.QtWidgets")

import pymupdf
from PySide6.QtWidgets import QApplication, QMessageBox

from extrator.core import perfil as mod_perfil
from extrator.core.indice import Indice


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def esperar(cond, limite=20.0):
    fim = time.monotonic() + limite
    while time.monotonic() < fim:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    raise AssertionError("tempo esgotado")


@pytest.fixture
def janela(app, tmp_path, pdf, monkeypatch, request):
    mensagens = []
    for nome in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, nome, staticmethod(lambda *a, **k: mensagens.append(a[2] if len(a) > 2 else a)))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    pasta = tmp_path / "papeletas"
    pasta.mkdir()
    for nome, paginas in {
        "FILIAIS - EMPRESA.pdf": ["capa", "MARCOS PEREIRA DE SOUZA 5555", "verso", "OUTRO 6666", "5555 x"],
        "FILIAIS - EMPRESA 2.pdf": ["nada", "5555 b"],
        "OUTRA - EMPRESA.pdf": ["5555"],
    }.items():
        (pasta / nome).write_bytes(pdf(nome, paginas).read_bytes())
    saida = tmp_path / "saida"
    saida.mkdir()
    caminho_perfil = tmp_path / "perfil.json"
    mod_perfil.salvar(mod_perfil.Perfil(
        matricula="5555", filtro_nome="filiais", pasta_saida=str(saida), ultima_pasta=str(pasta),
        pausar_ao_encontrar=request.param if hasattr(request, "param") else False,
    ), caminho_perfil)
    from extrator.ui.janela import Janela

    j = Janela(caminho_perfil, Indice(tmp_path / "idx.db"))
    j.mensagens = mensagens
    j.saida = saida
    yield j
    j.close()


def buscar(j):
    j.ir_busca()
    assert j.pilha.currentWidget() is j.tela_busca
    tb = j.tela_busca
    esperar(lambda: tb.bt_buscar.isEnabled())
    assert "2 arquivos candidatos" in tb.previa.text()
    tb._buscar()
    esperar(lambda: j.pilha.currentWidget() is j.tela_editor)


def test_fluxo_completo(janela):
    j = janela
    buscar(j)
    ed = j.tela_editor
    assert [(p.arquivo.name, p.pagina) for p in ed.itens()][0] == ("FILIAIS - EMPRESA 2.pdf", 1)
    ed.lista.setCurrentIndex(ed.modelo.index(0))
    ed.remover()
    esperar(lambda: ed.render.tamanhos)
    ed.lista.selectAll()
    ed.mover([1], 0)
    assert [p.pagina for p in ed.itens()] == [4, 1]
    ed.lista.clearSelection()
    ed.lista.setCurrentIndex(ed.modelo.index(0))
    ed.remover()
    assert [p.pagina for p in ed.itens()] == [1]
    ed.pilha.undo()
    assert [p.pagina for p in ed.itens()] == [4, 1]
    ed.pilha.undo()
    assert [p.pagina for p in ed.itens()] == [1, 4]
    ed.pilha.redo()
    ed.visual.mais()
    ed.visual.ajustar("largura")
    ed.nome.setText("resultado")
    outra = j.saida / "outra"
    outra.mkdir()
    ed.destino.setText(str(outra))
    j.saida = outra
    ed.salvar()
    esperar(lambda: j.pilha.currentWidget() is j.tela_busca)
    destino = j.saida / "resultado.pdf"
    with pymupdf.open(destino) as d:
        assert [p.get_text().strip() for p in d] == ["5555 x", "MARCOS PEREIRA DE SOUZA 5555"]
    assert j.perfil.ultimo_nome_arquivo == "resultado.pdf"
    assert mod_perfil.carregar(j.caminho_perfil).pasta_saida == str(j.saida)
    assert mod_perfil.carregar(j.caminho_perfil).ultimo_nome_arquivo == "resultado.pdf"
    assert j.tela_busca.filtro.text() == "filiais"

    buscar(j)
    assert "resultado.pdf" == j.tela_editor.nome.text()
    assert len(j.tela_editor.itens()) == 3
    j.tela_editor.salvar()
    assert any("Já existe" in str(m) for m in j.mensagens)
    assert j.pilha.currentWidget() is j.tela_editor
    j.tela_editor.descartar()
    assert j.pilha.currentWidget() is j.tela_busca
    log = j.tela_progresso.log.toPlainText()
    assert "[índice]" in log


def test_cancelar_vai_para_busca_sem_paginas(janela):
    j = janela
    esperar(lambda: j.tela_busca.bt_buscar.isEnabled())
    j.tela_busca._buscar()
    j.tela_progresso._cancelar()
    esperar(lambda: not j.tela_progresso.rodando and j.pilha.currentWidget() is not j.tela_progresso)
    assert j.pilha.currentWidget() in (j.tela_editor, j.tela_busca)


@pytest.mark.parametrize("janela", [True], indirect=True)
def test_pausa_ao_encontrar(janela):
    j = janela
    esperar(lambda: j.tela_busca.bt_buscar.isEnabled())
    j.tela_progresso.thread = None
    j.perfil.max_workers = 1
    j.tela_busca._buscar()
    esperar(lambda: j.pilha.currentWidget() is j.tela_editor and j.tela_editor.previa)
    ed = j.tela_editor
    assert ed.faixa_previa.isVisibleTo(ed) and not ed.bt_salvar.isEnabled()
    n = len(ed.itens())
    ed.remover()
    assert len(ed.itens()) == n
    ed.continuar.emit(True)
    esperar(lambda: j.pilha.currentWidget() is j.tela_editor and j.tela_editor.previa and len(ed.itens()) > n)
    ed.parar.emit()
    esperar(lambda: j.pilha.currentWidget() is j.tela_editor and not j.tela_editor.previa)
    assert not j.tela_progresso.rodando
    assert ed.bt_salvar.isEnabled()


def test_dica_do_buscar_explica_faixa(janela, tmp_path):
    j = janela
    pasta = tmp_path / "faixa"
    pasta.mkdir()
    (pasta / "X - 90027 -90588 - 11.2025.pdf").write_bytes(b"x")
    j.perfil.ultima_pasta = str(pasta)
    j.perfil.filtro_nome = ""
    j.ir_busca()
    tb = j.tela_busca
    esperar(lambda: tb.lista_arquivos.count() == 1)
    assert not tb.bt_buscar.isEnabled()
    assert "faixa de matrícula" in tb.bt_buscar.toolTip() and "5555" in tb.bt_buscar.toolTip()
    assert "90027-90588" in tb.lista_arquivos.item(0).toolTip()
    tb.faixa.setChecked(False)
    esperar(lambda: tb.bt_buscar.isEnabled())
    assert "1 arquivos" in tb.bt_buscar.toolTip()


def test_carregar_indices(janela, monkeypatch):
    j = janela
    pasta = j.perfil.ultima_pasta
    monkeypatch.setattr("extrator.ui.janela.QFileDialog.getExistingDirectory", staticmethod(lambda *a, **k: pasta))
    assert j.acao_indexar.isEnabled()
    j.carregar_indices()
    assert j.pilha.currentWidget() is j.tela_progresso
    assert not j.acao_indexar.isEnabled()
    esperar(lambda: j.pilha.currentWidget() is j.tela_busca)
    assert any("3 arquivos lidos, 8 páginas" in str(m) for m in j.mensagens)
    assert "páginas indexadas" in j.tela_progresso.log.toPlainText()
    assert j.indice.estatisticas()["arquivos"] == 3
    j.carregar_indices()
    assert any("já estão no índice" in str(m) for m in j.mensagens)
    buscar(j)
    assert "[índice]" in j.tela_progresso.log.toPlainText()
    assert "[disco local]" not in j.tela_progresso.log.toPlainText()


def test_configuracoes(janela, monkeypatch):
    from extrator.ui.tela_config import DialogoConfig

    j = janela
    j.tela_busca.nome.setText("Fulano Teste")
    d = DialogoConfig(j.perfil, j.indice, j)
    d.workers.setValue(2)
    d.limiar.setValue(80)
    d.accept()
    assert j.perfil.max_workers == 2 and j.perfil.limiar_aproximada == 80
    monkeypatch.setattr(DialogoConfig, "exec", lambda self: True)
    j.abrir_config()
    p = mod_perfil.carregar(j.caminho_perfil)
    assert p.nome == "Fulano Teste" and p.max_workers == 2
    assert "Aproximada (80%)" == j.tela_busca.modo.itemText(1)


def test_carregar_indices_avisa_falha_de_gravacao(janela, monkeypatch):
    j = janela
    pasta = j.perfil.ultima_pasta
    monkeypatch.setattr("extrator.ui.janela.QFileDialog.getExistingDirectory", staticmethod(lambda *a, **k: pasta))

    def falhar(*a, **k):
        raise OSError("disco cheio")

    monkeypatch.setattr(j.indice, "gravar", falhar)
    j.carregar_indices()
    esperar(lambda: j.pilha.currentWidget() is j.tela_busca)
    assert any("0 arquivos lidos" in str(m) and "3 arquivos foram lidos mas não gravados" in str(m) for m in j.mensagens)
