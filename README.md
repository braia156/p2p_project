# TP2 - Transferência de Arquivos Peer-to-Peer
### Sistemas Distribuídos | CEFET-MG | 2025/2

Sistema elementar de transferência de arquivos P2P implementado em Python puro
(usando apenas `socket`, `threading` e bibliotecas da biblioteca padrão).

---

## 📁 Estrutura do Projeto

```
p2p_project/
├── peer.py            # Implementação principal do nó P2P
├── gerar_arquivos.py  # Gera os arquivos de teste com bytes aleatórios
├── rodar_testes.py    # Automação dos cenários (menu interativo, Windows/Linux/macOS)
├── rodar_testes.sh    # Automação via Bash (Linux/macOS)
├── README.md          # Este arquivo
├── arquivos/          # (criado ao rodar gerar_arquivos.py)
│   ├── file_a.bin
│   ├── file_b.bin
│   ├── file_c.bin
│   └── hashes.txt
└── downloads/         # (criado automaticamente pelos peers leechers)
    └── peer8002_file_a.bin  ...
```

---

## ⚙️ Requisitos

- **Python 3.10+** (sem dependências externas — apenas biblioteca padrão)
- Linux, macOS ou Windows

---

## 🚀 Início Rápido

### 1. Gerar os arquivos de teste

```bash
python gerar_arquivos.py
```

Isso cria a pasta `arquivos/` com File A (10 KB), File B (1 MB) e File C (10 MB)
e salva os hashes SHA-256 originais em `arquivos/hashes.txt`.

---

### 2. Executar um cenário de teste

#### Opção A — Script de automação (recomendado)

```bash
# Menu interativo:
python rodar_testes.py

# Ou diretamente:
python rodar_testes.py --cenario 1    # 2 peers, File A
python rodar_testes.py --cenario 2    # 4 peers em anel, File B
python rodar_testes.py --cenario 4    # 4 peers, File C (grande)
```

No Linux/macOS, também pode usar o shell script:
```bash
chmod +x rodar_testes.sh
./rodar_testes.sh 1     # Cenário 1
./rodar_testes.sh 2     # Cenário 2
```

#### Opção B — Execução manual em terminais separados

Abra **terminais separados** para cada peer:

**Terminal 1 (Seeder — porta 8001):**
```bash
python peer.py --port 8001 --neighbors 127.0.0.1:8002 --file arquivos/file_a.bin
```

**Terminal 2 (Leecher — porta 8002):**
```bash
python peer.py --port 8002 --neighbors 127.0.0.1:8001
```

---

## 📋 Cenários de Teste (conforme Tabela 1 do Enunciado)

| # | Peers | Arquivo   | Bloco | Objetivo |
|---|-------|-----------|-------|----------|
| 1 | 2     | 10 KB     | 1 KB  | Validar transferência básica |
| 2 | 4 (anel) | 1 MB  | 1 KB  | Comportamento cooperativo |
| 3 | 2     | 1 MB      | 4 KB  | Impacto do tamanho do bloco |
| 4 | 4 (anel) | 10 MB | 1 KB  | Estabilidade em grandes transferências |
| 5 | 2     | 20 KB     | 1 KB  | Variação do File A |
| 6 | 4 (anel) | 5 MB  | 4 KB  | Variação combinada |

---

## 🔧 Parâmetros do `peer.py`

| Argumento     | Obrigatório | Descrição |
|---------------|-------------|-----------|
| `--port`      | ✅           | Porta TCP deste peer (ex: 8001) |
| `--neighbors` | ✅           | Vizinhos: `ip:porta,ip:porta` |
| `--file`      | ❌           | Caminho do arquivo (somente Seeder) |
| `--blocksize` | ❌           | Tamanho do bloco em bytes (padrão: 1024) |
| `--output`    | ❌           | Pasta de saída (padrão: `downloads/`) |

---

## 🧪 Verificação de Integridade Manual

