"""Compara a base de nomes recém-gerada com a do último commit.

Uso (na pasta do projeto):
    py .claude/skills/publicar-versao/scripts/comparar_nomes.py [commit]

Sai com 1 quando a base nova parece incompleta (ver MAX_SAIRAM e os nomes em português).
"""

import json
import subprocess
import sys
from pathlib import Path

BASE = "buscador/dados/nomes.jsonl"
MAX_SAIRAM = 20  # o Scryfall tira ou renomeia uma ou outra carta; muitas de uma vez é base pela metade


def ler(texto):
    """(total de cartas, {nome em inglês: (ids das imagens, nomes em português)}); a 1ª linha é o cabeçalho.

    Umas poucas cartas diferentes têm o mesmo nome em inglês; aqui elas viram uma só.
    """
    cartas = [json.loads(linha) for linha in texto.splitlines()[1:] if linha]
    por_nome = {}
    for nome, imagem, portugues in cartas:
        imagens, nomes = por_nome.setdefault(nome, (set(), set()))
        imagens.add(imagem)
        nomes.update(portugues)
    return len(cartas), por_nome


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    raiz = Path(__file__).resolve().parents[4]
    commit = sys.argv[1] if len(sys.argv) > 1 else "HEAD"
    total_antes, antes = ler(subprocess.run(["git", "show", f"{commit}:{BASE}"], cwd=raiz,
                                            capture_output=True, check=True).stdout.decode("utf-8"))
    total, agora = ler((raiz / BASE).read_text(encoding="utf-8"))

    sairam, entraram = sorted(antes.keys() - agora.keys()), sorted(agora.keys() - antes.keys())
    comuns = antes.keys() & agora.keys()
    perderam = sorted(n for n in comuns if antes[n][1] and not agora[n][1])
    print(f"{total} cartas (eram {total_antes})")
    for titulo, nomes in (("entraram", entraram), ("saíram", sairam), ("perderam o nome em português", perderam)):
        print(f"{titulo}: {len(nomes)}", *nomes[:15], sep="\n  ")
    print(f"imagem trocada: {sum(antes[n][0] != agora[n][0] for n in comuns)}")

    if len(sairam) > MAX_SAIRAM or perderam:
        sys.exit("ATENÇÃO: a base nova pode estar incompleta. Confira antes de publicar.")
    print("Base nova sem sinal de problema.")


if __name__ == "__main__":
    main()
