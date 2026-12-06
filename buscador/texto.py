"""Funções de texto: normalização e limpeza de nomes de cartas."""

import re
import unicodedata


def norm(s):
    for ch in "’‘´`":
        s = s.replace(ch, "'")
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).lower().strip()


INVISIBLE_CHARS = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"))  # zero-width, comuns ao copiar de sites


def clean_card_name(text):
    """Tira espaços nas pontas, junta espaços repetidos e remove espaços 'invisíveis' de textos copiados."""
    return " ".join(text.translate(INVISIBLE_CHARS).split())


def is_art_card(name):
    """Art Card (carta de arte, sem efeito no jogo): 'Thalia, Guardiã de Thraben (Art Card)'."""
    return bool(re.search(r"\bart (card|series)\b", norm(name)))

def suffixes(name):
    """O que strip_suffix tira, de fora para dentro: 'Sorte Inesperada (Unexpected Windfall)' ->
    ['Unexpected Windfall']."""
    found = []
    while True:
        m = re.search(r"\s*\(([^)]*)\)\s*$", name)
        if not m:
            return found
        found.append(m.group(1).strip())
        name = name[: m.start()]


def frente(nome):
    """Frente de uma carta de duas faces: "A // B" -> "A"; "" se o nome não tem "//".

    As lojas do padrão LigaMagic escrevem as cartas de duas faces e as com aventura só com a frente
    ("Tatuzão da Bronze / Brass's Tunnel-Grinder"), e a busca pelo nome inteiro não acha nada. As cartas
    divididas ("Fire // Ice") vêm com o nome inteiro, e a frente sozinha ("Fire") acharia muita coisa:
    por isso a busca tenta primeiro o nome inteiro e, se não achar, a frente.
    """
    if "//" not in (nome or ""):
        return ""
    return nome.split("//")[0].strip()


def strip_suffix(name):
    """'Sol Ring (Human)' -> 'Sol Ring'; 'Ilha (#266)' -> 'Ilha'."""
    prev = None
    while prev != name:
        prev = name
        name = re.sub(r"\s*\([^)]*\)\s*$", "", name)
    return name.strip()
