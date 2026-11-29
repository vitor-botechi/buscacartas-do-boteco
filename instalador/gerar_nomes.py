"""Gera buscador/dados/nomes.jsonl: o nome de todas as cartas (inglês e português) e a imagem pequena de
cada uma, para o autocompletar do campo da carta, o "Você quis dizer" e o "Apenas nome exato".

Uso (na pasta do projeto), antes de gerar o .exe de uma versão nova:
    py instalador/gerar_nomes.py

Fontes (Scryfall, sem afiliação):
  - nomes em inglês e imagem: o arquivo "oracle cards" (uma carta por nome, ~25 MB compactado), baixado
    de data.scryfall.io, que não conta no limite de consultas;
  - nomes em português: a busca "lang:pt" com todas as impressões (~220 páginas), uma página por
    segundo (o Scryfall aceita 2 por segundo nessa busca; ver scryfall.py).

Leva uns 5 minutos. Quem usa o programa nunca faz isso: o arquivo vai pronto dentro do .exe, e o
programa só busca, uma vez por semana, as cartas lançadas depois (nomes.Base.atualizar).

Formato: a 1ª linha é {"versao", "gerado", "fonte"}; as outras, uma carta por linha (o git guarda só as
linhas que mudam): ["Nome em inglês", "id da imagem no Scryfall", ["Nome em português", ...]], com os
nomes em português do mais usado para o menos usado.
"""

import datetime
import gzip
import io
import json
import os
import sys
import time
from collections import Counter, defaultdict

import requests

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from buscador.nomes import ARQUIVO_BASE, cabe_na_base, nome_impresso  # noqa: E402
from buscador.scryfall import SCRY_API, SCRY_HEADERS  # noqa: E402

PAUSA = 1.0  # segundos entre as páginas da busca


def baixar_oracle():
    r = requests.get(f"{SCRY_API}/bulk-data/oracle-cards", headers=SCRY_HEADERS, timeout=30)
    r.raise_for_status()
    info = r.json()
    url = info.get("jsonl_download_uri") or info.get("download_uri")
    print(f"Baixando {url} ...")
    r = requests.get(url, headers=SCRY_HEADERS, timeout=300)
    r.raise_for_status()
    dados = r.content
    if url.endswith(".gz"):
        dados = gzip.decompress(dados)
    texto = dados.decode("utf-8")
    if url.endswith(".jsonl") or url.endswith(".jsonl.gz"):
        return [json.loads(linha) for linha in io.StringIO(texto) if linha.strip()]
    return json.loads(texto)


def nomes_em_portugues():
    pt = defaultdict(Counter)
    pagina, total = 1, 0
    while True:
        r = requests.get(f"{SCRY_API}/cards/search", headers=SCRY_HEADERS, timeout=30, params={
            "q": "lang:pt game:paper", "unique": "prints", "include_multilingual": "true", "page": pagina})
        if r.status_code == 429:
            print("O Scryfall pediu para esperar: 60 s")
            time.sleep(60)
            continue
        r.raise_for_status()
        dados = r.json()
        for c in dados.get("data", []):
            nome = nome_impresso(c)
            if nome and c.get("name"):
                pt[c["name"]][nome] += 1
        total = dados.get("total_cards", total)
        print(f"  português: página {pagina} ({min(pagina * 175, total)} de {total})", end="\r")
        if not dados.get("has_more"):
            break
        pagina += 1
        time.sleep(PAUSA)
    print()
    return pt


def main():
    cartas = [c for c in baixar_oracle() if cabe_na_base(c)]
    print(f"{len(cartas)} cartas em inglês")
    pt = nomes_em_portugues()
    linhas = []
    for c in sorted(cartas, key=lambda c: c["name"]):
        nomes = [n for n, _ in pt.get(c["name"], Counter()).most_common() if n != c["name"]]
        linhas.append(json.dumps([c["name"], c["id"], nomes], ensure_ascii=False, separators=(",", ":")))
    com_pt = sum(1 for c in cartas if pt.get(c["name"]))
    cabecalho = {"versao": 1, "gerado": datetime.date.today().isoformat(),
                 "fonte": "Scryfall (scryfall.com), sem afiliação"}
    os.makedirs(os.path.dirname(ARQUIVO_BASE), exist_ok=True)
    with open(ARQUIVO_BASE, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(cabecalho, ensure_ascii=False) + "\n")
        f.write("\n".join(linhas) + "\n")
    print(f"Pronto: {ARQUIVO_BASE} ({os.path.getsize(ARQUIVO_BASE) / 1e6:.1f} MB), "
          f"{len(linhas)} cartas, {com_pt} com nome em português")


if __name__ == "__main__":
    main()
