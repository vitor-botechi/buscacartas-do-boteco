"""Navegador do programa: as lojas que pedem a verificação do Cloudflare são lidas por uma janela própria."""
import threading

import pytest

from buscador import rede
from buscador.web import navegador as nav_mod
from buscador.web.navegador import NavegadorDaLoja, Registro, RespostaDoNavegador

DESAFIO = ("<html><head><title>Just a moment...</title></head><body>"
           "<script>window._cf_chl_opt = {cType: 'managed'};</script></body></html>")
LOJA = {"name": "Loja Teste", "url": "https://www.loja.example"}


class Eventos:
    def __init__(self):
        self.closed = self
        self.loaded = threading.Event()

    def __iadd__(self, funcao):
        self.ao_fechar = funcao
        return self


class JanelaFalsa:
    """Responde ao estado da página com a sequência `estados` (o último se repete)."""

    def __init__(self, estados, html="<html><body>loja</body></html>"):
        self.estados, self.html = list(estados), html
        self.events = Eventos()
        self.abertas, self.escondida = [], False

    def evaluate_js(self, script):
        if script == nav_mod._ESTADO_JS:
            estado = self.estados.pop(0) if len(self.estados) > 1 else self.estados[0]
            if estado == "fechar":
                self.events.ao_fechar()
                return {}
            return estado
        if "outerHTML" in script:
            return self.html
        return None

    def load_url(self, url):
        self.abertas.append(url)
        self.events.loaded.set()  # carrega na hora

    def set_title(self, titulo):
        pass

    def show(self):
        self.escondida = False

    def hide(self):
        self.escondida = True

    def get_current_url(self):
        return self.abertas[-1] if self.abertas else "https://www.loja.example/primeira"


class Relogio:
    def __init__(self):
        self.t = 0.0

    def agora(self):
        return self.t

    def dormir(self, s):
        if threading.current_thread() is threading.main_thread():
            self.t += s  # a espera de esconder a janela (outra thread) não avança o relógio do teste


def navegador_com(janela, anotar=None):
    rel = Relogio()
    nav = NavegadorDaLoja(criar=lambda titulo, url: janela, agora=rel.agora, dormir=rel.dormir,
                          anotar=anotar or (lambda texto: None))
    return nav, rel


PRONTA = {"velha": False, "pronta": True, "desafio": False}
CARREGANDO = {"velha": False, "pronta": False, "desafio": False}
VERIFICANDO = {"velha": False, "pronta": True, "desafio": True}


def test_espera_a_verificacao_passar_e_le_a_pagina():
    janela = JanelaFalsa([CARREGANDO, VERIFICANDO, VERIFICANDO, PRONTA])
    nav, _ = navegador_com(janela)
    r = nav.obter("https://www.loja.example/?busca=x", "Loja Teste")
    assert (r.status_code, r.text) == (200, janela.html)


def test_janela_so_aparece_enquanto_a_verificacao_esta_na_tela():
    janela = JanelaFalsa([CARREGANDO, VERIFICANDO, PRONTA])
    janela.escondida = True  # é criada escondida
    vistas = []
    janela.show = lambda: (vistas.append("mostra"), setattr(janela, "escondida", False))
    janela.hide = lambda: (vistas.append("esconde"), setattr(janela, "escondida", True))
    nav, _ = navegador_com(janela)
    nav.obter("https://www.loja.example/?busca=x", "Loja Teste")
    assert vistas == ["mostra", "esconde"] and janela.escondida


def test_pagina_sem_verificacao_nunca_mostra_a_janela():
    janela = JanelaFalsa([CARREGANDO, PRONTA])
    janela.show = lambda: pytest.fail("mostrou a janela sem verificação")
    nav, _ = navegador_com(janela)
    nav.obter("https://www.loja.example/a")
    nav.obter("https://www.loja.example/b")


