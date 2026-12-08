"""Lado Python da interface HTML (buscador/web/ponte.py), sem janela e sem requisições."""

import json
import re
import threading
import time

import pytest

from buscador import __version__, armazenamento, automatico
from buscador.lojas.ligamagic import parse_results, product_from_page
from buscador.modelos import StoreResult
from buscador.web import ponte as ponte_mod
from buscador.web.ponte import Ponte, primeira_linha_limpa


class JanelaFalsa:
    """Guarda os acontecimentos que a Ponte manda para a página (app.evento(tipo, sid, dados))."""

    def __init__(self):
        self.eventos = []
        self.lock = threading.Lock()

    def evaluate_js(self, js):
        m = re.match(r'window\.app && app\.evento\("(\w+)", (-?\d+), (.*)\)$', js, re.S)
        assert m, js
        with self.lock:
            self.eventos.append((m.group(1), int(m.group(2)), json.loads(m.group(3))))

    def tipos(self):
        with self.lock:
            return [e[0] for e in self.eventos]

    def espera(self, condicao, tempo=5):
        fim = time.time() + tempo
        while time.time() < fim:
            with self.lock:
                if condicao(list(self.eventos)):
                    return
            time.sleep(0.02)
        raise AssertionError(f"não aconteceu; eventos: {self.tipos()}")


@pytest.fixture
def ponte(monkeypatch, tmp_path):
    monkeypatch.setattr(armazenamento, "CONFIG_FILE", str(tmp_path / "lojas.json"))
    monkeypatch.setattr(armazenamento, "SETTINGS_FILE", str(tmp_path / "config.json"))
    monkeypatch.setattr(automatico, "AUTO_DELAY", 0)
    monkeypatch.setattr(ponte_mod, "HAS_SCRAPING", True)
    monkeypatch.setattr(ponte_mod, "fetch_store_look",  # sem requisição
                        lambda base: (True, "#123456", None, "https://cdn/logo.jpg"))
    p = Ponte(JanelaFalsa())
    # só a Overrun marcada, para os testes ficarem simples
    p.marcar_lojas({s["url"]: s["name"] == "Overrun" for s in p._lojas})
    return p


@pytest.fixture
def lojas_falsas(monkeypatch, pagina):
    """Busca: lista da Overrun com 2 itens (Anel Solar em pré-venda e Sol Ring (Human)).
    Página de produto: as ofertas do Anel Solar."""
    lista = pagina("busca_lista_pre_venda")
    produto = pagina("produto_pre_venda")
    pedidos = []

    def safe_search(store, card):
        itens, _ = parse_results(lista, store["url"])
        return StoreResult(store, "https://busca/" + card, "found", itens)

    def fetch_product(store, url):
        pedidos.append(url)
        _, _, ofertas, _ = product_from_page(produto, url)
        return {"status": "ok", "offers": ofertas}

    monkeypatch.setattr(ponte_mod, "safe_search", safe_search)
    monkeypatch.setattr(ponte_mod, "fetch_product", fetch_product)
    monkeypatch.setattr(automatico, "fetch_product", fetch_product)
    return pedidos


def test_iniciar_traz_lojas_e_preferencias(ponte):
    cfg = ponte.iniciar()
    assert [l["nome"] for l in cfg["lojas"]][:4] == ["Deckmaster Games", "Overrun", "Jackpot Jogos", "Legacy TCG"]
    assert all(l["cor"].startswith("#") and l["logo"].startswith("https://") for l in cfg["lojas"][:4])
    assert cfg["auto_limite"] == 5 and cfg["auto_max"] == 10
    assert cfg["tem_bibliotecas"] is True
    assert cfg["versao"] == __version__  # aparece embaixo da lousa e no título, para reconhecer num print
    assert "_janela" not in dir(type(ponte))  # estado interno não vira função da página


