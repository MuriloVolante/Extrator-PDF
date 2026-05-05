import fitz  # PyMuPDF
from pathlib import Path
import logging

log = logging.getLogger(__name__)

def calcular_peso_total(lista_candidatos):
    """
    Soma a quantidade de páginas de todos os PDFs para criar 
    um progresso baseado em volume, não apenas em arquivos.
    """
    total_paginas = 0
    for p in lista_candidatos:
        try:
            # Abre apenas o cabeçalho do PDF para ler o número de páginas
            with fitz.open(str(p)) as doc:
                total_paginas += len(doc)
        except Exception as e:
            log.warning(f"⚠️ Não foi possível ler páginas de {p.name}: {e}")
    return total_paginas

def calcular_porcentagem(parcial, total):
    """Retorna a porcentagem formatada."""
    if total == 0: return 0.0
    return (parcial / total) * 100