def test_segunda_pagina_reaproveita_a_janela_e_espera_a_pagina_nova():
    janela = JanelaFalsa([PRONTA])
    nav, _ = navegador_com(janela)
    nav.obter("https://www.loja.example/a")
    janela.estados = [{"velha": True, "pronta": True, "desafio": False}, PRONTA]  # ainda a página anterior
    r = nav.obter("https://www.loja.example/b")
    assert janela.abertas == ["https://www.loja.example/b"] and r.url == "https://www.loja.example/b"


def test_mesmo_endereco_de_novo_passa_antes_por_uma_pagina_em_branco():
    # a loja barrou (429) e a lista tenta a mesma carta: o navegador ignoraria o mesmo endereço e a leitura
    # ficaria 20 s sem resposta a cada tentativa (WebViewException), para sempre
    janela = JanelaFalsa([PRONTA])
    anotado = []
    nav, _ = navegador_com(janela, anotado.append)
    nav.obter("https://www.loja.example/a")
    janela.estados = [{**PRONTA, "status": 429}]
    nav.obter("https://www.loja.example/b")
    janela.estados = [PRONTA]
    nav.obter("https://www.loja.example/b")
    assert janela.abertas == ["https://www.loja.example/b", "about:blank", "https://www.loja.example/b"]
    assert any("página em branco" in a for a in anotado)


def test_mesmo_endereco_da_primeira_pagina_tambem():
    janela = JanelaFalsa([PRONTA])
    nav, _ = navegador_com(janela)
    nav.obter("https://www.loja.example/a")  # a janela nasce já com este endereço
    nav.obter("https://www.loja.example/a")
    assert janela.abertas == ["about:blank", "https://www.loja.example/a"]


def test_verificacao_que_nao_termina_vira_bloqueio():
    janela = JanelaFalsa([VERIFICANDO], html=DESAFIO)
    nav, rel = navegador_com(janela)
    r = nav.obter("https://www.loja.example/?busca=x")
    assert r.status_code == 403 and "_cf_chl_opt" in r.text
    assert rel.t > nav_mod.ESPERA_VERIFICAR  # esperou a pessoa clicar na verificação, se fosse preciso


def test_verificacao_sem_clique_deixa_a_janela_a_vista_para_quem_voltar():
    janela = JanelaFalsa([VERIFICANDO], html=DESAFIO)
    janela.escondida = True
    janela.show = lambda: setattr(janela, "escondida", False)
    janela.hide = lambda: setattr(janela, "escondida", True)
    nav, _ = navegador_com(janela)
    assert nav.obter("https://www.loja.example/?busca=x").status_code == 403
    assert not janela.escondida  # continua mostrando a verificação
    janela.estados = [PRONTA]
    nav.obter("https://www.loja.example/?busca=y")  # a pessoa confirmou: a próxima página esconde a janela
    assert janela.escondida


def test_janela_fechada_pela_pessoa_vira_bloqueio_e_abre_outra_depois():
    janelas = [JanelaFalsa(["fechar"]), JanelaFalsa([PRONTA])]
    rel = Relogio()
    nav = NavegadorDaLoja(criar=lambda titulo, url: janelas.pop(0), agora=rel.agora, dormir=rel.dormir,
                          anotar=lambda texto: None)
    assert nav.obter("https://www.loja.example/a").status_code == 403
    assert nav.obter("https://www.loja.example/b").status_code == 200


def test_buscas_passam_na_frente_das_paginas_de_produto():
    janela = JanelaFalsa([PRONTA])
    nav, _ = navegador_com(janela)
    liberar = threading.Event()
    lidas = []
    original = nav._obter

    def obter_devagar(url, loja):
        if url.endswith("/primeira"):
            liberar.wait(5)  # segura a janela até todos estarem na fila
        lidas.append(url)
        return original(url, loja)

    nav._obter = obter_devagar
    pedidos = [("/primeira", 1), ("/produto", 1), ("/busca", 0)]
    threads = []
    for caminho, prio in pedidos:
        t = threading.Thread(target=nav.obter, args=("https://www.loja.example" + caminho, "", prio))
        t.start()
        threads.append(t)
        while len(nav._esperando) < len(threads):
            pass
    liberar.set()
    for t in threads:
        t.join(5)
    assert [u.rsplit("/", 1)[1] for u in lidas] == ["primeira", "busca", "produto"]


