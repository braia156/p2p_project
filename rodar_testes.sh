#!/usr/bin/env bash
# ===========================================================================
# rodar_testes.sh - Script Shell para execução rápida dos cenários de teste
# ===========================================================================
# Trabalho Prático 2 - Sistemas Distribuídos - CEFET-MG
#
# Alternativa ao rodar_testes.py para ambientes Unix/Linux/macOS.
# Executa múltiplos peers em paralelo usando processos em background.
#
# Uso:
#   chmod +x rodar_testes.sh
#   ./rodar_testes.sh [cenario] [timeout]
#
# Exemplos:
#   ./rodar_testes.sh 1          # Cenário 1: 2 peers, File A
#   ./rodar_testes.sh 2 180      # Cenário 2: 4 peers, File B, timeout 180s
#   ./rodar_testes.sh            # Menu interativo
# ===========================================================================

set -e

# ---------------------------------------------------------------------------
# Cores para output
# ---------------------------------------------------------------------------
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m' # No Color

# ---------------------------------------------------------------------------
# Diretório do script
# ---------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# ---------------------------------------------------------------------------
# Array para rastrear PIDs dos processos iniciados
# ---------------------------------------------------------------------------
PIDS=()

# ---------------------------------------------------------------------------
# Função: limpar processos ao sair (Ctrl+C ou erro)
# ---------------------------------------------------------------------------
cleanup() {
    echo ""
    echo -e "${YELLOW}  Encerrando todos os peers...${NC}"
    for pid in "${PIDS[@]}"; do
        if kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null
            echo -e "  PID $pid encerrado."
        fi
    done
    echo -e "${GREEN}  Todos os processos encerrados.${NC}"
}
trap cleanup EXIT INT TERM

# ---------------------------------------------------------------------------
# Função: iniciar um peer
# ---------------------------------------------------------------------------
# Uso: iniciar_peer <porta> <vizinhos_str> [arquivo] [blocksize]
iniciar_peer() {
    local porta="$1"
    local vizinhos="$2"
    local arquivo="${3:-}"
    local blocksize="${4:-1024}"

    local cmd="python3 peer.py --port $porta --neighbors \"$vizinhos\" --blocksize $blocksize --output downloads"

    if [ -n "$arquivo" ]; then
        cmd="$cmd --file $arquivo"
        echo -e "  ${GREEN}[SEEDER ]${NC} Peer $porta | Arquivo: $arquivo | Vizinhos: $vizinhos"
    else
        echo -e "  ${BLUE}[LEECHER]${NC} Peer $porta | Vizinhos: $vizinhos"
    fi

    eval "$cmd" &
    PIDS+=($!)
    sleep 0.4  # Pequeno delay entre inicializações
}

# ---------------------------------------------------------------------------
# Função: aguardar conclusão dos downloads
# ---------------------------------------------------------------------------
aguardar_downloads() {
    local arquivo="$1"
    local portas=("${@:2}")  # Portas dos leechers
    local timeout="${TIMEOUT:-120}"
    local inicio
    inicio=$(date +%s)

    echo ""
    echo -e "  ${CYAN}Aguardando downloads (timeout: ${timeout}s)...${NC}"

    while true; do
        local todos_prontos=true
        for porta in "${portas[@]}"; do
            local caminho="downloads/peer${porta}_${arquivo}"
            if [ ! -f "$caminho" ]; then
                todos_prontos=false
                break
            fi
        done

        if $todos_prontos; then
            echo -e "\n  ${GREEN}✅ Todos os downloads concluídos!${NC}"
            break
        fi

        local agora
        agora=$(date +%s)
        local decorrido=$((agora - inicio))

        if [ "$decorrido" -ge "$timeout" ]; then
            echo -e "\n  ${YELLOW}⏰ Timeout atingido ($timeout s).${NC}"
            break
        fi

        printf "  Aguardando... %ds / %ds\r" "$decorrido" "$timeout"
        sleep 2
    done
}

