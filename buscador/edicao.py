"""Edição pedida pela pessoa: "Sol Ring (CMM)" no campo da busca ou "1 Sol Ring (CMM) 410" na lista colada.

A loja busca só pelo nome, e as edições aparecem na página do produto (que o programa já lê): a busca
continua a mesma, e a página só separa as ofertas da edição pedida (`daEdicao` em app.js). Para isso,
cada edição pedida vai para a página com o código do Scryfall ("cmm", o mesmo do ícone da loja quase
sempre) e o nome dela ("commander masters", para as lojas que escrevem o nome em inglês).

O número de coleção (410) e a arte (borda estendida, showcase) ficam de fora: a loja não mostra o número.
"""

import re

from buscador.scryfall import edicoes_do_scryfall
from buscador.texto import clean_card_name, norm

# "(CMM)", "(CMM) 410", "(PLST) LRW-256", "(SLD) 123★" no fim; também o nome: "(Commander Masters)"
FIM_RE = re.compile(r"\s*\(([^()]{2,60})\)(\s+[\w★†-]+)?\s*$")
CODIGO_RE = re.compile(r"[A-Za-z0-9]{2,6}")
MAX_EDICOES = 4  # a mesma carta em várias linhas (deck e sideboard) pode pedir edições diferentes


def _conhecidas():
    """(nome -> código, códigos) do Scryfall, ou None se a lista de edições não pôde ser lida."""
    return edicoes_do_scryfall()


def codigo_de(texto, conhecidas=None, so_codigo=False):
    """Código da edição escrita entre parênteses ("CMM" ou "Commander Masters"); "" se não for edição.

    Com a lista do Scryfall, só vale edição que ela conhece (o código ou, se não for só_código, o nome).
    Sem ela (sem rede), vale o que tem cara de código: na lista colada, qualquer um de 2 a 6 letras e
    números (o formato das listas exportadas); no campo da busca, só em maiúsculas ou com número, para
    não confundir com o que a loja escreve entre parênteses ("Sol Ring (Human)").
    """
    texto = clean_card_name(texto or "")
    if conhecidas is not None:
        nomes, codigos = conhecidas
        if CODIGO_RE.fullmatch(texto) and texto.lower() in codigos:
            return texto.lower()
        return "" if so_codigo else (nomes.get(norm(texto)) or "")
    if not CODIGO_RE.fullmatch(texto):
        return ""
    if so_codigo or texto.isupper() or re.search(r"\d", texto):
        return texto.lower()
    return ""


def separar(texto):
    """Campo da busca: "Sol Ring (CMM)" -> ("Sol Ring", ["cmm"]). Sem edição: (texto, [])."""
    texto = clean_card_name(texto or "")
    m = FIM_RE.search(texto)
    if not m or not texto[: m.start()].strip():
        return texto, []
    codigo = codigo_de(m.group(1), _conhecidas())
    return (clean_card_name(texto[: m.start()]), [codigo]) if codigo else (texto, [])


def da_linha(linha):
    """Lista colada: códigos das edições no fim da linha ("1 Sol Ring (CMM) 410" -> ["cmm"])."""
    linha = clean_card_name(linha or "")
    achados = []
    while True:
        m = FIM_RE.search(linha)
        if not m or not CODIGO_RE.fullmatch(m.group(1).strip()):
            break
        achados.append(m.group(1).strip())
        linha = linha[: m.start()]
    if not achados:
        return []
    conhecidas = _conhecidas()
    codigos = [codigo_de(c, conhecidas, so_codigo=True) for c in reversed(achados)]
    return list(dict.fromkeys(c for c in codigos if c))


def limpar_codigos(codigos):
    """Códigos que vieram da página: só os que têm cara de código, sem repetir, no máximo MAX_EDICOES."""
    if not isinstance(codigos, list):
        return []
    limpos = [str(c).strip().lower() for c in codigos if isinstance(c, str) and CODIGO_RE.fullmatch(c.strip())]
    return list(dict.fromkeys(limpos))[:MAX_EDICOES]


def para_pagina(codigos):
    """O que a página usa para separar as ofertas: {codigos, nomes, texto}; None sem edição pedida.
    nomes: os nomes das edições no Scryfall (normalizados), para as lojas que escrevem o nome."""
    codigos = limpar_codigos(codigos)
    if not codigos:
        return None
    conhecidas = _conhecidas()
    nomes = sorted(n for n, c in conhecidas[0].items() if c in codigos) if conhecidas else []
    return {"codigos": codigos, "nomes": nomes, "texto": ", ".join(c.upper() for c in codigos)}
