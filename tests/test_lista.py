"""Busca de lista: leitura da lista colada e a busca carta por carta numa loja (sem requisições)."""

import threading

import pytest

from buscador import lista
from buscador.lista import (
    Freio, Medida, Nomes, buscar_na_loja, ler_linha, ler_lista, situacao_busca, situacao_produto, trocar_nome,
)
from buscador.modelos import Item, Offer, StoreResult

LOJA = {"name": "Loja Teste", "url": "https://loja.example"}


@pytest.mark.parametrize("linha, esperado", [
    ("4 Lightning Bolt", (4, "Lightning Bolt")),
    ("4x Lightning Bolt", (4, "Lightning Bolt")),
    ("4 x Lightning Bolt", (4, "Lightning Bolt")),
    ("4X Counterspell", (4, "Counterspell")),
    ("1 Sol Ring (CMM) 410 *F*", (1, "Sol Ring")),
    ("1 Sol Ring (CMM) 410", (1, "Sol Ring")),
    ("1x Sol Ring (cmm) 410 [Ramp] ^Have,#37d67a^", (1, "Sol Ring")),
    ("1 Sol Ring [C21]", (1, "Sol Ring")),
    ("1 Lightning Bolt (PLST) M10-146", (1, "Lightning Bolt")),
    ("Counterspell", (1, "Counterspell")),
    ("Lightning Bolt x4", (4, "Lightning Bolt")),
    ("2 Anel Solar", (2, "Anel Solar")),
    ("1 Fire // Ice", (1, "Fire // Ice")),
    ("1 Xenagos, the Reveler", (1, "Xenagos, the Reveler")),
    ("SB: 2 Duress", (2, "Duress")),
    ("  3   Thalia,  Guardian of Thraben  ", (3, "Thalia, Guardian of Thraben")),
    ("1 Sol Ring - Foil", (1, "Sol Ring")),
])
def test_linhas_de_carta(linha, esperado):
    assert ler_linha(linha) == esperado


@pytest.mark.parametrize("linha", [
    "", "   ", "Deck", "Sideboard", "Sideboard:", "Commander", "Companion", "Maybeboard", "Creatures (20)",
    "// comentário", "# outro comentário", "12", "4x",
])
def test_linhas_que_nao_sao_carta(linha):
    assert ler_linha(linha) is None


def test_lista_soma_repetidas_e_marca_basicos():
    texto = """Deck
4 Lightning Bolt (M10) 146
4x Counterspell
1 Sol Ring [C21] *F*
20 Island
2 Ilha

Sideboard
2 Counterspell
???
"""
    lida = ler_lista(texto)
    assert [(c["qtd"], c["nome"], c["basico"]) for c in lida["cartas"]] == [
        (4, "Lightning Bolt", False), (6, "Counterspell", False), (1, "Sol Ring", False),
        (20, "Island", True), (2, "Ilha", True),
    ]
    assert lida["ignoradas"] == ["???"]


def test_repetida_com_maiusculas_e_acentos_diferentes():
    lida = ler_lista("1 Pântano\n2 pantano")
    assert lida["cartas"] == [{"qtd": 3, "nome": "Pântano", "basico": True, "edicoes": []}]


def test_trocar_nome_em_todas_as_linhas_da_carta():
    texto = "Deck\n4 Lightnig Bolt (M10) 146\n1 Sol Ring\n\nSideboard\n2x lightnig bolt"
    assert trocar_nome(texto, "Lightnig Bolt", "Lightning Bolt") == (
        "Deck\n4 Lightning Bolt (M10) 146\n1 Sol Ring\n\nSideboard\n2x Lightning Bolt")


def test_trocar_nome_sem_o_nome_igual_na_linha_reescreve_a_linha():
    assert trocar_nome("3  Lightnig   Bolt", "Lightnig Bolt", "Lightning Bolt") == "3 Lightning Bolt"


# ---- busca numa loja ----------------------------------------------------------------------------

def oferta(preco, estoque):
    return Offer("Edição", "Inglês", "NM", "", estoque, preco)