def test_adicionar_e_remover_loja(ponte):
    assert "não parece o link" in ponte.adicionar_loja("nada")["erro"]
    assert "não parece o link" in ponte.adicionar_loja("minha loja.com")["erro"]
    assert ponte.adicionar_loja("overrun.com.br") == {"erro": "Essa loja já está na lista."}
    lojas = ponte.adicionar_loja("www.minhaloja.com.br", "")["lojas"]
    nova = lojas[-1]
    assert (nova["nome"], nova["url"], nova["padrao"]) == ("Minhaloja", "https://www.minhaloja.com.br", False)
    assert (nova["cor"], nova["logo"]) == ("#123456", "https://cdn/logo.jpg")  # lidas do site da loja
    salva = Ponte().iniciar()["lojas"][-1]
    assert (salva["url"], salva["cor"]) == (nova["url"], "#123456")  # ficou salva, com a cor
    lojas = ponte.remover_loja(nova["url"])
    assert all(l["url"] != nova["url"] for l in lojas)
    assert len(ponte.remover_loja("https://www.overrun.com.br")) == len(lojas)  # loja padrão não sai


def test_adiar_compradas_so_vale_para_a_lista_atual(ponte):
    r = ponte.buscar_lista([{"qtd": 1, "nome": "Sol Ring"}, {"qtd": 2, "nome": "Lightning Bolt"}])
    assert ponte.adiar_compradas(r["sid"], [1]) is True
    assert ponte._compradas[1][0] == frozenset({1})
    assert ponte.adiar_compradas(r["sid"] - 1, [0]) is False  # lista antiga
    assert ponte.adiar_compradas(r["sid"], "1") is False
    assert ponte._compradas[1][0] == frozenset({1})
    ponte.adiar_compradas(r["sid"], [])
    assert ponte._compradas[1][0] == frozenset()


def test_texto_copiado_vem_inteiro(ponte, monkeypatch):
    # o "Colar" do botão direito cola tudo (a lista colada tem várias linhas), sem limpar
    copiado = "4 Lightning Bolt\r\n2 Sol Ring"
    monkeypatch.setattr(ponte_mod, "ler_area_de_transferencia", lambda: copiado)
    assert ponte.texto_copiado() == copiado
    monkeypatch.setattr(ponte_mod, "ler_area_de_transferencia", lambda: None)  # fora do Windows
    assert ponte.texto_copiado() is None


def test_auto_limite_fica_entre_0_e_10(ponte):
    assert ponte.salvar_auto_limite("99") == 10
    assert ponte.salvar_auto_limite("x") == 5
    assert ponte.salvar_auto_limite(0) == 0
    assert Ponte().iniciar()["auto_limite"] == 0


def test_frete_das_lojas_adicionadas(ponte):
    assert ponte.iniciar()["frete"] == 0  # começa em zero: as lojas da parceria têm frete grátis
    assert ponte.salvar_frete("12,5") == 12.5
    assert ponte.salvar_frete("-3") == 0
    assert ponte.salvar_frete("x") == 0
    assert ponte.salvar_frete(9999) == 500
    ponte.salvar_frete(20)
    assert Ponte().iniciar()["frete"] == 20


def test_nome_das_cartas_em_destaque(ponte):
    assert ponte.iniciar()["idioma_nome"] == "pt"  # como as lojas escrevem
    assert ponte.salvar_idioma_nome("en") == "en"
    assert Ponte().iniciar()["idioma_nome"] == "en"
    assert ponte.salvar_idioma_nome("outra coisa") == "pt"


def test_tutorial_chama_atencao_so_ate_ser_visto(ponte):
    assert ponte.iniciar()["tutorial_visto"] is False
    ponte.salvar_auto_limite(3)  # outras preferências não apagam a marca, nem ela apaga as outras
    assert ponte.marcar_tutorial_visto() is True
    cfg = Ponte().iniciar()
    assert cfg["tutorial_visto"] is True and cfg["auto_limite"] == 3


def test_buscar_sem_nome_ou_sem_loja(ponte):
    assert ponte.buscar("   ", False, 5) == {"erro": "Digite o nome da carta."}
    ponte.marcar_lojas({s["url"]: False for s in ponte._lojas})
    assert ponte.buscar("Sol Ring", False, 5) == {"erro": "Marque ao menos uma loja."}


