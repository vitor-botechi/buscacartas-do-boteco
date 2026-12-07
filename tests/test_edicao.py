"""Edição pedida pela pessoa ("Sol Ring (CMM)"): leitura no campo da busca e na lista colada.
A lista de edições do Scryfall é a pequena de tests/conftest.py (edicoes_de_teste)."""

import pytest

from buscador import edicao, scryfall
from buscador.lista import edicoes_da_linha, ler_lista


@pytest.mark.parametrize("texto, esperado", [
    ("Sol Ring (CMM)", ("Sol Ring", ["cmm"])),
    ("Sol Ring (cmm)", ("Sol Ring", ["cmm"])),
    ("Sol Ring (CMM) 410", ("Sol Ring", ["cmm"])),
    ("  Sol Ring   (Commander Masters) ", ("Sol Ring", ["cmm"])),  # o nome da edição também vale
    ("Sol Ring", ("Sol Ring", [])),
    ("Sol Ring (Human)", ("Sol Ring (Human)", [])),  # não é edição: busca como sempre
    ("Ilha (#266)", ("Ilha (#266)", [])),
    ("Sorte Inesperada (Unexpected Windfall)", ("Sorte Inesperada (Unexpected Windfall)", [])),
    ("Sol Ring (XYZ)", ("Sol Ring (XYZ)", [])),  # código que o Scryfall não conhece
    ("(CMM)", ("(CMM)", [])),  # sem nome, não há o que buscar
])
def test_separar_o_campo_da_busca(texto, esperado):
    assert edicao.separar(texto) == esperado


def test_sem_a_lista_do_scryfall_vale_o_que_parece_codigo(monkeypatch):
    monkeypatch.setattr(edicao, "_conhecidas", lambda: None)  # sem rede
    assert edicao.separar("Sol Ring (CMM)") == ("Sol Ring", ["cmm"])
    assert edicao.separar("Sol Ring (C21)") == ("Sol Ring", ["c21"])
    assert edicao.separar("Sol Ring (Human)") == ("Sol Ring (Human)", [])  # pode ser o nome da loja
    assert edicoes_da_linha("1 Sol Ring (xyz) 12") == ["xyz"]  # lista exportada: só código


@pytest.mark.parametrize("linha, esperado", [
    ("1 Sol Ring (CMM) 410", ["cmm"]),
    ("1x Sol Ring (cmm)", ["cmm"]),
    ("1 Sol Ring (CMM) 410 *F*", ["cmm"]),
    ("1 Sol Ring (PLST) LRW-256", ["plst"]),
    ("1 Sol Ring (SLD) 123★", ["sld"]),
    ("1 Sol Ring [C21] ^Have,#37d67a^", []),  # categoria e etiqueta não são edição
    ("4 Lightning Bolt", []),
    ("1 Sol Ring (XYZ) 1", []),  # o Scryfall não conhece: busca sem edição
])
def test_edicao_da_linha_colada(linha, esperado):
    assert edicoes_da_linha(linha) == esperado


def test_lista_junta_as_edicoes_da_mesma_carta():
    lida = ler_lista("1 Sol Ring (CMM) 410\n1 Sol Ring (C21) 263\n1 sol ring (CMM)\n2 Ilha")
    assert [(c["qtd"], c["nome"], c["edicoes"]) for c in lida["cartas"]] == [(3, "Sol Ring", ["cmm", "c21"]), (2, "Ilha", [])]


def test_para_a_pagina():
    assert edicao.para_pagina([]) is None
    assert edicao.para_pagina(["CMM", "cmm", "c21"]) == {
        "codigos": ["cmm", "c21"], "nomes": ["commander 2021", "commander masters"], "texto": "CMM, C21"}
    assert edicao.limpar_codigos(["cmm", "<b>", 3, "a" * 9]) == ["cmm"]  # o que vem da página é conferido


def test_lista_de_edicoes_fica_para_depois_sem_rede(monkeypatch):
    consultas = []

    def falha(*a, **k):
        consultas.append(a)
        raise scryfall.ScryfallEmPausa("espera")

    monkeypatch.setattr(scryfall, "_edicoes", None)
    monkeypatch.setattr(scryfall, "_edicoes_falhou_em", None)
    monkeypatch.setattr(scryfall, "scry_get", falha)
    assert scryfall.edicoes_do_scryfall() is None
    assert scryfall.set_codes("Commander Masters") == []
    assert edicao.para_pagina(["cmm"]) == {"codigos": ["cmm"], "nomes": [], "texto": "CMM"}
    assert len(consultas) == 1  # depois da falha, espera um pouco antes de consultar de novo
    monkeypatch.setattr(scryfall, "_edicoes_falhou_em", scryfall._edicoes_falhou_em - scryfall.EDICOES_DE_NOVO)
    scryfall.edicoes_do_scryfall()
    assert len(consultas) == 2