class LojaFalsa:
    """Simula safe_search e fetch_product. respostas: carta -> lista de status da busca, um por tentativa."""

    def __init__(self, monkeypatch, buscas=None, produtos=None):
        self.buscas = buscas or {}
        self.produtos = produtos or {}
        self.pedidos = []
        monkeypatch.setattr(lista, "safe_search", self.buscar)
        monkeypatch.setattr(lista, "fetch_product", self.produto)

    def buscar(self, loja, carta, paginas):
        assert paginas == 1
        self.pedidos.append(("busca", carta))
        fila = self.buscas.get(carta, ["none"])
        status = fila.pop(0) if len(fila) > 1 else fila[0]
        if status == "found":
            itens = [Item(carta, None, f"https://loja.example/{carta}"),
                     Item(carta + " (Art Card)", None, "https://loja.example/art"),
                     Item("Outra " + carta, None, "https://loja.example/outra")]
            return StoreResult(loja, "busca", "found", itens)
        if status == "verificacao":  # a loja pediu a verificação do site e ninguém confirmou
            return StoreResult(loja, "busca", "blocked", msg="verificacao")
        return StoreResult(loja, "busca", status)

    def produto(self, loja, url):
        self.pedidos.append(("produto", url))
        fila = self.produtos.get(url, ["ok"])
        status = fila.pop(0) if len(fila) > 1 else fila[0]
        return {"status": status, "offers": [oferta(5.0, 2)] if status == "ok" else []}


def rodar(cartas, retomar=(60, 120), notas=None):
    """Uma loja, com relógio de mentira: dormir só avança o relógio. notas: recebe o registro da lista."""
    parar = threading.Event()
    nomes = Nomes(cartas, lambda c: ({c.lower()}, True), parar)
    nomes.trabalhar()
    eventos, dormido, relogio = [], [], [0.0]

    def dormir(s):
        dormido.append(s)
        relogio[0] += s

    freio = Freio(retomar, agora=lambda: relogio[0])
    medida = Medida(LOJA, notas.append, freio.agora) if notas is not None else None
    buscar_na_loja(LOJA, cartas, nomes, parar, lambda t, d: eventos.append((t, d)), dormir=dormir, freio=freio,
                   medida=medida)
    return eventos, dormido


def test_busca_so_le_itens_de_nome_exato(monkeypatch):
    loja = LojaFalsa(monkeypatch, buscas={"Sol Ring": ["found"]})
    eventos, _ = rodar(["Sol Ring", "Ilha"])
    assert [t for t, _ in eventos] == ["lista", "lista", "listafim"]
    res = eventos[0][1]["res"]
    assert res.status == "found" and [i.name for i in res.items] == ["Sol Ring"]  # sem Art Card e sem "Outra"
    assert res.items[0].offers[0].price == 5.0
    assert eventos[1][1]["res"].status == "none"
    assert loja.pedidos == [("busca", "Sol Ring"), ("produto", "https://loja.example/Sol Ring"), ("busca", "Ilha")]


def test_nada_com_nome_exato_vira_nao_tem(monkeypatch):
    LojaFalsa(monkeypatch, buscas={"Sol Ring": ["found"]})
    parar = threading.Event()
    nomes = Nomes(["Sol Ring"], lambda c: ({"anel solar"}, True), parar)
    nomes.trabalhar()
    eventos = []
    buscar_na_loja(LOJA, ["Sol Ring"], nomes, parar, lambda t, d: eventos.append((t, d)), dormir=lambda s: None)
    assert eventos[0][1]["res"].status == "none"


def test_bloqueio_espera_e_retoma_sozinha(monkeypatch):
    loja = LojaFalsa(monkeypatch, buscas={"Sol Ring": ["blocked", "found"]})
    eventos, dormido = rodar(["Sol Ring"])
    assert [t for t, _ in eventos] == ["listapausa", "listaretoma", "lista", "listafim"]
    assert eventos[0][1] == {"segundos": 60, "tentativa": 1}
    assert sum(dormido) >= 60
    assert [p for p in loja.pedidos if p[0] == "busca"] == [("busca", "Sol Ring")] * 2  # tentou a mesma carta


def test_bloqueio_na_pagina_do_produto_tambem_pausa(monkeypatch):
    LojaFalsa(monkeypatch, buscas={"Sol Ring": ["found"]},
              produtos={"https://loja.example/Sol Ring": ["blocked", "ok"]})
    eventos, _ = rodar(["Sol Ring"])
    assert [t for t, _ in eventos] == ["listapausa", "listaretoma", "lista", "listafim"]


def test_desiste_depois_das_esperas(monkeypatch):
    LojaFalsa(monkeypatch, buscas={"A": ["found"], "B": ["blocked"]})
    eventos, _ = rodar(["A", "B", "C"], retomar=(60, 120))
    assert [t for t, _ in eventos] == ["lista", "listapausa", "listaretoma", "listapausa", "listaretoma", "listadesiste"]
    assert eventos[-1][1] == {"de": 1, "verificacao": False}


