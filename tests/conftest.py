"""Peças compartilhadas pelos testes (o pytest carrega este arquivo sozinho)."""

import os

import pytest

PASTA_FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture
def pagina():
    """Devolve uma função que lê uma página salva: pagina("busca_lista")."""

    def ler(nome):
        with open(os.path.join(PASTA_FIXTURES, nome + ".html"), encoding="utf-8") as f:
            return f.read()

    return ler


@pytest.fixture(autouse=True)
def registros_de_teste(tmp_path, monkeypatch):
    """Os registros de diagnóstico (debug/lista.txt, debug/navegador.txt) vão para a pasta temporária
    de cada teste, nunca para a pasta debug/ do projeto."""
    from buscador import registro

    monkeypatch.setattr(registro, "app_dir", lambda: str(tmp_path))


@pytest.fixture(autouse=True)
def lojas_sem_pausa():
    """A pausa de uma loja que recusou a busca (429) não passa de um teste para o outro."""
    from buscador import rede

    rede._pausa_ate.clear()
    yield
    rede._pausa_ate.clear()


@pytest.fixture(autouse=True)
def scryfall_em_disco_de_teste(tmp_path, monkeypatch):
    """As respostas guardadas do Scryfall vão para um arquivo temporário de cada teste, nunca para o
    scryfall.json de verdade."""
    from buscador import scryfall

    disco = scryfall.MemoriaEmDisco(str(tmp_path / "scryfall.json"))
    monkeypatch.setattr(scryfall, "DISCO", disco)
    return disco


@pytest.fixture(autouse=True)
def base_de_nomes_de_teste(tmp_path, monkeypatch):
    """Base de nomes pequena e fixa nos testes (nunca a de verdade nem o nomes.json da pasta)."""
    from buscador import nomes

    base = nomes.Base(caminho_local=str(tmp_path / "nomes.json"), cartas=[
        ["Windfall", "aaaa0000-0000-0000-0000-000000000001", ["Sorte Inesperada"]],
        ["Unexpected Windfall", "bbbb0000-0000-0000-0000-000000000002", ["Sorte Inesperada"]],
        ["Sol Ring", "cccc0000-0000-0000-0000-000000000003", ["Anel Solar"]],
    ])
    monkeypatch.setattr(nomes, "BASE", base)
    return base


@pytest.fixture(autouse=True)
def edicoes_de_teste(monkeypatch):
    """Lista de edições do Scryfall pequena e fixa nos testes (nunca a consulta de verdade)."""
    from buscador import scryfall

    nomes = {"commander masters": "cmm", "commander 2021": "c21", "magic 2010": "m10", "doctor who": "who"}
    monkeypatch.setattr(scryfall, "_edicoes", nomes)
    monkeypatch.setattr(scryfall, "_codigos", set(nomes.values()) | {"plst", "sld"})
    return nomes
