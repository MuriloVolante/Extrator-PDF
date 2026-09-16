import fitz
from rapidfuzz import fuzz
from pathlib import Path
from models import ResultadoPDF, ConfigBusca
from utils import remover_acentos, extrair_data_por_pasta, nome_seguro

def analisar_pdf(pdf_path: Path, cfg: ConfigBusca) -> ResultadoPDF:
    res = ResultadoPDF(pdf_path=pdf_path)
    threshold = int(cfg.precisao * 100)
    nome_norm = cfg.funcionario.nome_normalizado
    matr_norm = cfg.funcionario.matricula_limpa

    try:
        doc = fitz.open(str(pdf_path))
        res.total_paginas_arquivo = len(doc)
        
        for i, pagina in enumerate(doc):
            texto = remover_acentos(pagina.get_text("text") or "")
            # Normalização de OCR simples para matrícula
            texto_matr = texto.replace("O","0").replace("I","1").replace("l","1")
            
            achou_matr = matr_norm and matr_norm in texto_matr
            achou_nome = nome_norm and fuzz.partial_ratio(nome_norm, texto) >= threshold
            
            if achou_nome or achou_matr:
                if i not in res.paginas:
                    res.paginas.append(i)
                if cfg.duplex and i + 1 < len(doc) and (i + 1) not in res.paginas:
                    res.paginas.append(i + 1)
        doc.close()
        res.paginas.sort()
    except Exception as e:
        res.erro = str(e)
    return res

def salvar_paginas(res: ResultadoPDF, cfg: ConfigBusca) -> Path:
    cidade, mes, ano = extrair_data_por_pasta(res.pdf_path, cfg.base_dir)
    id_func = nome_seguro(cfg.funcionario.id_display)
    
    nome_saida = f"{cidade} - {mes}.{ano} - {id_func} - {res.pdf_path.stem}.pdf"
    
    cfg.pasta_saida.mkdir(parents=True, exist_ok=True)
    caminho = cfg.pasta_saida / nome_saida
    
    src = fitz.open(str(res.pdf_path))
    
    if caminho.exists():
        dst = fitz.open(str(caminho))
    else:
        dst = fitz.open()
    
    for idx in res.paginas:
        dst.insert_pdf(src, from_page=idx, to_page=idx)
    
    tmp = caminho.with_suffix(".tmp.pdf")
    dst.save(str(tmp))
    dst.close()
    src.close()
    tmp.replace(caminho)