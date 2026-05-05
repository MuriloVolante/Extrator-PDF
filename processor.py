import fitz
import logging
from models import ResultadoBusca
from utils import remover_acentos

log = logging.getLogger(__name__)

def analisar_pdf(caminho, cfg):
    resultado = ResultadoBusca(pdf_path=caminho)
    try:
        # Abre o PDF
        with fitz.open(str(caminho)) as doc:
            resultado.total_paginas_arquivo = len(doc)
            
            for i, pagina in enumerate(doc):
                texto = pagina.get_text("text").upper()
                # Normaliza para busca
                texto_limpo = remover_acentos(texto)
                termo_busca = cfg.funcionario.matricula_limpa
                
                encontrou = False
                if cfg.precisao > 0.9: # Exata
                    if termo_busca in texto_limpo:
                        encontrou = True
                else: # Aproximada
                    from rapidfuzz import fuzz
                    if fuzz.partial_ratio(termo_busca, texto_limpo) >= cfg.precisao * 100:
                        encontrou = True
                
                if encontrou:
                    resultado.paginas.append(i)
            
            if resultado.paginas:
                resultado.ok = True
                # Cria um mini-pdf na memória apenas com as páginas encontradas
                doc_memoria = fitz.open()
                doc_memoria.insert_pdf(doc, from_page=resultado.paginas[0], 
                                     to_page=resultado.paginas[-1], 
                                     pages=resultado.paginas)
                resultado.documento_virtual = doc_memoria
                
    except Exception as e:
        log.error(f"Erro ao ler {caminho.name}: {e}")
    
    return resultado

def salvar_unificado(lista_resultados, cfg):
    """Junta todos os documentos da memória em um único PDF final"""
    if not lista_resultados:
        return None
        
    pdf_final = fitz.open()
    
    for r in lista_resultados:
        if r.documento_virtual:
            pdf_final.insert_pdf(r.documento_virtual)
            r.documento_virtual.close() # Libera a RAM daquele pedaço
            
    if len(pdf_final) > 0:
        cfg.pasta_saida.mkdir(parents=True, exist_ok=True)
        nome_arquivo = f"PAPELETAS_{cfg.funcionario.matricula_limpa}.pdf"
        caminho_final = cfg.pasta_saida / nome_arquivo
        pdf_final.save(str(caminho_final))
        pdf_final.close()
        return caminho_final
    return None