# ---------------------------------------------------------------------------
# Função: verificar integridade SHA-256
# ---------------------------------------------------------------------------
verificar_integridade() {
    local arquivo_orig="arquivos/$1"
    local portas=("${@:2}")

    echo ""
    echo -e "${BOLD}================================================================${NC}"
    echo -e "  ${BOLD}VERIFICAÇÃO DE INTEGRIDADE${NC}"
    echo -e "${BOLD}================================================================${NC}"

    if [ ! -f "$arquivo_orig" ]; then
        echo -e "  ${RED}Arquivo original não encontrado: $arquivo_orig${NC}"
        return
    fi

    local hash_orig
    hash_orig=$(sha256sum "$arquivo_orig" | awk '{print $1}')
    echo -e "  Hash original: ${CYAN}${hash_orig:0:32}...${NC}"
    echo ""

    local todos_ok=true
    for porta in "${portas[@]}"; do
        local caminho="downloads/peer${porta}_$1"
        if [ -f "$caminho" ]; then
            local hash_baixado
            hash_baixado=$(sha256sum "$caminho" | awk '{print $1}')
            if [ "$hash_baixado" = "$hash_orig" ]; then
                echo -e "  Peer $porta -> ${GREEN}✅ ÍNTEGRO${NC} | Hash: ${hash_baixado:0:32}..."
            else
                echo -e "  Peer $porta -> ${RED}❌ CORROMPIDO${NC}"
                echo -e "             Esperado:   ${hash_orig:0:32}..."
                echo -e "             Calculado:  ${hash_baixado:0:32}..."
                todos_ok=false
            fi
        else
            echo -e "  Peer $porta -> ${YELLOW}⏳ Arquivo não encontrado${NC}"
            todos_ok=false
        fi
    done

    echo ""
    if $todos_ok; then
        echo -e "  ${GREEN}${BOLD}✅ TODOS OS ARQUIVOS ÍNTEGROS!${NC}"
    else
        echo -e "  ${YELLOW}⚠️  Alguns arquivos podem ainda estar sendo baixados.${NC}"
    fi
    echo -e "${BOLD}================================================================${NC}"
}

# ---------------------------------------------------------------------------
# Cenário 1: 2 Peers | File A (10 KB) | Bloco 1 KB
# ---------------------------------------------------------------------------
cenario_1() {
    echo -e "${BOLD}CENÁRIO 1: 2 Peers | File A (10 KB) | Bloco 1 KB${NC}"
    mkdir -p downloads
    iniciar_peer 8001 "127.0.0.1:8002" "arquivos/file_a.bin" 1024
    iniciar_peer 8002 "127.0.0.1:8001" "" 1024
    aguardar_downloads "file_a.bin" 8002
    verificar_integridade "file_a.bin" 8002
}

# ---------------------------------------------------------------------------
# Cenário 2: 4 Peers em Anel | File B (1 MB) | Bloco 1 KB
# ---------------------------------------------------------------------------
cenario_2() {
    echo -e "${BOLD}CENÁRIO 2: 4 Peers em Anel | File B (1 MB) | Bloco 1 KB${NC}"
    mkdir -p downloads
    iniciar_peer 8001 "127.0.0.1:8002" "arquivos/file_b.bin" 1024
    iniciar_peer 8002 "127.0.0.1:8001,127.0.0.1:8003" "" 1024
    iniciar_peer 8003 "127.0.0.1:8002,127.0.0.1:8004" "" 1024
    iniciar_peer 8004 "127.0.0.1:8003" "" 1024
    aguardar_downloads "file_b.bin" 8002 8003 8004
    verificar_integridade "file_b.bin" 8002 8003 8004
}

# ---------------------------------------------------------------------------
# Cenário 3: 2 Peers | File B (1 MB) | Bloco 4 KB
# ---------------------------------------------------------------------------
cenario_3() {
    echo -e "${BOLD}CENÁRIO 3: 2 Peers | File B (1 MB) | Bloco 4 KB${NC}"
    mkdir -p downloads
    iniciar_peer 8001 "127.0.0.1:8002" "arquivos/file_b.bin" 4096
    iniciar_peer 8002 "127.0.0.1:8001" "" 4096
    aguardar_downloads "file_b.bin" 8002
    verificar_integridade "file_b.bin" 8002
}

