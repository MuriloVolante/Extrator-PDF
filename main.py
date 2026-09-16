import time
import logging
import re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

from models import Funcionario, ConfigBusca
from utils import aplicar_prioridade_baixa, nome_seguro, remover_acentos, carregar_perfil, salvar_perfil
from processor import analisar_pdf, salvar_paginas

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger(__name__)

def pedir_dados_pessoa():
    nome = input("👤 Nome do Funcionário: ").strip()
    matr = input("🔢 Matrícula: ").strip()
    prec = 0.75 if input("\n🎯 Busca: 1-Exata 2-Aproximada [1]: ").strip() == "2" else 0.95
    duplex = input("📄 Tipo: 1-Normal 2-Duplex [1]: ").strip() == "2"
    filtro = input("💡 Filtrar por Filial/Empresa (Enter para tudo): ").strip()
    return {"nome": nome, "matricula": matr, "precisao": prec, "duplex": duplex, "filtro": filtro}

def executar():
    print("\n" + "="*60 + "\n      🗂️  EXTRATOR DE PAPELETAS V9 (MODULAR)\n" + "="*60)

    modo = input("\n1-Perfil salvo (rápido)  2-Personalizado (atual) [1]: ").strip()

    if modo == "2":
        dados = pedir_dados_pessoa()
    else:
        dados = carregar_perfil()
        if dados is None:
            print("\n⚠️  Nenhum perfil salvo. Preencha uma vez, será reutilizado nas próximas execuções.")
            dados = pedir_dados_pessoa()
            salvar_perfil(dados)
        else:
            print(f"\n✅ Perfil carregado: {dados['nome'] or dados['matricula']}")

    path_in = input("\n📂 Caminho das Papeletas: ").strip().strip('"').strip("'")
    base = Path(path_in)
    if not base.exists():
        print("\n❌ Caminho não encontrado.")
        return

    func = Funcionario(dados["nome"], dados["matricula"])
    pasta_saida = Path(__file__).parent / nome_seguro(func.nome if func.nome else func.matricula).upper()

    cfg = ConfigBusca(base, func, pasta_saida, dados["precisao"], dados["filtro"], duplex=dados["duplex"])
    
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

    # Análise Paralela (leitura apenas, sem I/O de escrita concorrente)
    stats = {"lidas": 0, "encontradas": 0, "arquivos": 0}
    resultados_ok = []

    with ThreadPoolExecutor(max_workers=cfg.max_workers) as executor:
        futuros = {executor.submit(analisar_pdf, p, cfg): p for p in candidatos}

        for f in as_completed(futuros):
            r = f.result()
            stats["lidas"] += r.total_paginas_arquivo

            if r.ok:
                stats["encontradas"] += len(r.paginas)
                stats["arquivos"] += 1
                resultados_ok.append(r)
                log.info(f" ✅ {r.pdf_path.name[:45]}...")
            else:
                log.info(f" ❌ {r.pdf_path.name[:45]}...")

    # Escrita Sequencial (evita race condition no arquivo de saída compartilhado)
    for r in resultados_ok:
        salvar_paginas(r, cfg)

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