Após o download, o peer exibe automaticamente o resultado da verificação SHA-256.
Para verificar manualmente no terminal:

```bash
# Linux/macOS:
sha256sum arquivos/file_a.bin
sha256sum downloads/peer8002_file_a.bin

# Windows PowerShell:
Get-FileHash arquivos\file_a.bin -Algorithm SHA256
Get-FileHash downloads\peer8002_file_a.bin -Algorithm SHA256
```

---

## 🏗️ Arquitetura e Decisões de Projeto

### Modelo P2P Simétrico Puro
Cada `peer.py` opera como **servidor e cliente simultaneamente**:
- **Servidor** (thread `Servidor-<porta>`): escuta conexões TCP e responde a pedidos de bitmap e blocos.
- **Cliente** (thread `Cliente-<porta>`): conecta a vizinhos, descobre metadados e baixa blocos faltantes.

### Protocolo de Mensagens
Mensagens JSON prefixadas por 4 bytes (big-endian uint32) com o tamanho do payload:

```
[4 bytes: tamanho] [N bytes: JSON payload]
```

Tipos de mensagem:
| Tipo            | Direção           | Conteúdo |
|-----------------|-------------------|----------|
| `WANT_BITMAP`   | Cliente → Servidor | Solicita o mapa de bits |
| `BITMAP`        | Servidor → Cliente | Array de 0/1 + metadados do arquivo |
| `REQUEST_BLOCK` | Cliente → Servidor | `{ index: N }` |
| `BLOCK_DATA`    | Servidor → Cliente | `{ index: N, data: "<hex>" }` |
| `ERROR`         | Servidor → Cliente | Bloco indisponível |

### Gerenciamento de Blocos (Bitfield)
- Array booleano `bitfield[i]` onde `True` = peer possui o bloco `i`.
- Acesso protegido por `threading.Lock()` para segurança em operações concorrentes.
- Ao receber um bloco, o Leecher atualiza o bitfield **imediatamente**, tornando-se Seeder parcial daquele bloco.

### Fragmentação
- O Seeder lê o arquivo completo e divide em chunks de `blocksize` bytes.
- O último bloco pode ser menor que os demais (resto da divisão).
- Os bytes são armazenados em memória como `dict[int, bytes]`.

### Serialização dos Dados de Bloco
Os bytes do bloco são convertidos para string hexadecimal (`bytes.hex()`) antes de serem inseridos no payload JSON. Isso evita problemas de encoding e é compatível com JSON puro.

---

## 📊 Exemplo de Log de Execução

```
[14:23:01] [Peer-8001] INFO     Arquivo carregado: 'file_a.bin' | 10240 bytes | 10 blocos | SHA-256: 3a9f12...
[14:23:01] [Peer-8001] INFO     Servidor escutando na porta 8001
[14:23:03] [Peer-8002] INFO     Servidor escutando na porta 8002
[14:23:04] [Peer-8001] INFO     Conexão aceita de 127.0.0.1:54321
[14:23:04] [Peer-8002] INFO     Metadados obtidos de 127.0.0.1:8001 | Arquivo: 'file_a.bin' | 10 blocos
[14:23:04] [Peer-8002] INFO     Iniciando download de 'file_a.bin' | 10 blocos | Bloco: 1024 bytes
[14:23:04] [Peer-8002] INFO     Vizinho 127.0.0.1:8001 pode fornecer 10 blocos
[14:23:04] [Peer-8002] INFO     Progresso: 10/10 blocos (100.0%) | Último bloco 9 <- 127.0.0.1:8001
[14:23:04] [Peer-8002] INFO     10 blocos recebidos de 127.0.0.1:8001
[14:23:04] [Peer-8002] INFO     Download completo! Remontando arquivo...
[14:23:04] [Peer-8002] INFO     Arquivo salvo em: downloads/peer8002_file_a.bin
[14:23:04] [Peer-8002] INFO     ✅ INTEGRIDADE OK! SHA-256: 3a9f12...
```