def test_ao_fechar_o_programa_a_janela_fecha_e_nao_abre_outra():
    destruidas = []
    janela = JanelaFalsa([PRONTA])
    janela.destroy = lambda: destruidas.append(1)
    nav, _ = navegador_com(janela)
    nav.obter("https://www.loja.example/a")
    nav.fechar()
    assert destruidas == [1]
    assert nav.obter("https://www.loja.example/b").status_code == 403


def test_registro_anota_so_quando_o_estado_muda():
    notas = []
    janela = JanelaFalsa([CARREGANDO, VERIFICANDO, VERIFICANDO, VERIFICANDO, PRONTA])
    nav, _ = navegador_com(janela, anotar=notas.append)
    nav.obter("https://www.loja.example/?busca=x", "Loja Teste")
    assert sum("s: verificação do Cloudflare" in n for n in notas) == 1
    assert any("lida em" in n for n in notas)


def test_registro_conta_por_que_desistiu():
    notas = []
    nav, _ = navegador_com(JanelaFalsa([VERIFICANDO], html=DESAFIO), anotar=notas.append)
    nav.obter("https://www.loja.example/?busca=x", "Loja Teste")
    assert any("a verificação não terminou" in n for n in notas)


def test_registro_grava_no_arquivo_com_cabecalho(tmp_path):
    caminho = tmp_path / "debug" / "navegador.txt"
    reg = Registro(str(caminho))
    reg("primeira")
    reg("segunda")
    linhas = caminho.read_text(encoding="utf-8").strip().splitlines()
    assert linhas[0].startswith("=== BuscaCartas") and linhas[1].endswith("primeira") and len(linhas) == 3


class NavFalso:
    def __init__(self):
        self.pedidos, self.notas = [], []
        self.anotar = self.notas.append

    def obter(self, url, loja="", prioridade=1):
        self.pedidos.append(url)
        return RespostaDoNavegador("<html>pela janela</html>", url)


class Resp:
    def __init__(self, text, status_code=200):
        self.text, self.status_code, self.headers, self.url = text, status_code, {}, ""


@pytest.fixture
def com_navegador(monkeypatch):
    nav = NavFalso()
    pedidos = []

    def get_falso(url, **_):
        pedidos.append(url)
        return Resp(DESAFIO, 403)

    monkeypatch.setattr(rede.requests, "get", get_falso)
    rede.usar_navegador(nav)
    yield nav, pedidos
    rede.usar_navegador(None)


def test_loja_que_pede_verificacao_passa_a_ir_pelo_navegador(com_navegador):
    nav, pedidos = com_navegador
    r = rede.get(LOJA, "https://www.loja.example/1")
    assert r.text == "<html>pela janela</html>"
    rede.get(LOJA, "https://www.loja.example/2")  # a mesma loja: direto pela janela
    assert pedidos == ["https://www.loja.example/1"]
    assert nav.notas == ["[Loja Teste] pediu a verificação (HTTP 403): vai pelo navegador"]
    assert nav.pedidos == ["https://www.loja.example/1", "https://www.loja.example/2"]


def test_aviso_de_verificacao_so_quando_vai_pelo_navegador(com_navegador):
    avisos = []
    rede.ao_usar_navegador(lambda: avisos.append(1))
    try:
        rede.get(LOJA, "https://www.loja.example/1")
    finally:
        rede.ao_usar_navegador(None)
    assert avisos == [1]