def test_desiste_na_verificacao_avisa_o_motivo(monkeypatch):
    LojaFalsa(monkeypatch, buscas={"A": ["verificacao"]})
    eventos, _ = rodar(["A"], retomar=(60,))
    assert eventos[-1] == ("listadesiste", {"de": 0, "verificacao": True})


def test_cancelar_para_no_meio_da_espera(monkeypatch):
    LojaFalsa(monkeypatch, buscas={"A": ["blocked"]})
    parar = threading.Event()
    nomes = Nomes(["A"], lambda c: ({"a"}, True), parar)
    nomes.trabalhar()
    eventos = []

    def dormir(_s):
        parar.set()  # a pessoa clicou em Cancelar durante a espera

    buscar_na_loja(LOJA, ["A"], nomes, parar, lambda t, d: eventos.append(t), dormir=dormir)
    assert eventos == ["listapausa"]


def test_registro_anota_cada_pedido_o_bloqueio_e_o_resumo(monkeypatch):
    LojaFalsa(monkeypatch, buscas={"Sol Ring": ["blocked", "found"]})
    notas = []
    rodar(["Sol Ring"], retomar=(60, 120), notas=notas)
    assert notas[0] == '[Loja Teste] 1º pedido: busca "Sol Ring": BARRADA (resposta em 0,0 s)'
    assert notas[1].startswith("[Loja Teste] barrada depois de 1 pedido em 0,0 s: pausa de 1 min (1ª espera de 2); "
                               "pausa entre pedidos agora 8,0 a 12,0 s")
    assert notas[2] == "[Loja Teste] acabou a pausa: tentando de novo"
    assert notas[3].startswith('[Loja Teste] 2º pedido, 1 min depois do anterior: busca "Sol Ring": achou 3, 1 com o nome exato')
    assert notas[4].startswith('[Loja Teste] 3º pedido, ')
    assert 'produto "Sol Ring": 1 oferta' in notas[4]
    assert notas[5].startswith("[Loja Teste] terminou: 3 pedidos em 1 min ")
    assert "1 bloqueio, pausa entre pedidos no fim 8,0 a 12,0 s" in notas[5]
    assert len(notas) == 6


def test_registro_conta_a_desistencia_e_a_pagina_guardada(monkeypatch):
    LojaFalsa(monkeypatch, buscas={"A": ["found"], "B": ["blocked"]})
    monkeypatch.setattr(lista.rede, "produto_guardado", lambda url: True)
    notas = []
    rodar(["A", "B", "C"], retomar=(60,), notas=notas)
    assert notas[1] == '[Loja Teste] produto "A": 1 oferta (guardada, sem pedido)'
    assert any("barrada de novo" in n and "desiste" in n for n in notas)
    assert notas[-1].startswith("[Loja Teste] desistiu (2 de 3 cartas sem verificar): 3 pedidos em ")
    assert "2 bloqueios" in notas[-1]


def test_registro_diz_o_codigo_e_a_verificacao():
    assert situacao_busca(StoreResult(LOJA, "b", "blocked", msg="verificacao", http=403)) == \
        "BARRADA (HTTP 403, verificação do site)"
    assert situacao_busca(StoreResult(LOJA, "b", "error", msg="Timeout")) == "erro (Timeout)"
    assert situacao_produto({"status": "blocked", "offers": [], "http": 429}) == "BARRADA (HTTP 429)"
    assert situacao_produto({"status": "empty", "offers": []}) == "sem estoque"


def test_registro_da_lista_grava_na_pasta_debug(tmp_path):
    from buscador.registro import Registro

    reg = Registro("lista.txt")
    reg("--- Lista de 2 cartas")
    linhas = (tmp_path / "debug" / "lista.txt").read_text(encoding="utf-8").strip().splitlines()
    assert linhas[0].startswith("=== BuscaCartas") and linhas[1].endswith("--- Lista de 2 cartas")


def test_pausa_entre_requisicoes_da_mesma_loja(monkeypatch):
    LojaFalsa(monkeypatch, buscas={"A": ["found"]})
    _, dormido = rodar(["A", "B"])
    # 3 requisições (busca A, produto A, busca B): a 1ª sai na hora, as outras depois de >= LISTA_PAUSA
    assert sum(dormido) >= 2 * lista.LISTA_PAUSA


