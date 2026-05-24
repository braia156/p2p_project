"""
peer.py - Nó P2P Simétrico para Transferência de Arquivos
=========================================================
Trabalho Prático 2 - Sistemas Distribuídos - CEFET-MG

Cada instância deste script representa um Peer no sistema P2P.
Um Peer atua SIMULTANEAMENTE como:
  - Servidor: aceita conexões de vizinhos e envia blocos que possui.
  - Cliente:  conecta-se a vizinhos e solicita blocos que não possui.

Uso:
  python peer.py --port <porta> --neighbors <ip:porta,...> [--file <caminho>] [--blocksize <bytes>]

Exemplos:
  # Seeder inicial (tem o arquivo):
  python peer.py --port 8001 --neighbors 127.0.0.1:8002 --file arquivos/file_a.bin

  # Leecher (não tem o arquivo):
  python peer.py --port 8002 --neighbors 127.0.0.1:8001
"""

import socket
import threading
import os
import sys
import time
import hashlib
import argparse
import struct
import json
import logging
from pathlib import Path

# ===========================================================================
# CONFIGURAÇÃO DE LOGGING
# Cada peer exibe logs com seu próprio prefixo de porta para fácil distinção.
# ===========================================================================
def configurar_log(porta: int) -> logging.Logger:
    logger = logging.getLogger(f"Peer-{porta}")
    logger.setLevel(logging.DEBUG)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        fmt = logging.Formatter(
            fmt=f"[%(asctime)s] [Peer-{porta}] %(levelname)-8s %(message)s",
            datefmt="%H:%M:%S"
        )
        handler.setFormatter(fmt)
        logger.addHandler(handler)
    return logger


# PROTOCOLO DE MENSAGENS (serialização binária simples)
# Cada mensagem é prefixada por um cabeçalho de 4 bytes (big-endian uint32)
# contendo o tamanho do payload JSON que se segue.
# Isso permite delimitar claramente mensagens sobre o stream TCP.
#
# Tipos de mensagem (campo "type" no JSON):
#   WANT_BITMAP     -> solicita o mapa de bits do vizinho
#   BITMAP          -> resposta com o mapa de bits (lista de 0/1)
#   REQUEST_BLOCK   -> solicita um bloco específico pelo índice
#   BLOCK_DATA      -> resposta com os bytes do bloco (em hex)
#   ERROR           -> indica que o bloco solicitado não está disponível

def enviar_msg(sock: socket.socket, payload: dict) -> None:
    """Serializa e envia uma mensagem pelo socket."""
    dados = json.dumps(payload).encode("utf-8")
    cabecalho = struct.pack(">I", len(dados))
    sock.sendall(cabecalho + dados)


def receber_msg(sock: socket.socket) -> dict | None:
    """Recebe e desserializa uma mensagem do socket. Retorna None se conexão encerrou."""
    try:
        # Lê exatamente 4 bytes do cabeçalho
        cab_bruto = _recv_exato(sock, 4)
        if cab_bruto is None:
            return None
        tamanho = struct.unpack(">I", cab_bruto)[0]

        # Lê o payload JSON
        payload_bruto = _recv_exato(sock, tamanho)
        if payload_bruto is None:
            return None
        return json.loads(payload_bruto.decode("utf-8"))
    except (ConnectionResetError, BrokenPipeError, OSError):
        return None


def _recv_exato(sock: socket.socket, n: int) -> bytes | None:
    """Recebe exatamente n bytes do socket (loop de leitura parcial)."""
    buf = b""
    while len(buf) < n:
        try:
            parte = sock.recv(n - len(buf))
        except OSError:
            return None
        if not parte:
            return None
        buf += parte
    return buf