def test_cada_loja_tem_a_sua_janela_e_elas_leem_em_paralelo():
    criadas = []
    segura = threading.Event()

    class JanelaQueSegura(JanelaFalsa):
        def evaluate_js(self, script):
            if "loja-a" in self.abertas_em:
                segura.wait(5)  # a loja A fica carregando até a B terminar
            return super().evaluate_js(script)

    def criar(titulo, url):
        janela = JanelaQueSegura([PRONTA])
        janela.abertas_em = url
        criadas.append(janela)
        return janela

    nav = nav_mod.Navegador(criar=criar, anotar=lambda t: None)
    t = threading.Thread(target=nav.obter, args=("https://www.loja-a.example/x",))
    t.start()
    r = nav.obter("https://www.loja-b.example/x")  # não espera a loja A
    segura.set()
    t.join(5)
    assert r.status_code == 200 and len(criadas) == 2


def test_fechar_o_programa_fecha_as_janelas_de_todas_as_lojas():
    destruidas = []

    def criar(titulo, url):
        janela = JanelaFalsa([PRONTA])
        janela.destroy = lambda: destruidas.append(url)
        return janela

    nav = nav_mod.Navegador(criar=criar, anotar=lambda t: None)
    nav.obter("https://www.loja-a.example/x")
    nav.obter("https://www.loja-b.example/x")
    nav.fechar()
    assert len(destruidas) == 2 and nav.obter("https://www.loja-c.example/x").status_code == 403


def test_pagina_de_erro_da_loja_pelo_navegador_vira_bloqueio():
    janela = JanelaFalsa([{**PRONTA, "status": 429}])
    nav, _ = navegador_com(janela)
    assert nav.obter("https://www.loja.example/x").status_code == 429


def test_simulacao_alterna_entre_passar_sozinha_e_pedir_clique():
    nav = nav_mod.Navegador(criar=lambda titulo, url, html=None: JanelaFalsa([PRONTA]), anotar=lambda t: None,
                            simular=True)
    pedidos = [nav._proxima_simulacao() for _ in range(4)]
    assert pedidos == [False, True, False, True]


def test_sem_navegador_ligado_continua_como_antes(monkeypatch):
    rede.usar_navegador(None)
    monkeypatch.setattr(rede.requests, "get", lambda url, **_: Resp(DESAFIO, 403))
    assert rede.get(LOJA, "https://www.loja.example/1").status_code == 403


def test_modo_simular_mostra_verificacao_de_mentira_uma_vez_por_loja():
    criadas = []
    janela = JanelaFalsa([VERIFICANDO, PRONTA])
    janela.load_html = lambda html: criadas.append("html")

    def criar(titulo, url, html=None):
        criadas.append("html" if html else "url")
        return janela

    rel = Relogio()
    nav = NavegadorDaLoja(criar=criar, agora=rel.agora, dormir=rel.dormir, anotar=lambda t: None, simular=True)
    nav.obter("https://www.loja.example/a", "Loja")
    janela.estados = [PRONTA]
    nav.obter("https://www.loja.example/b", "Loja")
    assert criadas == ["html"] and janela.abertas == ["https://www.loja.example/b"]


def test_lista_vai_mais_devagar_na_loja_lida_pelo_navegador(com_navegador):
    from buscador import lista
    from buscador.config import LISTA_FATOR_NAVEGADOR
    assert lista._pausa(3.0, LOJA) < 3.0 * 1.5 + 0.001  # ainda pelo pedido simples
    rede.get(LOJA, "https://www.loja.example/1")  # pediu a verificação: passa a ir pelo navegador
    assert lista._pausa(3.0, LOJA) >= 3.0 * LISTA_FATOR_NAVEGADOR


# ---- lista longa: pelo navegador desde o 1º pedido -------------------------------------------------

def test_loja_mandada_antes_vai_pelo_navegador_sem_pedido_simples(com_navegador):
    nav, pedidos = com_navegador
    assert rede.ir_pelo_navegador(LOJA) is True
    rede.get(LOJA, "https://www.loja.example/1")
    assert pedidos == [] and nav.pedidos == ["https://www.loja.example/1"]
    assert nav.notas == ["[Loja Teste] lista longa: vai pelo navegador, sem esperar a verificação"]
    assert not rede.pediu_verificacao(LOJA)  # foi mandada: a loja não pediu nada


