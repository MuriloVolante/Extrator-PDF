import time
import logging
import re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

from models import Funcionario, ConfigBusca
from utils import aplicar_prioridade_baixa, nome_seguro, remover_acentos
from processor import analisar_pdf, salvar_paginas

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger(__name__)

def executar():
    print("\n" + "="*60 + "\n      🗂️  EXTRATOR DE PAPELETAS V9 (MODULAR)\n" + "="*60)
    
    # Inputs do Usuário
    path_in = input("\n📂 Caminho das Papeletas: ").strip().strip('"').strip("'")
    base = Path(path_in)
    if not base.exists(): return

    nome = input("👤 Nome do Funcionário: ").strip()
    matr = input("🔢 Matrícula: ").strip()
    func = Funcionario(nome, matr)

    pasta_saida = Path(__file__).parent / nome_seguro(func.nome if func.nome else func.matricula).upper()
    if pasta_saida.exists():
        print(f"🚫 Pasta {pasta_saida.name} já existe. Apague-a para buscar novamente.")
        return

    prec = 0.75 if input("\n🎯 Busca: 1-Exata 2-Aproximada [1]: ").strip() == "2" else 0.95
    filtro = input("💡 Filtrar por Filial/Empresa (Enter para tudo): ").strip()
    
    cfg = ConfigBusca(base, func, pasta_saida, prec, filtro)
    
    # Início do Processamento
    tempo_ini = time.time()
    aplicar_prioridade_baixa()
    
    log.info("\n📂 Mapeando arquivos e aplicando filtros...")
    todos_pdfs = list(base.rglob("*.pdf"))
    candidatos = []
    
    # Filtro de Range de Matrícula e Termo
    for p in todos_pdfs:
        if cfg.termo_filtro and remover_acentos(cfg.termo_filtro) not in remover_acentos(str(p)):
            continue
            
        m_range = re.findall(r"(\d{4,6})\s*[-–]\s*(\d{4,6})", p.name)
        if m_range and cfg.funcionario.matricula_limpa:
            inicio, fim = int(m_range[0][0]), int(m_range[0][1])
            if not (inicio <= int(cfg.funcionario.matricula_limpa) <= fim):
                continue
        candidatos.append(p)

    # Execução Paralela
    stats = {"lidas": 0, "encontradas": 0, "arquivos": 0}
    
    with ThreadPoolExecutor(max_workers=cfg.max_workers) as executor:
        futuros = {executor.submit(analisar_pdf, p, cfg): p for p in candidatos}
        
        for f in as_completed(futuros):
            r = f.result()
            stats["lidas"] += r.total_paginas_arquivo
            
            if r.ok:
                stats["encontradas"] += len(r.paginas)
                stats["arquivos"] += 1
                salvar_paginas(r, cfg)
                log.info(f" ✅ {r.pdf_path.name[:45]}...")
            else:
                log.info(f" ❌ {r.pdf_path.name[:45]}...")

    # Relatório Final
    duracao = time.time() - tempo_ini
    print("\n" + "="*60)
    print("📊 RELATÓRIO FINAL DE OPERAÇÃO")
    print(f"📂 Arquivos analisados: {len(candidatos)}")
    print(f"📄 Total de páginas lidas: {stats['lidas']}")
    print(f"🎯 Páginas extraídas: {stats['encontradas']}")
    print(f"📁 Arquivos gerados: {stats['arquivos']}")
    print(f"⏱️ Tempo total: {duracao:.2f} segundos")
    print("="*60)

if __name__ == "__main__":
    executar()
    input("\nPressione Enter para fechar...")