# ---------------------------------------------------------------------------
# Cenário 4: 4 Peers | File C (10 MB) | Bloco 1 KB
# ---------------------------------------------------------------------------
cenario_4() {
    echo -e "${BOLD}CENÁRIO 4: 4 Peers | File C (10 MB) | Bloco 1 KB${NC}"
    mkdir -p downloads
    iniciar_peer 8001 "127.0.0.1:8002" "arquivos/file_c.bin" 1024
    iniciar_peer 8002 "127.0.0.1:8001,127.0.0.1:8003" "" 1024
    iniciar_peer 8003 "127.0.0.1:8002,127.0.0.1:8004" "" 1024
    iniciar_peer 8004 "127.0.0.1:8003" "" 1024
    aguardar_downloads "file_c.bin" 8002 8003 8004
    verificar_integridade "file_c.bin" 8002 8003 8004
}

# ---------------------------------------------------------------------------
# Cenário 5: 2 Peers | File A (20 KB) | Bloco 1 KB
# ---------------------------------------------------------------------------
cenario_5() {
    echo -e "${BOLD}CENÁRIO 5: 2 Peers | File A (20 KB) | Bloco 1 KB${NC}"
    mkdir -p downloads
    iniciar_peer 8001 "127.0.0.1:8002" "arquivos/file_a_20k.bin" 1024
    iniciar_peer 8002 "127.0.0.1:8001" "" 1024
    aguardar_downloads "file_a_20k.bin" 8002
    verificar_integridade "file_a_20k.bin" 8002
}

# ---------------------------------------------------------------------------
# Menu interativo
# ---------------------------------------------------------------------------
menu() {
    echo ""
    echo -e "${BOLD}╔══════════════════════════════════════════════════════════╗${NC}"
    echo -e "${BOLD}║      TP2 - Sistemas Distribuídos - CEFET-MG              ║${NC}"
    echo -e "${BOLD}╠══════════════════════════════════════════════════════════╣${NC}"
    echo -e "${BOLD}║  [1]${NC} Base: 2 Peers | File A (10 KB) | Bloco 1 KB          ${BOLD}║${NC}"
    echo -e "${BOLD}║  [2]${NC} Escala: 4 Peers em Anel | File B (1 MB) | Bloco 1 KB ${BOLD}║${NC}"
    echo -e "${BOLD}║  [3]${NC} Fragmentação: 2 Peers | File B (1 MB) | Bloco 4 KB   ${BOLD}║${NC}"
    echo -e "${BOLD}║  [4]${NC} Estabilidade: 4 Peers | File C (10 MB) | Bloco 1 KB  ${BOLD}║${NC}"
    echo -e "${BOLD}║  [5]${NC} Variação: 2 Peers | File A (20 KB) | Bloco 1 KB      ${BOLD}║${NC}"
    echo -e "${BOLD}║  [0]${NC} Sair                                                  ${BOLD}║${NC}"
    echo -e "${BOLD}╚══════════════════════════════════════════════════════════╝${NC}"
    echo ""
    read -rp "  Escolha o cenário: " opcao

    case "$opcao" in
        1) cenario_1 ;;
        2) cenario_2 ;;
        3) cenario_3 ;;
        4) cenario_4 ;;
        5) cenario_5 ;;
        0) echo "Saindo..."; exit 0 ;;
        *) echo -e "${RED}Opção inválida.${NC}"; menu ;;
    esac
}

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
CENARIO="${1:-}"
TIMEOUT="${2:-120}"

# Verifica se Python está disponível
if ! command -v python3 &>/dev/null; then
    echo -e "${RED}python3 não encontrado. Instale o Python 3.8+${NC}"
    exit 1
fi

echo ""
echo -e "${BOLD}${CYAN}================================================${NC}"
echo -e "${BOLD}${CYAN}  TP2 SD CEFET-MG | Automação de Testes P2P${NC}"
echo -e "${BOLD}${CYAN}================================================${NC}"

# Verifica se os arquivos de teste existem
if [ ! -d "arquivos" ]; then
    echo -e "${YELLOW}  Pasta 'arquivos/' não encontrada.${NC}"
    echo -e "  Execute primeiro: ${CYAN}python3 gerar_arquivos.py${NC}"
fi

if [ -n "$CENARIO" ]; then
    case "$CENARIO" in
        1) cenario_1 ;;
        2) cenario_2 ;;
        3) cenario_3 ;;
        4) cenario_4 ;;
        5) cenario_5 ;;
        *) echo -e "${RED}Cenário inválido: $CENARIO${NC}"; exit 1 ;;
    esac
else
    menu
fi

# Aguarda input antes de encerrar (para visualizar logs)
echo ""
read -rp "  Pressione Enter para encerrar os peers e sair..." _
