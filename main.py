import time
import logging
import re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

from models import Funcionario, ConfigBusca
from utils import aplicar_prioridade_baixa, nome_seguro, remover_acentos
from processor import analisar_pdf, salvar_unificado # <--- Mudança aqui
from counter import calcular_peso_total, calcular_porcentagem

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger(__name__)

def executar():
    print("\n" + "="*60 + "\n      🗂️  EXTRATOR DE PAPELETAS V9 (MODULAR)\n" + "="*60)
    
    # Inputs (Caminho, Nome, Matrícula)
    path_in = input("\n📂 Caminho das Papeletas: ").strip().strip('"').strip("'")
    base = Path(path_in)
    if not base.exists(): return

    nome = input("👤 Nome do Funcionário: ").strip()
    matr = input("🔢 Matrícula: ").strip()
    func = Funcionario(nome, matr)

    # Define pasta de saída
    id_pasta = func.nome if func.nome else func.matricula
    pasta_saida = Path(__file__).parent / "RESULTADOS" / nome_seguro(id_pasta).upper()
    
    if pasta_saida.exists():
        print(f"🚫 Pasta {pasta_saida.name} já existe. Delete-a para prosseguir.")
        return

    prec = 0.75 if input("\n🎯 Busca: 1-Exata 2-Aproximada [1]: ").strip() == "2" else 0.95
    filtro = input("💡 Filtrar por Filial/Empresa (Enter para tudo): ").strip()
    
    cfg = ConfigBusca(base, func, pasta_saida, prec, filtro)
    
    tempo_ini = time.time()
    aplicar_prioridade_baixa()
    
    log.info("\n📂 Mapeando arquivos e aplicando filtros...")
    todos_pdfs = list(base.rglob("*.pdf"))
    candidatos = []
    
    for p in todos_pdfs:
        if cfg.termo_filtro and remover_acentos(cfg.termo_filtro) not in remover_acentos(str(p)):
            continue
        m_range = re.findall(r"(\d{4,6})\s*[-–]\s*(\d{4,6})", p.name)
        if m_range and cfg.funcionario.matricula_limpa:
            inicio, fim = int(m_range[0][0]), int(m_range[0][1])
            if not (inicio <= int(cfg.funcionario.matricula_limpa) <= fim):
                continue
        candidatos.append(p)

    total_candidatos = len(candidatos)
    if total_candidatos == 0:
        print(f"\n⚠️ Nenhum arquivo encontrado.")
        return

    log.info("⚖️  Calculando peso das páginas para progresso real...")
    total_paginas_projeto = calcular_peso_total(candidatos)

    print(f"\n🔍 Filtro aplicado: {total_candidatos} arquivos ({total_paginas_projeto} páginas totais).")
    print(f"🚀 Iniciando busca em RAM (Segundo plano)...\n")

    # Execução
    resultados_ok = [] # <--- Armazena os objetos em memória
    stats = {"lidas": 0, "encontradas": 0}
    paginas_processadas_acumulado = 0 
    
    with ThreadPoolExecutor(max_workers=cfg.max_workers) as executor:
        futuros = {executor.submit(analisar_pdf, p, cfg): p for p in candidatos}
        
        for f in as_completed(futuros):
            try:
                r = f.result()
                stats["lidas"] += r.total_paginas_arquivo
                paginas_processadas_acumulado += r.total_paginas_arquivo
                pct = calcular_porcentagem(paginas_processadas_acumulado, total_paginas_projeto)
                
                status = " ✅" if r.ok else " ❌"
                log.info(f"[{pct:6.2f}%]{status} {r.pdf_path.name[:45]}...")
                
                if r.ok:
                    stats["encontradas"] += len(r.paginas)
                    resultados_ok.append(r) # Guarda para o final
            except Exception as e:
                log.error(f" ❗ Erro: {e}")

    # SALVAMENTO FINAL UNIFICADO
    arquivo_final = None
    if resultados_ok:
        log.info("\n💾 Gerando arquivo unificado final...")
        arquivo_final = salvar_unificado(resultados_ok, cfg)

    duracao = time.time() - tempo_ini
    print("\n" + "="*60)
    print("📊 RELATÓRIO FINAL DE OPERAÇÃO")
    print(f"📄 Total de páginas lidas: {stats['lidas']}")
    print(f"🎯 Páginas extraídas: {stats['encontradas']}")
    print(f"✨ Arquivo final: {arquivo_final if arquivo_final else 'Nenhum'}")
    print(f"⏱️ Tempo total: {duracao:.2f} segundos")
    print("="*60)

if __name__ == "__main__":
    executar()
    input("\n✅ Operação finalizada. Pressione Enter para sair...")