def test_scryfall_fora_do_ar_usa_o_nome_digitado():
    parar = threading.Event()

    def falha(_c):
        raise OSError("sem internet")

    nomes = Nomes(["Sol Ring"], falha, parar)
    nomes.trabalhar()
    assert nomes.de(0) == {"sol ring"}


def test_so_a_loja_barrada_pausa(monkeypatch):
    """Duas lojas ao mesmo tempo, cada uma com o seu freio: a A é barrada uma vez e pausa; a B segue."""
    monkeypatch.setattr(lista, "LISTA_PAUSA", 0.05)
    monkeypatch.setattr(lista, "LISTA_PAUSA_PASSO", 0.05)
    barrou = []

    def busca(loja, carta, paginas):
        if loja["name"] == "A" and carta == "C2" and not barrou:
            barrou.append(1)
            return StoreResult(loja, "b", "blocked")
        return StoreResult(loja, "b", "none")

    monkeypatch.setattr(lista, "safe_search", busca)
    cartas = [f"C{i}" for i in range(8)]
    parar = threading.Event()
    nomes = Nomes(cartas, lambda c: ({c.lower()}, True), parar)
    nomes.trabalhar()
    eventos = {"A": [], "B": []}
    lojas = [threading.Thread(target=buscar_na_loja, args=(
        {"name": n, "url": n}, cartas, nomes, parar, lambda t, d, n=n: eventos[n].append(t)), kwargs={"freio": Freio((0.4,))})
        for n in eventos]
    for t in lojas:
        t.start()
    for t in lojas:
        t.join(timeout=10)
    assert "listapausa" in eventos["A"] and "listaretoma" in eventos["A"]
    assert "listapausa" not in eventos["B"]
    for n in eventos:
        assert eventos[n][-1] == "listafim" and eventos[n].count("lista") == 8


def test_freio_desiste_depois_das_esperas():
    relogio = [0.0]
    freio = Freio((10, 20), agora=lambda: relogio[0])
    freio.bloqueou()
    assert freio.falta() == 10
    freio.bloqueou()  # outra loja barrada durante a pausa: não conta de novo
    assert freio.tentativa == 1
    relogio[0] = 11
    freio.bloqueou()
    assert freio.falta() == 20
    relogio[0] = 40
    freio.bloqueou()
    assert freio.desistiu


def test_freio_zera_depois_de_dar_certo():
    relogio = [0.0]
    freio = Freio((10, 20), agora=lambda: relogio[0])
    freio.bloqueou()
    relogio[0] = 11
    freio.deu_certo()
    freio.bloqueou()
    assert freio.falta() == 10  # voltou para a primeira espera


def test_cada_bloqueio_deixa_a_loja_mais_lenta():
    relogio = [0.0]
    freio = Freio((10, 20, 40), agora=lambda: relogio[0])
    inicio = freio.ritmo
    freio.bloqueou()
    assert freio.ritmo == inicio + lista.LISTA_PAUSA_PASSO
    for t in (100, 200, 300, 400, 500, 600, 700, 800, 900):
        relogio[0] = t
        freio.deu_certo()
        freio.bloqueou()
    assert freio.ritmo == lista.LISTA_PAUSA_MAX  # nunca passa do máximo


def lista_com_freio(cartas, freio, relogio, notas=None, ao_dormir=None):
    """Como rodar, mas com o freio (e o relógio) de fora: o mesmo freio passa de uma lista para outra."""
    parar = threading.Event()
    nomes = Nomes(cartas, lambda c: ({c.lower()}, True), parar)
    nomes.trabalhar()
    dormido = []

    def dormir(s):
        dormido.append(s)
        relogio[0] += s
        if ao_dormir:
            ao_dormir()

    medida = Medida(LOJA, notas.append, freio.agora, freio.ultimo) if notas is not None else None
    buscar_na_loja(LOJA, cartas, nomes, parar, lambda t, d: None, dormir=dormir, freio=freio, medida=medida)
    return dormido


def test_lista_nova_espera_a_pausa_desde_o_ultimo_pedido(monkeypatch):
    LojaFalsa(monkeypatch)
    relogio = [0.0]
    freio = Freio((60,), agora=lambda: relogio[0])
    assert lista_com_freio(["A"], freio, relogio) == []  # 1ª lista: o 1º pedido sai na hora
    relogio[0] += 1  # a pessoa cancela e começa outra lista 1 s depois
    freio.nova_lista()
    notas = []
    dormido = lista_com_freio(["B"], freio, relogio, notas)
    assert sum(dormido) >= lista.LISTA_PAUSA - 1  # esperou o resto da pausa desde o último pedido
    assert "depois do anterior da lista anterior" in notas[0]