def test_buscar_manda_o_resultado_e_os_detalhes_automaticos(ponte, lojas_falsas):
    r = ponte.buscar("  Sol Ring ", False, 5)
    assert r["carta"] == "Sol Ring"
    assert [l["nome"] for l in r["lojas"]] == ["Overrun"]
    janela = ponte._janela
    janela.espera(lambda ev: any(e[0] == "autoend" for e in ev))
    assert all(e[1] == r["sid"] for e in janela.eventos)
    _, _, res = next(e for e in janela.eventos if e[0] == "result")
    assert res["status"] == "found"
    assert [i["nome"] for i in res["itens"]] == ["Anel Solar", "Sol Ring (Human)"]  # pré-venda: só na edição
    assert janela.tipos() == ["result", "autostart", "offers", "autostep", "offers", "autostep", "autoend"]
    _, _, (loja, item, ofertas) = next(e for e in janela.eventos if e[0] == "offers")
    assert loja == "https://www.overrun.com.br"
    assert ofertas[0] == {"edicao": "Star Trek Commander", "idioma": "Inglês", "qualidade": "NM", "extras": "",
                          "estoque": 8, "preco": 6.9, "preco_original": None, "promo": 0,
                          "pre": True, "pre_data": "13/11/2026", "obs": "", "bandeira": "", "edicao_cod": "", "imagem": "", "fotos": 0}
    assert len(lojas_falsas) == 2  # uma página por item, nunca mais


def test_buscar_devolve_o_endereco_da_carta_na_ligamagic(ponte, lojas_falsas):
    # para o botão "LigaMagic ↗" do resumo, mesmo quando nenhuma loja tem a carta
    r = ponte.buscar("anel solar", False, 0)
    assert r["liga"] == "https://www.ligamagic.com.br/?view=cards/card&card=Sol%20Ring"  # nome em inglês da base
    ponte._janela.espera(lambda ev: any(e[0] == "result" for e in ev))


def test_endereco_da_ligamagic_sem_o_nome_na_base():
    assert ponte_mod.liga_da_busca("Carta Nova") == "https://www.ligamagic.com.br/?view=cards/card&card=Carta%20Nova"
    # nome de duas cartas em português: vai o texto buscado, e a LigaMagic mostra as duas
    assert ponte_mod.liga_da_busca("Sorte Inesperada").endswith("card=Sorte%20Inesperada")


def test_carta_de_duas_faces_que_a_loja_escreve_so_com_a_frente(ponte, monkeypatch):
    # "Tatuzão da Bronze / Brass's Tunnel-Grinder": o nome inteiro "A // B" não acha; a frente acha
    buscas = []

    def safe_search(store, card):
        buscas.append(card)
        if "//" in card:
            return StoreResult(store, "https://busca/" + card, "none")
        return StoreResult(store, "https://busca/" + card, "found", [])

    monkeypatch.setattr(ponte_mod, "safe_search", safe_search)
    monkeypatch.setattr(ponte_mod.random, "uniform", lambda a, b: 0)
    ponte.buscar("Brass's Tunnel-Grinder // Tecutlan, the Searing Rift", False, 0)
    ponte._janela.espera(lambda ev: any(e[0] == "result" for e in ev))
    assert buscas == ["Brass's Tunnel-Grinder // Tecutlan, the Searing Rift", "Brass's Tunnel-Grinder"]
    _, _, res = next(e for e in ponte._janela.eventos if e[0] == "result")
    assert res["status"] == "found"


def test_limite_zero_desliga_os_detalhes_automaticos(ponte, lojas_falsas):
    ponte.buscar("Sol Ring", False, 0)
    ponte._janela.espera(lambda ev: ev and ev[0][0] == "result")
    time.sleep(0.3)
    assert ponte._janela.tipos() == ["result"]
    assert lojas_falsas == []


