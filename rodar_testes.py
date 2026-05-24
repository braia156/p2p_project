"""
rodar_testes.py - Automação dos Cenários de Teste do TP2
=========================================================
Trabalho Prático 2 - Sistemas Distribuídos - CEFET-MG

Automatiza a execução dos cenários de teste descritos no enunciado,
iniciando múltiplos processos Peer locais e monitorando o progresso.

Uso:
  python rodar_testes.py                    # exibe menu interativo
  python rodar_testes.py --cenario 1        # Cenário 1: 2 peers, File A 10KB
  python rodar_testes.py --cenario 2        # Cenário 2: 4 peers, File B 1MB
  python rodar_testes.py --cenario 3        # Cenário 3: 2 peers, File B 1MB, bloco 4KB
  python rodar_testes.py --cenario 4        # Cenário 4: 4 peers, File C 10MB
  python rodar_testes.py --cenario 5        # Cenário 5: 2 peers, File A 20KB (variação)
"""

import subprocess
import sys
import os
import time
import argparse
import hashlib
import signal
from pathlib import Path

# ---------------------------------------------------------------------------
# Porta base para os peers locais
# ---------------------------------------------------------------------------
PORTA_BASE = 8001

CENARIOS = {
    1: {
        "nome": "Base: 2 Peers | File A (10 KB) | Bloco 1 KB",
        "arquivo": "file_a.bin",
        "blocksize": 1024,
        "topologia": [
            (8001, [8002]),         # Peer 1: Seeder, vizinho: Peer 2
            (8002, [8001]),         # Peer 2: Leecher, vizinho: Peer 1
        ],
    },
    2: {
        "nome": "Escala: 4 Peers em Anel | File B (1 MB) | Bloco 1 KB",
        "arquivo": "file_b.bin",
        "blocksize": 1024,
        "topologia": [
            (8001, [8002]),         # Peer 1: Seeder
            (8002, [8001, 8003]),   # Peer 2: Leecher, repassa para 8003
            (8003, [8002, 8004]),   # Peer 3: Leecher, recebe de 8002
            (8004, [8003]),         # Peer 4: Leecher, recebe de 8003
        ],
    },
    3: {
        "nome": "Fragmentação: 2 Peers | File B (1 MB) | Bloco 4 KB",
        "arquivo": "file_b.bin",
        "blocksize": 4096,
        "topologia": [
            (8001, [8002]),
            (8002, [8001]),
        ],
    },
    4: {
        "nome": "Estabilidade: 4 Peers | File C (10 MB) | Bloco 1 KB",
        "arquivo": "file_c.bin",
        "blocksize": 1024,
        "topologia": [
            (8001, [8002]),
            (8002, [8001, 8003]),
            (8003, [8002, 8004]),
            (8004, [8003]),
        ],
    },
    5: {
        "nome": "Variação: 2 Peers | File A (20 KB) | Bloco 1 KB",
        "arquivo": "file_a_20k.bin",
        "blocksize": 1024,
        "topologia": [
            (8001, [8002]),
            (8002, [8001]),
        ],
    },
    6: {
        "nome": "Variação: 4 Peers | File B (5 MB) | Bloco 4 KB",
        "arquivo": "file_b_5m.bin",
        "blocksize": 4096,
        "topologia": [
            (8001, [8002]),
            (8002, [8001, 8003]),
            (8003, [8002, 8004]),
            (8004, [8003]),
        ],
    },
}



def formatar_vizinhos(portas: list[int]) -> str:
    """Converte lista de portas em string de vizinhos para --neighbors."""
    return ",".join(f"127.0.0.1:{p}" for p in portas)


def verificar_arquivo(nome_arquivo: str) -> bool:
    """Verifica se o arquivo de teste existe."""
    caminho = Path("arquivos") / nome_arquivo
    if not caminho.exists():
        print(f"\n  ⚠️  Arquivo '{caminho}' não encontrado!")
        print("     Execute primeiro: python gerar_arquivos.py")
        return False
    return True


