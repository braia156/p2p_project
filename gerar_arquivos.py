"""
gerar_arquivos.py - Utilitário para Geração dos Arquivos de Teste
=================================================================
Trabalho Prático 2 - Sistemas Distribuídos - CEFET-MG

Gera os arquivos de teste com bytes aleatórios e calcula seus hashes SHA-256.
Os hashes são salvos em um arquivo 'hashes.txt' para comparação posterior.

Uso:
  python gerar_arquivos.py
  python gerar_arquivos.py --dir minha_pasta   # salva em pasta personalizada
"""

import os
import sys
import hashlib
import argparse
import random
import time

# ===========================================================================
# DEFINIÇÃO DOS ARQUIVOS DE TESTE (conforme Tabela 1 do enunciado)
# ===========================================================================
ARQUIVOS_TESTE = [
    # (nome,           tamanho em bytes, descrição)
    ("file_a.bin",    10 * 1024,         "File A - 10 KB  (teste base, poucos blocos)"),
    ("file_a_20k.bin",20 * 1024,         "File A - 20 KB  (variação)"),
    ("file_b.bin",     1 * 1024 * 1024,  "File B - 1 MB   (arquivo médio)"),
    ("file_b_5m.bin",  5 * 1024 * 1024,  "File B - 5 MB   (variação)"),
    ("file_c.bin",    10 * 1024 * 1024,  "File C - 10 MB  (arquivo grande)"),
]


def calcular_sha256(caminho: str) -> str:
    """Calcula o hash SHA-256 de um arquivo."""
    sha = hashlib.sha256()
    with open(caminho, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha.update(chunk)
    return sha.hexdigest()


def gerar_arquivo(caminho: str, tamanho: int) -> str:
    """
    Gera um arquivo com bytes pseudoaleatórios.
    Usa os.urandom para garantir conteúdo único (impossível de adivinhar).
    Retorna o hash SHA-256 do arquivo gerado.
    """
    sha = hashlib.sha256()
    chunk_size = 65536  # Escreve em chunks de 64 KB para eficiência de memória

    with open(caminho, "wb") as f:
        escrito = 0
        while escrito < tamanho:
            restante = tamanho - escrito
            chunk = os.urandom(min(chunk_size, restante))
            f.write(chunk)
            sha.update(chunk)
            escrito += len(chunk)

    return sha.hexdigest()


def formatar_tamanho(bytes_: int) -> str:
    """Formata um tamanho em bytes para string legível."""
    if bytes_ >= 1024 * 1024:
        return f"{bytes_ / (1024*1024):.1f} MB"
    elif bytes_ >= 1024:
        return f"{bytes_ / 1024:.1f} KB"
    return f"{bytes_} B"


def main():
    parser = argparse.ArgumentParser(
        description="Gera arquivos de teste para o TP2 de Sistemas Distribuídos"
    )
    parser.add_argument(
        "--dir", type=str, default="arquivos",
        help="Diretório onde os arquivos serão gerados (padrão: arquivos/)"
    )
    parser.add_argument(
        "--somente", type=str, default=None,
        help="Gera apenas um arquivo específico (ex: file_a.bin)"
    )
    args = parser.parse_args()

    # Cria o diretório de saída
    os.makedirs(args.dir, exist_ok=True)
    caminho_hashes = os.path.join(args.dir, "hashes.txt")

    print("=" * 65)
    print("  Gerador de Arquivos de Teste - TP2 Sistemas Distribuídos")
    print("=" * 65)
    print(f"  Diretório de saída: {os.path.abspath(args.dir)}/")
    print()

    hashes_gerados = {}

    # Carrega hashes já existentes (se houver)
    if os.path.exists(caminho_hashes):
        with open(caminho_hashes, "r") as f:
            for linha in f:
                linha = linha.strip()
                if " " in linha:
                    h, nome = linha.split(" ", 1)
                    hashes_gerados[nome.strip()] = h.strip()

    for nome, tamanho, descricao in ARQUIVOS_TESTE:
        # Filtra se --somente foi especificado
        if args.somente and nome != args.somente:
            continue

        caminho = os.path.join(args.dir, nome)
        tamanho_fmt = formatar_tamanho(tamanho)

        if os.path.exists(caminho):
            # Arquivo já existe: apenas calcula o hash atual
            print(f"  [JÁ EXISTE] {descricao}")
            hash_atual = calcular_sha256(caminho)
            hashes_gerados[nome] = hash_atual
            print(f"             SHA-256: {hash_atual}")
        else:
            # Gera o arquivo novo
            print(f"  [GERANDO]   {descricao} ...")
            inicio = time.time()
            hash_gerado = gerar_arquivo(caminho, tamanho)
            duracao = time.time() - inicio
            hashes_gerados[nome] = hash_gerado
            print(f"             SHA-256: {hash_gerado}")
            print(f"             Tempo:   {duracao:.2f}s | Tamanho: {tamanho_fmt}")

        print()

    # Salva o arquivo de hashes
    with open(caminho_hashes, "w") as f:
        for nome, hash_ in hashes_gerados.items():
            f.write(f"{hash_}  {nome}\n")

    print(f"  Hashes salvos em: {caminho_hashes}")
    print()
    print("  Para verificar integridade após download, use:")
    print("    sha256sum -c arquivos/hashes.txt")
    print("  Ou no Windows PowerShell:")
    print("    Get-FileHash arquivos/<nome> -Algorithm SHA256")
    print("=" * 65)


if __name__ == "__main__":
    main()