def test_loja_que_pediu_a_verificacao_fica_anotada(com_navegador):
    rede.get(LOJA, "https://www.loja.example/1")
    assert rede.pediu_verificacao(LOJA)


def test_sem_navegador_ligado_nao_manda_a_loja():
    rede.usar_navegador(None)
    assert rede.ir_pelo_navegador(LOJA) is False and not rede.pelo_navegador(LOJA)


def test_avisa_quando_a_janela_aparece_com_a_verificacao():
    avisos = []
    nav_mod.ao_mostrar_verificacao(lambda: avisos.append(1))
    try:
        nav, _ = navegador_com(JanelaFalsa([CARREGANDO, VERIFICANDO, PRONTA]))
        nav.obter("https://www.loja.example/?busca=x", "Loja Teste")
        nav.obter("https://www.loja.example/?busca=y", "Loja Teste")  # sem verificação: sem aviso
    finally:
        nav_mod.ao_mostrar_verificacao(None)
    assert avisos == [1]


# ---- janela travada, busca trocada e volta ao pedido simples (27/12/2026) ----------------------------
NA_ANTERIOR = {"velha": True}
SEM_IMAGEM = {"velha": False, "pronta": False, "texto": True, "desafio": False}
BUSCA = "https://www.loja.example/?view=ecom/itens&busca="


def test_janela_que_nao_carrega_e_descartada_e_a_proxima_leitura_abre_outra():
    presa, nova = JanelaFalsa([NA_ANTERIOR]), JanelaFalsa([PRONTA])
    destruidas = []
    presa.destroy = lambda: (destruidas.append(1), presa.events.ao_fechar())  # o pywebview avisa que fechou
    janelas, notas, rel = [presa, nova], [], Relogio()
    nav = NavegadorDaLoja(criar=lambda titulo, url: janelas.pop(0), agora=rel.agora, dormir=rel.dormir,
                          anotar=notas.append)
    r = nav.obter(BUSCA + "a", "Loja Teste")
    assert (r.status_code, r.motivo, destruidas) == (403, "travou", [1])
    assert rel.t < nav_mod.ESPERA_CARREGAR + 1
    assert not any("a pessoa fechou" in n for n in notas)
    assert nav.obter(BUSCA + "a", "Loja Teste").status_code == 200  # o mesmo endereço, numa janela nova
    assert nova.abertas == []  # nasceu já com o endereço: sem página em branco


def test_endereco_a_que_a_propria_pagina_levou_tambem_passa_pela_pagina_em_branco():
    janela = JanelaFalsa([{**PRONTA, "url": "https://www.loja.example/b"}])
    nav, _ = navegador_com(janela)
    assert nav.obter("https://www.loja.example/a").url == "https://www.loja.example/b"
    nav.obter("https://www.loja.example/b")  # a janela já está nele: sem a página em branco, nada carregaria
    assert janela.abertas == ["about:blank", "https://www.loja.example/b"]


def test_pagina_com_imagem_que_nao_chega_e_lida_pelo_texto():
    janela = JanelaFalsa([SEM_IMAGEM])
    nav, rel = navegador_com(janela)
    assert nav.obter(BUSCA + "a").status_code == 200
    assert nav_mod.ESPERA_RECURSOS <= rel.t < nav_mod.ESPERA_RECURSOS + 1


def test_html_que_nao_vem_na_hora_e_pedido_de_novo():
    janela = JanelaFalsa([PRONTA])
    respostas = ["", TimeoutError(), "<html>loja</html>"]
    original = janela.evaluate_js

    def avaliar(script):
        if script != "document.documentElement.outerHTML":
            return original(script)
        r = respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    janela.evaluate_js = avaliar
    nav, _ = navegador_com(janela)
    assert nav.obter(BUSCA + "a").text == "<html>loja</html>"


def test_verificacao_aparece_mesmo_antes_de_a_pagina_terminar_de_carregar():
    janela = JanelaFalsa([{**SEM_IMAGEM, "desafio": True}] * 30 + [PRONTA])
    mostradas = []
    janela.show = lambda: mostradas.append(1)
    nav, _ = navegador_com(janela)
    assert nav.obter(BUSCA + "a").status_code == 200
    assert mostradas == [1]


