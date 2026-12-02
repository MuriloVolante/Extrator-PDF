import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler

from PySide6.QtWidgets import QApplication, QMessageBox

from extrator.core.indice import pasta_dados


def _configurar_log() -> None:
    h = RotatingFileHandler(pasta_dados() / "extrator.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[h, logging.StreamHandler()])


def _erro_nao_tratado(tipo, valor, tb) -> None:
    texto = "".join(traceback.format_exception(tipo, valor, tb))
    logging.getLogger("extrator").error("Erro não tratado:\n%s", texto)
    if QApplication.instance():
        QMessageBox.critical(None, "Erro", f"{tipo.__name__}: {valor}\n\nDetalhes em {pasta_dados() / 'extrator.log'}")


def main() -> int:
    _configurar_log()
    sys.excepthook = _erro_nao_tratado
    from extrator.ui.janela import Janela

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Extrator de Papeletas")
    janela = Janela()
    janela.show()
    return app.exec()