def test_nova_busca_para_a_anterior(ponte, monkeypatch, lojas_falsas):
    liberar = threading.Event()
    original = ponte_mod.safe_search

    def lenta(store, card):
        liberar.wait(2)
        return original(store, card)

    monkeypatch.setattr(ponte_mod, "safe_search", lenta)
    primeira = ponte.buscar("Sol Ring", False, 5)
    ctl = ponte._ctl
    ponte.cancelar()
    assert ctl.stop.is_set()
    liberar.set()
    time.sleep(0.3)
    assert ponte._janela.eventos == []  # o resultado atrasado da busca cancelada não vai para a tela
    assert primeira["sid"] < ponte._sid


def test_nome_exato_marca_os_itens(ponte, monkeypatch, lojas_falsas):
    monkeypatch.setattr(ponte_mod, "resolve_names", lambda card: ({"anel solar"}, True))
    ponte.buscar("Sol Ring", True, 0)
    janela = ponte._janela
    janela.espera(lambda ev: {"names", "result"} <= {e[0] for e in ev})
    _, _, res = next(e for e in janela.eventos if e[0] == "result")
    _, _, nomes = next(e for e in janela.eventos if e[0] == "names")
    marcas = nomes["marcas"].get("https://www.overrun.com.br") or [i["exato"] for i in res["itens"]]
    assert marcas == [True, False]  # só "Anel Solar" está entre os nomes aceitos


def test_nome_exato_depois_da_busca(ponte, monkeypatch):
    monkeypatch.setattr(ponte_mod, "resolve_names", lambda card: ({"thalia"}, False))
    r = ponte.nomes_exatos("Thalia", {"https://loja": ["Thalia", "Tenente de Thalia"]})
    assert r == {"nomes": ["thalia"], "ok": False, "marcas": {"https://loja": [True, False]}}


def test_detalhes_sob_demanda(ponte, lojas_falsas):
    r = ponte.detalhes("https://www.overrun.com.br", "https://produto/1")
    assert r["status"] == "ok"
    assert len(r["ofertas"]) == 15
    assert r["ofertas"][0]["pre_data"] == "13/11/2026"


def test_abrir_so_aceita_links_da_web(ponte, monkeypatch):
    abertos = []
    monkeypatch.setattr(ponte_mod.webbrowser, "open_new_tab", abertos.append)
    ponte.abrir(["https://a", "file:///c:/x", "javascript:alert(1)"])
    ponte.abrir("http://b")
    assert abertos == ["https://a", "http://b"]


def test_abrir_lojas_monta_a_busca_de_cada_loja_marcada(ponte, monkeypatch):
    abertos = []
    monkeypatch.setattr(ponte_mod.webbrowser, "open_new_tab", abertos.append)
    ponte.abrir_lojas("Sol Ring")
    assert abertos == ["https://www.overrun.com.br/?view=ecom/itens&busca=Sol+Ring"
                       "&txt_estoque=1&txt_order=3&txt_limit=120&page=1"]


def test_primeira_linha_do_texto_colado():
    assert primeira_linha_limpa("\n  Sol   Ring \nOutra linha") == "Sol Ring"
    assert primeira_linha_limpa("") == ""


def test_ordem_arrastada_fica_salva(ponte):
    urls = [l["url"] for l in ponte.iniciar()["lojas"]]
    nova = urls[::-1]
    assert [l["url"] for l in ponte.ordenar_lojas(nova)] == nova
    assert [l["url"] for l in Ponte().iniciar()["lojas"]] == nova  # vale ao abrir de novo
    ponte.marcar_lojas({nova[0]: False})  # marcar não desfaz a ordem
    assert [l["url"] for l in Ponte().iniciar()["lojas"]] == nova


def test_sem_arrastar_vale_a_ordem_padrao(ponte):
    # lojas.json antigo (sem "manual_order"), salvo com outra ordem: a ordem padrão continua
    armazenamento.save_stores(list(reversed(ponte._lojas)), manual_order=False)
    assert [l["nome"] for l in Ponte().iniciar()["lojas"]][0] == "Deckmaster Games"