class Peer:
    def __init__(
        self,
        porta: int,
        vizinhos: list[tuple[str, int]],
        caminho_arquivo: str | None = None,
        tamanho_bloco: int = 1024,
        pasta_saida: str = "downloads"
    ):
        self.porta = porta
        self.vizinhos = vizinhos               # lista de (ip, porta)
        self.tamanho_bloco = tamanho_bloco
        self.pasta_saida = pasta_saida
        self.log = configurar_log(porta)

        # --- Estado dos blocos ---
        # bitfield[i] = True  -> o peer possui o bloco i
        # bitfield[i] = False -> o peer ainda não tem o bloco i
        self.total_blocos: int = 0
        self.bitfield: list[bool] = []
        self.blocos: dict[int, bytes] = {}     
        self.lock_blocos = threading.Lock()    

        self.nome_arquivo: str = ""
        self.tamanho_arquivo: int = 0
        self.hash_original: str = ""

        # --- Controle de conclusão ---
        self.download_completo = threading.Event()

        # --- Carrega arquivo se este peer for o Seeder inicial ---
        if caminho_arquivo:
            self._carregar_arquivo_seeder(caminho_arquivo)

        # Cria a pasta de saída para downloads
        os.makedirs(pasta_saida, exist_ok=True)

    # SEEDER: Carrega o arquivo original e fragmenta em blocos
    def _carregar_arquivo_seeder(self, caminho: str) -> None:
        """Lê o arquivo do disco e fragmenta em blocos de tamanho fixo."""
        path = Path(caminho)
        if not path.exists():
            self.log.error(f"Arquivo não encontrado: {caminho}")
            sys.exit(1)

        self.nome_arquivo = path.name
        self.tamanho_arquivo = path.stat().st_size

        sha = hashlib.sha256()
        with open(caminho, "rb") as f:
            conteudo = f.read()
        sha.update(conteudo)
        self.hash_original = sha.hexdigest()

        # Fragmenta o conteúdo em blocos
        i = 0
        indice = 0
        while i < len(conteudo):
            self.blocos[indice] = conteudo[i: i + self.tamanho_bloco]
            i += self.tamanho_bloco
            indice += 1

        self.total_blocos = indice
        self.bitfield = [True] * self.total_blocos  # Seeder possui todos os blocos

        self.log.info(
            f"Arquivo carregado: '{self.nome_arquivo}' | "
            f"{self.tamanho_arquivo} bytes | "
            f"{self.total_blocos} blocos de {self.tamanho_bloco} bytes | "
            f"SHA-256: {self.hash_original[:16]}..."
        )
        self.download_completo.set()  # Seeder já está completo

    # SERVIDOR: Aceita conexões de vizinhos e responde às solicitações
    def iniciar_servidor(self) -> None:
        """Inicia o socket TCP servidor em uma thread separada."""
        t = threading.Thread(target=self._loop_servidor, daemon=True, name=f"Servidor-{self.porta}")
        t.start()

    def _loop_servidor(self) -> None:
        """Loop principal do servidor: aceita conexões e despacha workers."""
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind(("0.0.0.0", self.porta))
            srv.listen(10)
            self.log.info(f"Servidor escutando na porta {self.porta}")

            while True:
                try:
                    conn, endereco = srv.accept()
                    self.log.info(f"Conexão aceita de {endereco[0]}:{endereco[1]}")
                    # Dispara uma worker thread para atender este cliente
                    t = threading.Thread(
                        target=self._atender_cliente,
                        args=(conn, endereco),
                        daemon=True
                    )
                    t.start()
                except OSError:
                    break

    def _atender_cliente(self, conn: socket.socket, endereco: tuple) -> None:
        """
        Worker Thread do servidor.
        Processa mensagens de um cliente conectado (vizinho Leecher).
        """
        peer_id = f"{endereco[0]}:{endereco[1]}"
        with conn:
            while True:
                msg = receber_msg(conn)
                if msg is None:
                    self.log.debug(f"Conexão encerrada por {peer_id}")
                    break

                tipo = msg.get("type")

                # --- Responde ao pedido de mapa de bits ---
                if tipo == "WANT_BITMAP":
                    with self.lock_blocos:
                        bitmap_atual = list(self.bitfield)
                        total = self.total_blocos
                        nome = self.nome_arquivo
                        tamanho = self.tamanho_arquivo
                        hash_orig = self.hash_original
                        bloco_sz = self.tamanho_bloco
                    resposta = {
                        "type": "BITMAP",
                        "bitmap": [int(b) for b in bitmap_atual],
                        "total_blocos": total,
                        "nome_arquivo": nome,
                        "tamanho_arquivo": tamanho,
                        "hash_original": hash_orig,
                        "tamanho_bloco": bloco_sz,
                    }
                    enviar_msg(conn, resposta)
                    self.log.debug(f"Bitmap enviado para {peer_id}")

                # --- Responde ao pedido de bloco específico ---
                elif tipo == "REQUEST_BLOCK":
                    indice = msg.get("index")
                    with self.lock_blocos:
                        tenho = (
                            indice is not None
                            and 0 <= indice < len(self.bitfield)
                            and self.bitfield[indice]
                        )
                        dados_bloco = self.blocos.get(indice) if tenho else None

                    if dados_bloco is not None:
                        resposta = {
                            "type": "BLOCK_DATA",
                            "index": indice,
                            "data": dados_bloco.hex(),  # bytes -> string hex para JSON
                        }
                        enviar_msg(conn, resposta)
                        self.log.debug(f"Bloco {indice} enviado para {peer_id}")
                    else:
                        enviar_msg(conn, {"type": "ERROR", "msg": f"Bloco {indice} indisponível"})
                        self.log.debug(f"Bloco {indice} solicitado por {peer_id} não disponível")

                else:
                    self.log.warning(f"Mensagem desconhecida de {peer_id}: {tipo}")

    # -----------------------------------------------------------------------
    # CLIENTE: Conecta-se a vizinhos e baixa blocos faltantes
    # -----------------------------------------------------------------------
    def iniciar_cliente(self) -> None:
        """Inicia a thread do cliente P2P para buscar blocos nos vizinhos."""
        t = threading.Thread(target=self._loop_cliente, daemon=False, name=f"Cliente-{self.porta}")
        t.start()

    def _loop_cliente(self) -> None:
        """
        Loop principal do cliente.
        Faz rounds de consulta: para cada vizinho, pede o bitmap,
        identifica blocos que faltam e os solicita.
        """
        # Espera um pouco para garantir que os servidores dos vizinhos já estejam prontos
        time.sleep(1.5)

        # --- Fase 1: Descoberta de metadados ---
        # O Leecher não sabe nada sobre o arquivo ainda.
        # Consulta vizinhos até obter os metadados.
        if not self.nome_arquivo:
            self.log.info("Buscando metadados do arquivo nos vizinhos...")
            self._descobrir_metadados()

        # --- Fase 2: Download dos blocos ---
        self.log.info(
            f"Iniciando download de '{self.nome_arquivo}' | "
            f"{self.total_blocos} blocos | "
            f"Bloco: {self.tamanho_bloco} bytes"
        )

        while True:
            with self.lock_blocos:
                faltando = [i for i, tem in enumerate(self.bitfield) if not tem]

            if not faltando:
                break  # Todos os blocos obtidos!

            # Para cada vizinho, tenta baixar blocos que faltam
            for (ip, porta_viz) in self.vizinhos:
                if not faltando:
                    break
                faltando = self._baixar_de_vizinho(ip, porta_viz, faltando)

            # Se ainda faltam blocos, aguarda um momento antes de tentar novamente
            with self.lock_blocos:
                faltando_agora = [i for i, tem in enumerate(self.bitfield) if not tem]
            if faltando_agora:
                self.log.debug(f"Aguardando... {len(faltando_agora)} blocos restantes.")
                time.sleep(0.5)

        # --- Fase 3: Remontagem e verificação de integridade ---
        self._remontar_arquivo()

    def _descobrir_metadados(self) -> None:
        """Conecta aos vizinhos para obter metadados do arquivo (nome, tamanho, total de blocos)."""
        tentativas = 0
        while not self.nome_arquivo:
            for (ip, porta_viz) in self.vizinhos:
                try:
                    with socket.create_connection((ip, porta_viz), timeout=5) as s:
                        enviar_msg(s, {"type": "WANT_BITMAP"})
                        resp = receber_msg(s)
                        if resp and resp.get("type") == "BITMAP" and resp.get("total_blocos", 0) > 0:
                            self.nome_arquivo = resp["nome_arquivo"]
                            self.tamanho_arquivo = resp["tamanho_arquivo"]
                            self.total_blocos = resp["total_blocos"]
                            self.hash_original = resp["hash_original"]
                            self.tamanho_bloco = resp["tamanho_bloco"]
                            # Inicializa o bitfield como tudo ausente
                            self.bitfield = [False] * self.total_blocos
                            self.log.info(
                                f"Metadados obtidos de {ip}:{porta_viz} | "
                                f"Arquivo: '{self.nome_arquivo}' | "
                                f"{self.total_blocos} blocos"
                            )
                            return
                except (ConnectionRefusedError, OSError, TimeoutError) as e:
                    self.log.debug(f"Vizinho {ip}:{porta_viz} não disponível ainda: {e}")

            tentativas += 1
            if tentativas > 20:
                self.log.error("Não foi possível obter metadados. Encerrando.")
                sys.exit(1)
            time.sleep(1)

    def _baixar_de_vizinho(self, ip: str, porta_viz: int, faltando: list[int]) -> list[int]:
        """
        Conecta ao vizinho, consulta seu bitmap, e baixa os blocos que
        o vizinho tem e que este peer ainda não possui.
        Retorna a lista atualizada de blocos que ainda faltam.
        """
        try:
            with socket.create_connection((ip, porta_viz), timeout=10) as s:
                # Pede o bitmap do vizinho
                enviar_msg(s, {"type": "WANT_BITMAP"})
                resp = receber_msg(s)

                if not resp or resp.get("type") != "BITMAP":
                    return faltando

                bitmap_vizinho = resp.get("bitmap", [])

                # Determina quais blocos faltantes o vizinho pode fornecer
                pode_fornecer = [
                    i for i in faltando
                    if i < len(bitmap_vizinho) and bitmap_vizinho[i] == 1
                ]

                if not pode_fornecer:
                    return faltando

                self.log.info(
                    f"Vizinho {ip}:{porta_viz} pode fornecer {len(pode_fornecer)} blocos"
                )

                # Baixa cada bloco disponível
                baixados = 0
                for indice in pode_fornecer:
                    # Verifica se ainda precisa deste bloco (outro vizinho pode ter fornecido)
                    with self.lock_blocos:
                        if self.bitfield[indice]:
                            continue

                    enviar_msg(s, {"type": "REQUEST_BLOCK", "index": indice})
                    resp_bloco = receber_msg(s)

                    if resp_bloco and resp_bloco.get("type") == "BLOCK_DATA":
                        dados = bytes.fromhex(resp_bloco["data"])
                        with self.lock_blocos:
                            self.blocos[indice] = dados
                            self.bitfield[indice] = True
                        baixados += 1

                        # Progresso a cada 10 blocos ou no último
                        with self.lock_blocos:
                            total_obtidos = sum(self.bitfield)
                        if baixados % 10 == 0 or total_obtidos == self.total_blocos:
                            pct = (total_obtidos / self.total_blocos) * 100
                            self.log.info(
                                f"Progresso: {total_obtidos}/{self.total_blocos} blocos "
                                f"({pct:.1f}%) | Último bloco {indice} <- {ip}:{porta_viz}"
                            )

                if baixados > 0:
                    self.log.info(f"{baixados} blocos recebidos de {ip}:{porta_viz}")

        except (ConnectionRefusedError, OSError, TimeoutError) as e:
            self.log.debug(f"Erro ao conectar em {ip}:{porta_viz}: {e}")

        # Retorna lista atualizada de blocos que ainda faltam
        with self.lock_blocos:
            return [i for i, tem in enumerate(self.bitfield) if not tem]

    def _remontar_arquivo(self) -> None:
        """
        Junta todos os blocos na ordem correta, salva o arquivo remontado
        e verifica a integridade via SHA-256.
        """
        self.log.info("Download completo! Remontando arquivo...")

        # Constrói o caminho de saída
        caminho_saida = Path(self.pasta_saida) / f"peer{self.porta}_{self.nome_arquivo}"

        # Concatena blocos em ordem e salva
        sha = hashlib.sha256()
        with open(caminho_saida, "wb") as f:
            for i in range(self.total_blocos):
                dados = self.blocos[i]
                f.write(dados)
                sha.update(dados)

        hash_calculado = sha.hexdigest()
        tamanho_saida = caminho_saida.stat().st_size

        self.log.info(f"Arquivo salvo em: {caminho_saida}")
        self.log.info(f"Tamanho: {tamanho_saida} bytes (esperado: {self.tamanho_arquivo} bytes)")

        # Verifica integridade
        if hash_calculado == self.hash_original:
            self.log.info(
                f"✅ INTEGRIDADE OK! SHA-256: {hash_calculado[:32]}..."
            )
        else:
            self.log.error(
                f"❌ FALHA DE INTEGRIDADE!\n"
                f"  Calculado: {hash_calculado}\n"
                f"  Esperado:  {self.hash_original}"
            )

        self.download_completo.set()

    def iniciar(self) -> None:
        """Inicia o peer: sobe o servidor e, se for leecher, o cliente."""
        self.iniciar_servidor()

        # Se o peer não tem o arquivo, inicia o cliente para baixá-lo
        if not self.nome_arquivo:
            self.iniciar_cliente()
        else:
            self.log.info("Este peer é o Seeder inicial. Aguardando conexões de Leechers...")

        # Mantém o processo vivo enquanto necessário
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            self.log.info("Peer encerrado pelo usuário.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Peer P2P para transferência de arquivos (TP2 - SD CEFET-MG)"
    )
    parser.add_argument(
        "--port", type=int, required=True,
        help="Porta TCP deste peer (ex: 8001)"
    )
    parser.add_argument(
        "--neighbors", type=str, default="",
        help="Lista de vizinhos no formato ip:porta,ip:porta (ex: 127.0.0.1:8002,127.0.0.1:8003)"
    )
    parser.add_argument(
        "--file", type=str, default=None,
        help="Caminho do arquivo a ser compartilhado (apenas para o Seeder inicial)"
    )
    parser.add_argument(
        "--blocksize", type=int, default=1024,
        help="Tamanho de cada bloco em bytes (padrão: 1024)"
    )
    parser.add_argument(
        "--output", type=str, default="downloads",
        help="Pasta onde os arquivos baixados serão salvos (padrão: downloads/)"
    )
    return parser.parse_args()


def parsear_vizinhos(texto: str) -> list[tuple[str, int]]:
    """Converte string 'ip:porta,ip:porta' em lista de tuplas (ip, porta)."""
    vizinhos = []
    if not texto.strip():
        return vizinhos
    for entrada in texto.split(","):
        entrada = entrada.strip()
        if not entrada:
            continue
        partes = entrada.split(":")
        if len(partes) != 2:
            print(f"Formato inválido de vizinho: '{entrada}'. Use ip:porta")
            sys.exit(1)
        ip, porta = partes[0].strip(), int(partes[1].strip())
        vizinhos.append((ip, porta))
    return vizinhos



if __name__ == "__main__":
    args = parse_args()
    vizinhos = parsear_vizinhos(args.neighbors)

    peer = Peer(
        porta=args.port,
        vizinhos=vizinhos,
        caminho_arquivo=args.file,
        tamanho_bloco=args.blocksize,
        pasta_saida=args.output,
    )
    peer.iniciar()