def calcular_sha256(caminho: str) -> str:
    sha = hashlib.sha256()
    with open(caminho, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha.update(chunk)
    return sha.hexdigest()


def verificar_integridade_downloads(cenario: dict, num_leechers: int) -> None:
    """Verifica a integridade dos arquivos baixados pelos Leechers."""
    arquivo_orig = Path("arquivos") / cenario["arquivo"]
    if not arquivo_orig.exists():
        return

    hash_orig = calcular_sha256(str(arquivo_orig))
    topologia = cenario["topologia"]

    print("\n" + "=" * 60)
    print("  VERIFICAÇÃO DE INTEGRIDADE")
    print("=" * 60)
    print(f"  Hash original ({cenario['arquivo']}): {hash_orig[:32]}...")
    print()

    todos_ok = True
    # Verifica arquivos baixados pelos Leechers (todos menos o Seeder)
    for porta, _ in topologia[1:]:  # Pula o Seeder (primeiro)
        caminho_download = Path("downloads") / f"peer{porta}_{cenario['arquivo']}"
        if caminho_download.exists():
            hash_baixado = calcular_sha256(str(caminho_download))
            ok = hash_baixado == hash_orig
            status = "✅ OK" if ok else "❌ FALHA"
            print(f"  Peer {porta} -> {status}")
            print(f"           Hash: {hash_baixado[:32]}...")
            if not ok:
                todos_ok = False
        else:
            print(f"  Peer {porta} -> ⏳ Arquivo não encontrado (download ainda em curso?)")
            todos_ok = False
        print()

    if todos_ok:
        print("  ✅ TODOS OS ARQUIVOS ÍNTEGROS!")
    else:
        print("  ⚠️  Alguns arquivos podem ainda estar sendo baixados.")
    print("=" * 60)




def executar_cenario(num_cenario: int, timeout_seg: int = 120) -> None:
    """
    Executa um cenário de teste completo:
    1. Valida o arquivo de teste
    2. Inicia todos os peers em subprocessos separados
    3. Aguarda conclusão ou timeout
    4. Exibe verificação de integridade
    5. Encerra todos os processos
    """
    if num_cenario not in CENARIOS:
        print(f"Cenário {num_cenario} inválido. Opções: {list(CENARIOS.keys())}")
        sys.exit(1)

    cenario = CENARIOS[num_cenario]

    print("\n" + "=" * 60)
    print(f"  CENÁRIO {num_cenario}: {cenario['nome']}")
    print("=" * 60)

    # Valida existência do arquivo
    if not verificar_arquivo(cenario["arquivo"]):
        return

    # Cria pasta de downloads
    os.makedirs("downloads", exist_ok=True)

    processos = []
    topologia = cenario["topologia"]
    seeder_porta, _ = topologia[0]

    print(f"\n  Iniciando {len(topologia)} peer(s)...")
    print(f"  Seeder: porta {seeder_porta} | Arquivo: {cenario['arquivo']}")
    print(f"  Leechers: portas {[p for p, _ in topologia[1:]]}")
    print(f"  Tamanho de bloco: {cenario['blocksize']} bytes")
    print()

    try:
        # Inicia cada peer como subprocesso
        for idx, (porta, vizinhos) in enumerate(topologia):
            cmd = [
                sys.executable, "peer.py",
                "--port", str(porta),
                "--neighbors", formatar_vizinhos(vizinhos),
                "--blocksize", str(cenario["blocksize"]),
                "--output", "downloads",
            ]

            # O primeiro peer da topologia é o Seeder (tem o arquivo)
            if idx == 0:
                cmd += ["--file", f"arquivos/{cenario['arquivo']}"]
                papel = "SEEDER"
            else:
                papel = "LEECHER"

            print(f"  Iniciando Peer {porta} [{papel}]...")
            print(f"    Comando: {' '.join(cmd)}")

            # Inicia o processo (stdout/stderr vão para o terminal)
            proc = subprocess.Popen(cmd)
            processos.append((porta, proc))
            time.sleep(0.3)  # Pequeno delay para evitar condição de corrida no bind

        print(f"\n  Todos os peers iniciados! Aguardando até {timeout_seg}s...")
        print("  (Pressione Ctrl+C a qualquer momento para encerrar)\n")

        # Aguarda pelo timeout ou interrupção manual
        inicio = time.time()
        while time.time() - inicio < timeout_seg:
            # Verifica se todos os leechers baixaram o arquivo
            todos_baixados = True
            for porta, _ in topologia[1:]:
                caminho = Path("downloads") / f"peer{porta}_{cenario['arquivo']}"
                if not caminho.exists():
                    todos_baixados = False
                    break
            if todos_baixados and len(topologia) > 1:
                print("\n  ✅ Todos os Leechers concluíram o download!")
                break
            time.sleep(2)

    except KeyboardInterrupt:
        print("\n\n  Interrompido pelo usuário.")

    finally:
        # Verifica integridade antes de encerrar
        if any(
            (Path("downloads") / f"peer{p}_{cenario['arquivo']}").exists()
            for p, _ in topologia[1:]
        ):
            verificar_integridade_downloads(cenario, len(topologia) - 1)

        # Encerra todos os processos
        print("\n  Encerrando todos os peers...")
        for porta, proc in processos:
            try:
                proc.terminate()
                proc.wait(timeout=3)
                print(f"  Peer {porta} encerrado.")
            except Exception:
                proc.kill()



def exibir_menu() -> int:
    print()
    print("╔══════════════════════════════════════════════════════════╗")
    print("║      TP2 - Sistemas Distribuídos - CEFET-MG              ║")
    print("║      Automação de Testes P2P                             ║")
    print("╠══════════════════════════════════════════════════════════╣")
    for num, cenario in CENARIOS.items():
        print(f"║  [{num}] {cenario['nome']:<52} ║")
    print("║  [0] Sair                                                ║")
    print("╚══════════════════════════════════════════════════════════╝")
    print()

    while True:
        try:
            opcao = int(input("  Escolha o cenário: "))
            if opcao == 0:
                print("Saindo...")
                sys.exit(0)
            if opcao in CENARIOS:
                return opcao
            print(f"  Opção inválida. Digite um número entre 0 e {max(CENARIOS.keys())}.")
        except (ValueError, EOFError):
            print("  Entrada inválida.")



def main():
    parser = argparse.ArgumentParser(
        description="Automação de testes para o TP2 de Sistemas Distribuídos"
    )
    parser.add_argument(
        "--cenario", type=int, default=None,
        help="Número do cenário a executar (1-6). Se omitido, exibe menu interativo."
    )
    parser.add_argument(
        "--timeout", type=int, default=120,
        help="Tempo máximo de espera em segundos (padrão: 120)"
    )
    args = parser.parse_args()

    # Garante que o script é executado a partir do diretório do projeto
    script_dir = Path(__file__).parent
    os.chdir(script_dir)

    if args.cenario is not None:
        executar_cenario(args.cenario, args.timeout)
    else:
        while True:
            num = exibir_menu()
            executar_cenario(num, args.timeout)
            input("\n  Pressione Enter para voltar ao menu...")


if __name__ == "__main__":
    main()