def test_site_que_nao_responde_nao_entra(ponte, monkeypatch):
    monkeypatch.setattr(ponte_mod, "fetch_store_look", lambda base: (False, None, None, ""))
    r = ponte.adicionar_loja("www.lojaquenaoexiste.com.br")
    assert "Confira se o link está certo" in r["erro"]
    assert all("lojaquenaoexiste" not in l["url"] for l in ponte.iniciar()["lojas"])


def test_carregar_todos_os_precos_da_loja(ponte, lojas_falsas):
    r = ponte.buscar("Sol Ring", False, 0)  # sem detalhes automáticos
    janela = ponte._janela
    janela.espera(lambda ev: any(e[0] == "result" for e in ev))
    loja = "https://www.overrun.com.br"
    itens = [it.url for it in ponte._resultados[loja].items]
    resp = ponte.carregar_loja(loja, itens + ["https://outro-site/qualquer"])  # endereço estranho é ignorado
    assert resp == {"total": 2, "restantes": 0}
    janela.espera(lambda ev: any(e[0] == "autoend" for e in ev))
    assert janela.tipos() == ["result", "autostart", "offers", "autostep", "offers", "autostep", "autoend"]
    assert all(e[1] == r["sid"] for e in janela.eventos)
    assert sorted(lojas_falsas) == sorted(itens)  # uma página por item, só os desta busca
    assert ponte.carregar_loja(loja, itens) == {"total": 0, "restantes": 0}  # já carregados


def test_carregar_precos_respeita_a_pausa_depois_de_um_bloqueio(ponte, lojas_falsas, monkeypatch):
    ponte.buscar("Sol Ring", False, 0)
    janela = ponte._janela
    janela.espera(lambda ev: any(e[0] == "result" for e in ev))
    loja = "https://www.overrun.com.br"
    itens = [it.url for it in ponte._resultados[loja].items]
    # uma loja limitou as requisições agora há pouco
    ponte._ctl.stop.set()
    ponte._bloqueio_em = time.monotonic()
    resp = ponte.carregar_loja(loja, itens)
    assert "Tente novamente em" in resp["erro"] and 1 <= resp["espera"] <= ponte_mod.BLOCK_COOLDOWN
    assert lojas_falsas == []
    # passada a pausa, o botão volta a funcionar
    ponte._bloqueio_em = time.monotonic() - ponte_mod.BLOCK_COOLDOWN - 1
    assert ponte.carregar_loja(loja, itens)["total"] == 2
    janela.espera(lambda ev: any(e[0] == "autoend" for e in ev))
    assert sorted(lojas_falsas) == sorted(itens)
    assert "Faça a busca" in ponte.carregar_loja("https://loja-que-nao-buscou", [])["erro"]


def test_ver_edicoes_segue_a_mesma_pausa(ponte, monkeypatch):
    monkeypatch.setattr(ponte_mod, "fetch_product", lambda loja, url: {"status": "blocked", "msg": "429"})
    r = ponte.detalhes("https://www.overrun.com.br", "https://produto/1")
    assert r["status"] == "blocked" and r["pausa"] == ponte_mod.BLOCK_COOLDOWN  # bloqueio começa a pausa
    pedidos = []
    monkeypatch.setattr(ponte_mod, "fetch_product", lambda loja, url: pedidos.append(url) or {"status": "ok", "offers": []})
    r = ponte.detalhes("https://www.overrun.com.br", "https://produto/2")
    assert r["status"] == "espera" and 1 <= r["espera"] <= ponte_mod.BLOCK_COOLDOWN
    assert pedidos == []  # durante a pausa, nenhuma requisição
    ponte._bloqueio_em = time.monotonic() - ponte_mod.BLOCK_COOLDOWN - 1
    assert ponte.detalhes("https://www.overrun.com.br", "https://produto/2")["status"] == "ok"
    assert pedidos == ["https://produto/2"]