def test_lista_nova_espera_a_resposta_do_pedido_da_lista_cancelada(monkeypatch):
    loja = LojaFalsa(monkeypatch)
    relogio = [0.0]
    freio = Freio((60,), agora=lambda: relogio[0])
    freio.saiu()  # a lista cancelada ainda espera a resposta (verificação do site na janela)
    freio.nova_lista()
    pedido_em = []

    def resposta_chega():
        if freio.pedindo and relogio[0] >= 20:
            freio.voltou()

    monkeypatch.setattr(lista, "safe_search", lambda *a: pedido_em.append(relogio[0]) or loja.buscar(*a))
    lista_com_freio(["B"], freio, relogio, ao_dormir=resposta_chega)
    assert pedido_em[0] >= 20 + lista.LISTA_PAUSA  # esperou a resposta e, depois dela, a pausa normal
    assert not freio.pedindo and freio.ultimo == relogio[0]


def test_lista_nova_depois_de_um_tempo_sai_na_hora(monkeypatch):
    LojaFalsa(monkeypatch)
    relogio = [0.0]
    freio = Freio((60,), agora=lambda: relogio[0])
    lista_com_freio(["A"], freio, relogio)
    relogio[0] += 100
    freio.nova_lista()
    assert lista_com_freio(["B"], freio, relogio) == []


def test_lista_nova_continua_a_pausa_e_o_ritmo_da_loja():
    relogio = [0.0]
    freio = Freio((25, 36), agora=lambda: relogio[0])
    freio.saiu()
    freio.bloqueou()
    ritmo = freio.ritmo
    relogio[0] = 5
    freio.nova_lista()
    assert freio.falta() == 20 and freio.ritmo == ritmo and freio.tentativa == 1  # a pausa continua
    relogio[0] = 5 + lista.LISTA_ESQUECER + 1
    freio.nova_lista()
    assert freio.ritmo == lista.LISTA_PAUSA and freio.tentativa == 0  # muito tempo sem pedido: ritmo normal


def test_lista_nova_zera_a_desistencia():
    relogio = [0.0]
    freio = Freio((10,), agora=lambda: relogio[0])
    freio.bloqueou()
    relogio[0] = 11
    freio.bloqueou()
    assert freio.desistiu
    freio.nova_lista()
    assert not freio.desistiu and freio.tentativa == 0


def test_so_busca_as_cartas_pedidas(monkeypatch):
    """Ao editar a lista, a loja busca só as cartas novas (as outras a página já tem)."""
    loja = LojaFalsa(monkeypatch)
    parar = threading.Event()
    cartas = ["A", "B", "C"]
    nomes = Nomes(cartas, lambda c: ({c.lower()}, True), parar)
    nomes.trabalhar(precisa={2})
    eventos = []
    buscar_na_loja(LOJA, cartas, nomes, parar, lambda t, d: eventos.append((t, d)), dormir=lambda s: None, indices=[2])
    assert loja.pedidos == [("busca", "C")]
    assert [(t, d.get("i")) for t, d in eventos] == [("lista", 2), ("listafim", None)]


def test_compradas_vao_para_o_fim_da_fila(monkeypatch):
    """Marcada como comprada (✓) com a lista rodando: a loja busca as outras primeiro."""
    loja = LojaFalsa(monkeypatch)
    parar = threading.Event()
    cartas = ["A", "B", "C", "D"]
    nomes = Nomes(cartas, lambda c: ({c.lower()}, True), parar)
    nomes.trabalhar()
    compradas = [frozenset()]

    def postar(tipo, dados):
        if tipo == "lista" and dados["i"] == 0:  # depois da 1ª carta, a pessoa marca B e C
            compradas[0] = frozenset({1, 2})
        if tipo == "lista" and dados["i"] == 3:  # e desmarca C: ela volta antes de B
            compradas[0] = frozenset({1})

    buscar_na_loja(LOJA, cartas, nomes, parar, postar, dormir=lambda s: None, adiadas=lambda: compradas[0])
    assert [c for _, c in loja.pedidos] == ["A", "D", "C", "B"]