def test_pergunta_vai_direto_ao_navegador_sem_esperar_a_pagina():
    class Gui:
        def evaluate_js(self, script, uid, parse_json):
            return (script, uid)

    class Janela:
        gui, uid = Gui(), "loja"

        def evaluate_js(self, script):
            raise AssertionError("esperaria a página inteira")

    assert nav_mod._avaliar(Janela(), "1") == ("1", "loja")


def test_janela_que_nao_responde_tem_limite_de_tempo(monkeypatch):
    monkeypatch.setattr(nav_mod, "ESPERA_RESPOSTA", 0.05)
    solta = threading.Event()

    class Janela:
        uid = "loja"

        class gui:
            evaluate_js = staticmethod(lambda *a: solta.wait(5))

    with pytest.raises(TimeoutError):
        nav_mod._avaliar(Janela(), "1")
    with pytest.raises(TimeoutError):
        nav_mod._avaliar(Janela(), "1", 0.02)
    solta.set()


def test_busca_nova_larga_a_pagina_da_anterior():
    janela = JanelaFalsa([NA_ANTERIOR])
    nav, rel = navegador_com(janela)
    nav_mod.cancelar_se(lambda: rel.t > 2)
    try:
        r = nav.obter(BUSCA + "a")
        assert r.status_code == 403 and r.motivo == "" and rel.t < 3
        assert nav.obter(BUSCA + "b").status_code == 403 and janela.abertas == []  # nem abre
    finally:
        nav_mod.cancelar_se(None)
    janela.estados = [PRONTA]
    assert nav.obter(BUSCA + "c").status_code == 200  # a janela continua servindo


def test_busca_trocada_sai_da_fila_sem_esperar_a_vez():
    nav, _ = navegador_com(JanelaFalsa([PRONTA]))
    nav._esperando.append((0, 0))  # alguém está com a janela
    resposta = []

    def antiga():
        nav_mod.cancelar_se(lambda: True)
        resposta.append(nav.obter(BUSCA + "a"))

    t = threading.Thread(target=antiga)
    t.start()
    t.join(5)
    assert resposta[0].status_code == 403 and nav._esperando == [(0, 0)]


@pytest.mark.parametrize("resposta, espera", [
    (RespostaDoNavegador("<title>Access denied</title>", "", 429), True),
    (RespostaDoNavegador("", "", 403, "travou"), False)])
def test_loja_recusada_ou_travada_volta_ao_pedido_simples(com_navegador, monkeypatch, resposta, espera):
    nav, pedidos = com_navegador
    nav.obter = lambda *a, **k: resposta
    res = rede.search_store(LOJA, "Sol Ring")
    assert (res.status, res.msg) == ("blocked", "limite" if espera else "travou")
    assert not rede.pelo_navegador(LOJA) and not rede.pediu_verificacao(LOJA)
    assert bool(rede.falta_pausa(LOJA)) is espera
    monkeypatch.setattr(rede.requests, "get", lambda url, **_: pedidos.append(url) or Resp("<html>txt_estoque</html>"))
    if espera:  # durante a pausa, a busca não sai; as outras lojas seguem
        assert rede.search_store(LOJA, "Sol Ring").msg == "limite" and len(pedidos) == 1
        assert rede.search_store({"name": "B", "url": "https://b.example"}, "Sol Ring").status == "none"
        rede._pausa_ate.clear()
    assert rede.search_store(LOJA, "Sol Ring").status == "none"  # lida pelo pedido simples


def test_verificacao_nao_concluida_continua_na_janela(com_navegador):
    nav, _ = com_navegador
    nav.obter = lambda *a, **k: RespostaDoNavegador(DESAFIO, "", 403)
    assert rede.search_store(LOJA, "Sol Ring").msg == "verificacao"
    assert rede.pelo_navegador(LOJA) and not rede.falta_pausa(LOJA)