def test_carregar_precos_depois_de_cancelar(ponte, lojas_falsas):
    ponte.buscar("Sol Ring", False, 0)
    ponte._janela.espera(lambda ev: any(e[0] == "result" for e in ev))
    loja = "https://www.overrun.com.br"
    itens = [it.url for it in ponte._resultados[loja].items]
    ponte.cancelar()
    assert "Faça a busca" in ponte.carregar_loja(loja, itens)["erro"]
    assert lojas_falsas == []


def test_arte_da_carta(ponte, monkeypatch):
    monkeypatch.setattr(ponte_mod, "card_art", lambda nome, edicao="", codigo="": f"https://cards.scryfall.io/{nome}-{edicao}-{codigo}.jpg")
    assert ponte.arte("Sol Ring", "Magic 2012", "m12") == {"url": "https://cards.scryfall.io/Sol Ring-Magic 2012-m12.jpg"}
    monkeypatch.setattr(ponte_mod, "HAS_SCRAPING", False)
    assert ponte.arte("Sol Ring") == {"url": ""}


# ---- busca de uma lista inteira -------------------------------------------------------------------
from buscador import lista as lista_mod  # noqa: E402
from buscador.modelos import Item, Offer  # noqa: E402


@pytest.fixture
def lista_rapida(monkeypatch):
    """Lista sem pausas e sem requisições: Sol Ring existe (com 2 unidades), o resto não."""
    monkeypatch.setattr(lista_mod, "LISTA_PAUSA", 0)
    monkeypatch.setattr(ponte_mod, "resolve_names", lambda c: ({c.lower()}, True))

    def busca(loja, carta, paginas):
        if carta == "Sol Ring":
            return StoreResult(loja, "b", "found", [Item("Sol Ring", None, "https://loja/sol")])
        return StoreResult(loja, "b", "none")

    monkeypatch.setattr(lista_mod, "safe_search", busca)
    monkeypatch.setattr(lista_mod, "fetch_product", lambda loja, url: {
        "status": "ok", "offers": [Offer("Commander", "Inglês", "NM", "", 2, 9.5)]})


def test_ler_lista_pela_ponte(ponte):
    lida = ponte.ler_lista("4x Sol Ring\nSideboard\n1 Ilha")
    assert [(c["qtd"], c["nome"]) for c in lida["cartas"]] == [(4, "Sol Ring"), (1, "Ilha")]


def test_ler_lista_com_voce_quis_dizer(ponte):
    lida = ponte.ler_lista("4x Sol Rnig\n1 Sol Ring (CMM) 410\n2 Anel Solar")
    assert [x["en"] for x in lida["cartas"][0]["parecidos"]] == ["Sol Ring"]
    assert "parecidos" not in lida["cartas"][1] and "parecidos" not in lida["cartas"][2]
    assert ponte.trocar_na_lista("4x Sol Rnig\n1 Island", "Sol Rnig", "Sol Ring") == "4x Sol Ring\n1 Island"
    assert ponte.trocar_na_lista("4x Sol Rnig", "Sol Rnig", None) == "4x Sol Rnig"


def test_buscar_lista_manda_carta_por_carta(ponte, lista_rapida):
    r = ponte.buscar_lista([{"qtd": 4, "nome": "Sol Ring"}, {"qtd": 1, "nome": " Ilha "}, {"qtd": 2, "nome": "sol ring"}])
    assert [c["nome"] for c in r["cartas"]] == ["Sol Ring", "Ilha"]  # repetida sai
    assert r["cartas"][0]["liga"].endswith("card=Sol%20Ring")  # botão "LigaMagic ↗" de cada carta
    assert [l["nome"] for l in r["lojas"]] == ["Overrun"]
    janela = ponte._janela
    time.sleep(0.2)
    assert janela.eventos == []  # nada chega antes de a página dizer que está pronta
    assert ponte.comecar_lista(r["sid"]) is True
    assert ponte.comecar_lista(r["sid"]) is False  # uma vez só
    janela.espera(lambda ev: "listafim" in [e[0] for e in ev])
    cartas = [e[2] for e in janela.eventos if e[0] == "lista"]
    assert [c["i"] for c in cartas] == [0, 1]
    sol = cartas[0]["res"]
    assert sol["status"] == "found" and sol["itens"][0]["exato"] is True
    assert sol["itens"][0]["ofertas"][0]["estoque"] == 2
    assert cartas[1]["res"]["status"] == "none"
    assert all(e[1] == r["sid"] and e[2]["loja"] == "https://www.overrun.com.br" for e in janela.eventos)