def test_carta_de_duas_faces_tenta_a_frente_com_a_pausa(monkeypatch):
    """A loja escreve só a frente ("Tatuzão da Bronze / Brass's Tunnel-Grinder"): o nome inteiro não
    acha; a lista tenta a frente, como um pedido novo (com a pausa da lista)."""
    loja = LojaFalsa(monkeypatch, buscas={"Brass's Tunnel-Grinder": ["found"]})
    parar = threading.Event()
    carta = "Brass's Tunnel-Grinder // Tecutlan, the Searing Rift"
    nomes = Nomes([carta], lambda c: ({c.lower(), "brass's tunnel-grinder", "tecutlan, the searing rift"}, True), parar)
    nomes.trabalhar()
    eventos, pausas = [], []
    buscar_na_loja(LOJA, [carta], nomes, parar, lambda t, d: eventos.append((t, d)),
                   dormir=lambda s: pausas.append(s))
    assert loja.pedidos[:2] == [("busca", carta), ("busca", "Brass's Tunnel-Grinder")]
    assert eventos[0][1]["res"].status == "found"


def test_carta_dividida_que_a_loja_tem_com_o_nome_inteiro_busca_uma_vez(monkeypatch):
    loja = LojaFalsa(monkeypatch, buscas={"Fire // Ice": ["found"]})
    eventos, _ = rodar(["Fire // Ice"])
    assert [p for p in loja.pedidos if p[0] == "busca"] == [("busca", "Fire // Ice")]
    assert eventos[0][1]["res"].status == "found"


def test_nada_a_buscar_termina_logo(monkeypatch):
    loja = LojaFalsa(monkeypatch)
    parar = threading.Event()
    nomes = Nomes(["A"], lambda c: ({c.lower()}, True), parar)
    nomes.trabalhar(precisa=set())
    eventos = []
    buscar_na_loja(LOJA, ["A"], nomes, parar, lambda t, d: eventos.append(t), dormir=lambda s: None, indices=[])
    assert eventos == ["listafim"] and loja.pedidos == []


def test_nomes_so_consulta_as_cartas_pedidas():
    consultadas = []
    nomes = Nomes(["A", "B"], lambda c: consultadas.append(c) or ({c.lower() + "!"}, True), threading.Event())
    nomes.trabalhar(precisa={1})
    assert consultadas == ["B"] and nomes.de(0) == {"a"} and nomes.de(1) == {"b!"}


def test_cancelar_com_a_pagina_aberta_nao_conta_como_bloqueio(monkeypatch):
    # a janela larga a página da lista cancelada e devolve "blocked": a loja não barrou nada
    parar, freio = threading.Event(), lista.Freio()

    def busca(loja, carta, paginas):
        parar.set()
        return StoreResult(loja, "", "blocked")

    monkeypatch.setattr(lista, "safe_search", busca)
    nomes = Nomes(["A", "B"], lambda c: ({c.lower()}, True), parar)
    nomes.trabalhar()
    lista.buscar_na_loja(LOJA, ["A", "B"], nomes, parar, lambda *a: None, freio=freio)
    assert (freio.tentativa, freio.falta()) == (0, 0)


def test_lista_longa_continua_na_janela_depois_de_um_bloqueio(monkeypatch):
    mandadas = []
    monkeypatch.setattr(lista.rede, "ir_pelo_navegador", lambda loja: mandadas.append(1) or True)
    respostas = ["blocked"] + ["none"] * lista.LISTA_NAVEGADOR_A_PARTIR
    monkeypatch.setattr(lista, "safe_search", lambda loja, carta, paginas: StoreResult(loja, "", respostas.pop(0)))
    rodar([f"Carta {n}" for n in range(lista.LISTA_NAVEGADOR_A_PARTIR)])
    assert mandadas == [1, 1]


def test_lista_longa_vai_pelo_navegador_desde_o_comeco(monkeypatch):
    from buscador.config import LISTA_NAVEGADOR_A_PARTIR
    mandadas = []
    monkeypatch.setattr(lista.rede, "ir_pelo_navegador", lambda loja: mandadas.append(loja["name"]) or True)
    LojaFalsa(monkeypatch)
    rodar([f"Carta {n}" for n in range(LISTA_NAVEGADOR_A_PARTIR - 1)])
    assert mandadas == []  # lista curta: pelo pedido simples
    rodar([f"Carta {n}" for n in range(LISTA_NAVEGADOR_A_PARTIR)])
    assert mandadas == [LOJA["name"]]