def test_buscar_lista_valida(ponte, monkeypatch):
    assert "erro" in ponte.buscar_lista([])
    monkeypatch.setattr(ponte_mod, "LISTA_MAX_CARTAS", 2)
    r = ponte.buscar_lista([{"qtd": 1, "nome": n} for n in ("A", "B", "C")])
    assert r["erro"].startswith("A lista tem 3 cartas")


def test_cancelar_para_a_lista(ponte, lista_rapida, monkeypatch):
    monkeypatch.setattr(lista_mod, "LISTA_PAUSA", 0.3)
    r = ponte.buscar_lista([{"qtd": 1, "nome": n} for n in ("A", "B", "C", "D", "E", "F")])
    ponte.comecar_lista(r["sid"])
    ponte._janela.espera(lambda ev: any(e[0] == "lista" for e in ev))
    ponte.cancelar()
    time.sleep(0.8)
    assert "listafim" not in ponte._janela.tipos()
    assert len([t for t in ponte._janela.tipos() if t == "lista"]) < 6


def test_comecar_lista_so_com_as_cartas_novas(ponte, lista_rapida, monkeypatch):
    buscadas = []
    original = lista_mod.safe_search
    monkeypatch.setattr(lista_mod, "safe_search", lambda loja, carta, p: buscadas.append(carta) or original(loja, carta, p))
    r = ponte.buscar_lista([{"qtd": 1, "nome": "Sol Ring"}, {"qtd": 1, "nome": "Ilha"}])
    ponte.comecar_lista(r["sid"], {"https://www.overrun.com.br": [1]})
    ponte._janela.espera(lambda ev: "listafim" in [e[0] for e in ev])
    assert buscadas == ["Ilha"]
    assert [e[2]["i"] for e in ponte._janela.eventos if e[0] == "lista"] == [1]


def test_buscar_com_a_edicao_busca_so_o_nome(ponte, monkeypatch):
    buscas = []

    def safe_search(store, card):
        buscas.append(card)
        return StoreResult(store, "https://busca/" + card, "none")

    monkeypatch.setattr(ponte_mod, "safe_search", safe_search)
    r = ponte.buscar("sol ring (cmm) 410", False, 0)
    ponte._janela.espera(lambda ev: any(e[0] == "result" for e in ev))
    assert buscas == ["sol ring"]
    assert r["carta"] == "sol ring (CMM)"
    assert r["edicao"] == {"codigos": ["cmm"], "nomes": ["commander masters"], "texto": "CMM"}
    assert r["liga"].endswith("card=Sol%20Ring") and r["lojas"][0]["url_busca"].endswith("busca=sol+ring&txt_estoque=1&txt_order=3&txt_limit=120&page=1")
    assert ponte.buscar("Sol Ring (Human)", False, 0)["edicao"] is None  # não é edição


def test_lista_com_a_edicao(ponte, lista_rapida):
    lida = ponte.ler_lista("1 Sol Ring (CMM) 410\n2 Ilha")
    assert lida["cartas"][0]["edicao"]["texto"] == "CMM" and lida["cartas"][1]["edicao"] is None
    r = ponte.buscar_lista([{"qtd": 1, "nome": "Sol Ring", "edicoes": ["cmm", "<x>"]}, {"qtd": 2, "nome": "Ilha"}])
    assert [c["edicoes"] for c in r["cartas"]] == [["cmm"], []]
    assert r["cartas"][0]["edicao"]["nomes"] == ["commander masters"] and r["cartas"][1]["edicao"] is None
    ponte.cancelar()
