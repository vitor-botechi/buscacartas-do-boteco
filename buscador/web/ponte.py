"""Lado Python da interface HTML: a página chama os métodos públicos da Ponte.

Regras:
- Cada busca recebe um search_id (sid). Ao iniciar outra busca, ou ao cancelar, o sid aumenta e o
  AutoCtl da busca anterior é parado; a página ignora acontecimentos com sid antigo.
- Acontecimentos da busca vão para a página por app.evento(tipo, sid, dados). Tipos: result, names,
  offers, autostart, autostep, autoend, autostop; e, na busca de uma lista (buscar_lista), lista,
  listapausa, listaretoma, listaverifica, listadesiste e listafim.
- O pywebview roda cada chamada da página numa thread própria, por isso "detalhes" e "nomes_exatos"
  podem esperar a resposta da loja sem travar a janela.
- Atributos começam com "_" para o pywebview não expô-los à página.
"""

import json
import random
import sys
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor

from buscador import __version__, atualizacao, edicao, lista, nomes, rede
from buscador.armazenamento import (
    default_name,
    host_key,
    load_settings,
    load_stores,
    normalize_base,
    save_settings,
    save_stores,
)
from buscador.automatico import AutoCtl, auto_details, load_items
from buscador.config import (
    AUTO_TOTAL_CAP,
    BLOCK_COOLDOWN,
    DEFAULT_AUTO_LIMIT,
    HISTORY_MAX,
    LISTA_MAX_CARTAS,
    MAX_AUTO_LIMIT,
    MAX_ITEMS_PER_STORE,
    STALE_AFTER,
)
from buscador.lojas.ligamagic import build_search_url, liga_card_url
from buscador.rede import HAS_SCRAPING, fetch_product, fetch_store_look, safe_search
from buscador.registro import Registro
from buscador.scryfall import card_art, forget_art, matches_exact, resolve_names
from buscador.texto import clean_card_name, frente, norm
from buscador.web import navegador as janela_do_navegador
from buscador.web import serializar


def ler_area_de_transferencia():
    """Texto copiado (Windows). Devolve None fora do Windows: aí a página tenta pelo navegador."""
    if sys.platform != "win32":
        return None
    import ctypes

    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    u.GetClipboardData.restype = ctypes.c_void_p
    k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = [ctypes.c_void_p]
    k.GlobalUnlock.argtypes = [ctypes.c_void_p]
    if not u.OpenClipboard(None):
        return ""
    try:
        h = u.GetClipboardData(13)  # CF_UNICODETEXT
        if not h:
            return ""
        p = k.GlobalLock(h)
        if not p:
            return ""
        try:
            return ctypes.wstring_at(p)
        finally:
            k.GlobalUnlock(h)
    finally:
        u.CloseClipboard()


def primeira_linha_limpa(texto):
    return clean_card_name(next((ln for ln in (texto or "").splitlines() if ln.strip()), ""))


FRETE_MAX = 500  # reais: o carrinho da lista só usa o frete para comparar lojas


def liga_da_busca(carta):
    """Endereço da carta buscada na LigaMagic, para o botão "LigaMagic ↗" do resumo quando nenhuma loja
    tem a carta. Usa o nome em inglês da base ('Raio' -> 'Lightning Bolt'), sem consulta; se o nome não
    está na base ou é de mais de uma carta ('Sorte Inesperada'), vai o texto buscado, e a LigaMagic procura."""
    ingles = nomes.BASE.ingles_de(carta)
    return liga_card_url(ingles[0] if len(ingles) == 1 else carta)


class Ponte:
    def __init__(self, janela=None):
        self._janela = janela
        self._lock = threading.Lock()
        self._sid = 0
        self._ctl = None
        self._lojas = load_stores()
        self._carta = ""
        self._resultados = {}  # url da loja -> StoreResult da busca atual
        self._nomes = None  # nomes aceitos pelo "Apenas nome exato" na busca atual
        self._postar = None  # como a busca atual manda as edições carregadas para a página
        self._carregando = set()  # lojas com "Carregar todos os preços" em andamento
        self._sid_busca = 0  # busca a que _resultados pertence
        self._bloqueio_em = None  # quando uma loja limitou as requisições nesta busca (time.monotonic)
        self._comecar = None  # (sid, função) da lista preparada, à espera de comecar_lista
        self._compradas = None  # (sid, [posições das cartas compradas]) da lista: ficam para o fim da fila
        self._registro_lista = Registro("lista.txt")  # ritmo de cada loja na busca de lista (debug/lista.txt)
        self._freios = {}  # url da loja -> lista.Freio: último pedido, pausa e ritmo, de uma lista para outra

    # ---- envio para a página ---------------------------------------------------
    def _enviar(self, tipo, sid, dados):
        if self._janela is None:
            return
        js = f"window.app && app.evento({json.dumps(tipo)}, {sid}, {json.dumps(dados, ensure_ascii=False)})"
        try:
            self._janela.evaluate_js(js)
        except Exception:  # noqa: BLE001 - janela fechando: nada a fazer
            pass

    # ---- início e preferências -------------------------------------------------
    def iniciar(self):
        return {
            "versao": __version__,
            "pagina_versoes": atualizacao.PAGINA_VERSOES,
            "lojas": self._lojas_para_a_pagina(),
            "auto_limite": self._auto_limite_salvo(),
            "auto_max": MAX_AUTO_LIMIT,
            "itens_por_loja": MAX_ITEMS_PER_STORE,
            "historico_max": HISTORY_MAX,
            "velho_depois": STALE_AFTER,
            "tem_bibliotecas": HAS_SCRAPING,
            "pausa_bloqueio": BLOCK_COOLDOWN,
            "tutorial_visto": bool(load_settings().get("tutorial_visto")),
            "lista_max": LISTA_MAX_CARTAS,
            "lista_seg_por_carta": lista.segundos_estimados(1),
            "lista_pausa": f"{lista.LISTA_PAUSA:g} a {lista.LISTA_PAUSA * 1.5:g} s",
            "frete": self._frete_salvo(),
            "idioma_nome": self._idioma_nome_salvo(),
        }

    @staticmethod
    def _salvar_preferencia(chave, valor):
        """Grava uma preferência no config.json, mantendo as outras. Devolve o valor."""
        data = load_settings()
        data[chave] = valor
        save_settings(data)
        return valor

    def marcar_tutorial_visto(self):
        """A pessoa abriu o tutorial (ou dispensou o convite): o botão "Como funciona?" para de chamar atenção."""
        return self._salvar_preferencia("tutorial_visto", True)

    # ---- aviso de versão nova --------------------------------------------------------
    def versao_nova(self):
        """{"versao", "pagina", "download"} se saiu versão mais nova no GitHub; senão None.

        A página chama ao abrir; o pywebview roda numa thread própria, então a consulta não atrasa a tela.
        """
        return atualizacao.verificar()

    def adiar_versao(self, versao):
        """"Agora não" no aviso de versão nova."""
        atualizacao.adiar(versao)
        return True

    @staticmethod
    def _auto_limite_salvo():
        try:
            v = int(load_settings().get("auto_limit", DEFAULT_AUTO_LIMIT))
        except (TypeError, ValueError):
            v = DEFAULT_AUTO_LIMIT
        return max(0, min(MAX_AUTO_LIMIT, v))

    def salvar_auto_limite(self, valor):
        try:
            v = max(0, min(MAX_AUTO_LIMIT, int(valor)))
        except (TypeError, ValueError):
            v = DEFAULT_AUTO_LIMIT
        return self._salvar_preferencia("auto_limit", v)

    @staticmethod
    def _idioma_nome_salvo():
        return "en" if load_settings().get("idioma_nome") == "en" else "pt"

    def salvar_idioma_nome(self, idioma):
        """Qual nome da carta aparece em destaque nos resultados e nas sugestões: "pt" ou "en"."""
        return self._salvar_preferencia("idioma_nome", "en" if idioma == "en" else "pt")

    @staticmethod
    def _frete_salvo():
        try:
            v = float(load_settings().get("frete_adicionadas", 0))
        except (TypeError, ValueError):
            v = 0.0
        return round(max(0.0, min(FRETE_MAX, v)), 2)

    def salvar_frete(self, valor):
        """Frete (em reais) de cada loja adicionada, no carrinho mais barato da lista. As lojas que vêm no
        programa têm frete grátis (parceria). Devolve o valor guardado (0 a FRETE_MAX)."""
        try:
            v = round(max(0.0, min(FRETE_MAX, float(str(valor).replace(",", ".")))), 2)
        except (TypeError, ValueError):
            v = 0.0
        return self._salvar_preferencia("frete_adicionadas", v)

    # ---- lojas -------------------------------------------------------------------
    def _lojas_para_a_pagina(self):
        return [serializar.loja(s) for s in self._lojas]

    def marcar_lojas(self, marcadas):
        """marcadas: {url: true/false}."""
        with self._lock:
            for s in self._lojas:
                if s["url"] in marcadas:
                    s["enabled"] = bool(marcadas[s["url"]])
            save_stores(self._lojas)
            return self._lojas_para_a_pagina()

    def ordenar_lojas(self, urls):
        """Nova ordem das lojas (arrastadas na lista), na mesma ordem das próximas buscas."""
        pos = {u: i for i, u in enumerate(urls or [])}
        with self._lock:
            self._lojas.sort(key=lambda s: pos.get(s["url"], len(pos)))
            save_stores(self._lojas, manual_order=True)
            return self._lojas_para_a_pagina()

    def adicionar_loja(self, link, nome=""):
        try:
            base = normalize_base(link or "")
        except ValueError:
            return {"erro": "Isso não parece o link de um site. Exemplo: www.minhaloja.com.br"}
        if any(host_key(s["url"]) == host_key(base) for s in self._lojas):
            return {"erro": "Essa loja já está na lista."}
        ok, cor, cor2, logo = fetch_store_look(base)  # confere o site e lê cores e logo, para o cartão
        if not ok:
            return {"erro": f"Não consegui acessar {base}. Confira se o link está certo."}
        with self._lock:
            if any(host_key(s["url"]) == host_key(base) for s in self._lojas):
                return {"erro": "Essa loja já está na lista."}
            self._lojas.append({"name": (nome or "").strip() or default_name(base),
                                "url": base, "builtin": False, "enabled": True,
                                "color": cor or "", "color2": cor2 or "", "logo": logo or ""})
        save_stores(self._lojas)
        return {"lojas": self._lojas_para_a_pagina()}

    def remover_loja(self, url):
        with self._lock:
            self._lojas = [s for s in self._lojas if s["builtin"] or s["url"] != url]
            save_stores(self._lojas)
            return self._lojas_para_a_pagina()

    def _marcadas(self):
        return [s for s in self._lojas if s["enabled"]]

    # ---- utilidades --------------------------------------------------------------
    def colar(self):
        """Primeira linha do texto copiado, limpa. None = a página deve tentar ler sozinha."""
        texto = ler_area_de_transferencia()
        return None if texto is None else primeira_linha_limpa(texto)

    def texto_copiado(self):
        """Todo o texto copiado, para o "Colar" do botão direito (menu.js). None = a página tenta ler."""
        return ler_area_de_transferencia()

    def limpar_nome(self, texto):
        return primeira_linha_limpa(texto)

    def sugestoes(self, texto):
        """Autocompletar do campo da carta: [{"en", "pt", "img"}] (base de nomes, sem consulta)."""
        return nomes.BASE.sugerir(texto if isinstance(texto, str) else "")

    def parecidos(self, texto):
        """"Você quis dizer": nomes parecidos quando o texto não está em nenhum nome de carta.
        A edição pedida no fim ("Sol Ring (CMM)") não conta."""
        return nomes.BASE.parecidos(edicao.separar(texto)[0] if isinstance(texto, str) else "")

    def abrir(self, urls):
        for u in urls if isinstance(urls, list) else [urls]:
            if isinstance(u, str) and u.startswith(("http://", "https://")):
                webbrowser.open_new_tab(u)

    def abrir_lojas(self, carta):
        """Abre a busca da carta nas lojas marcadas, no navegador."""
        carta = clean_card_name(carta or "")
        if carta:
            self.abrir([build_search_url(s["url"], carta) for s in self._marcadas()])

    # ---- busca -------------------------------------------------------------------
    def _nova_busca(self, carta, orcamento):
        """Zera o estado para uma busca nova e para a anterior. Chamar com o _lock. Devolve (sid, AutoCtl)."""
        if self._ctl:
            self._ctl.stop.set()  # a busca anterior não precisa mais carregar detalhes
        self._sid += 1
        self._sid_busca = self._sid
        self._carta = carta
        self._resultados = {}
        self._nomes = None
        self._postar = None
        self._ctl = AutoCtl(orcamento)
        self._carregando = set()
        self._bloqueio_em = None
        return self._sid, self._ctl

    @staticmethod
    def _loja_da_busca(s):
        return {**serializar.aparencia(s), "nome": s["name"], "url": s["url"]}

    def cancelar(self):
        """Interrompe a busca em andamento; acontecimentos atrasados passam a ser ignorados."""
        with self._lock:
            self._sid += 1
            if self._ctl:
                self._ctl.stop.set()
            return self._sid

    def buscar(self, carta, exato, limite):
        """Começa a busca nas lojas marcadas. Devolve {sid, carta, edicao, liga, lojas} ou {erro}.

        Com a edição no fim ("Sol Ring (CMM)"), a loja é buscada só pelo nome, e "edicao" diz à página
        quais ofertas são da edição pedida (ela separa; a busca é a mesma)."""
        carta = clean_card_name(carta or "")
        lojas = self._marcadas()
        if not carta:
            return {"erro": "Digite o nome da carta."}
        if not lojas:
            return {"erro": "Marque ao menos uma loja."}
        if not HAS_SCRAPING:
            return {"erro": "sem_bibliotecas"}
        nome, codigos = edicao.separar(carta)
        ed = edicao.para_pagina(codigos)
        if ed:
            carta = f"{nome} ({ed['texto']})"  # como a página mostra e guarda no histórico
        try:
            limite = max(0, min(MAX_AUTO_LIMIT, int(limite)))
        except (TypeError, ValueError):
            limite = DEFAULT_AUTO_LIMIT

        with self._lock:
            sid, ctl = self._nova_busca(carta, AUTO_TOTAL_CAP)

        caixa_nomes = {"names": None}
        nomes_prontos = threading.Event()

        def postar(tipo, dados):
            if tipo == "offers":
                loja_url, item_url, ofs = dados
                with self._lock:
                    res = self._resultados.get(loja_url) if sid == self._sid else None
                    if res:
                        for it in res.items:
                            if it.url == item_url:
                                it.offers = ofs
                dados = (loja_url, item_url, serializar.ofertas(ofs))
            elif tipo == "autostop":
                with self._lock:
                    if sid == self._sid:
                        self._bloqueio_em = time.monotonic()  # conta a pausa a partir daqui
                dados = {"loja": dados, "pausa": BLOCK_COOLDOWN}
            self._enviar(tipo, sid, dados)

        with self._lock:
            if sid == self._sid:
                self._postar = postar  # o botão "Carregar todos os preços" usa o mesmo caminho

        def nomes_job():
            nomes, ok = resolve_names(nome)
            caixa_nomes["names"] = nomes
            nomes_prontos.set()
            self._publicar_nomes(sid, nomes, ok)

        def verificando(loja):
            # a loja que a lista longa mandou pela janela não pediu nada: segue como "Buscando…"
            if rede.pediu_verificacao(loja):
                self._enviar("verificando", sid, loja["url"])

        def loja_job(loja):
            janela_do_navegador.cancelar_se(lambda: sid != self._sid)  # outra busca larga a página desta
            try:
                buscar_na_loja(loja)
            finally:
                janela_do_navegador.cancelar_se(None)

        def buscar_na_loja(loja):
            rede.ao_usar_navegador(lambda: verificando(loja))
            try:
                res = safe_search(loja, nome)
                if res.status == "none" and frente(nome) and not ctl.stop.is_set():
                    # carta de duas faces: a loja escreve só a frente; tenta com ela, depois da pausa de sempre
                    time.sleep(random.uniform(0.8, 1.2))
                    res = safe_search(loja, frente(nome))
            finally:
                rede.ao_usar_navegador(None)
            with self._lock:
                if sid != self._sid:
                    return
                self._resultados[loja["url"]] = res
                nomes = self._nomes
            self._enviar("result", sid, serializar.resultado(res, nomes, nome))
            if limite > 0 and res.status == "found":
                try:
                    auto_details(res, limite, ctl, exato, caixa_nomes, nomes_prontos, postar)
                except Exception:  # noqa: BLE001 - detalhes são um extra; nunca derrubam a busca
                    pass

        def trabalho():
            with ThreadPoolExecutor(max_workers=max(6, len(lojas))) as ex:
                for loja in lojas:
                    ex.submit(loja_job, loja)

        if exato:
            threading.Thread(target=nomes_job, daemon=True).start()
        else:
            nomes_prontos.set()
        threading.Thread(target=trabalho, daemon=True).start()
        return {"sid": sid, "carta": carta, "edicao": ed, "liga": liga_da_busca(nome),
                "lojas": [{**self._loja_da_busca(s), "url_busca": build_search_url(s["url"], nome)} for s in lojas]}

    # ---- busca de uma lista inteira ------------------------------------------------------
    def ler_lista(self, texto):
        """Lê a lista colada (sem buscar nada). Devolve {cartas: [{qtd, nome, basico, edicoes, edicao}], ignoradas}.
        A carta cujo nome não está na base de nomes ganha "parecidos" ("Você quis dizer", sem consulta).
        edicao: a edição pedida na linha, para a página (edicao.para_pagina), ou None."""
        lida = lista.ler_lista(texto if isinstance(texto, str) else "")
        for c in lida["cartas"]:
            c["edicao"] = edicao.para_pagina(c["edicoes"])
            parecidos = nomes.BASE.quis_dizer(c["nome"])
            if parecidos:
                c["parecidos"] = parecidos
        return lida

    def trocar_na_lista(self, texto, nome, novo):
        """Texto da lista com o nome de uma carta trocado pela sugestão escolhida no "Você quis dizer"."""
        if not all(isinstance(x, str) for x in (texto, nome, novo)) or not clean_card_name(novo):
            return texto
        return lista.trocar_nome(texto, nome, clean_card_name(novo))

    def buscar_lista(self, cartas):
        """Começa a busca da lista nas lojas marcadas. cartas: [{qtd, nome, edicoes}] (já sem as que a
        pessoa tirou). Devolve {sid, cartas, lojas} ou {erro}; cada carta volta com "edicao" (a edição
        pedida, para a página separar as ofertas; a busca na loja é só pelo nome). A busca só começa quando a página chama
        comecar_lista(sid), depois de guardar a lista: assim nenhum resultado chega antes da hora.
        Os resultados chegam carta por carta, por loja."""
        vistas, limpas = set(), []
        for c in cartas or []:
            try:
                nome, qtd = clean_card_name(str(c.get("nome") or "")), int(c.get("qtd") or 1)
                codigos = edicao.limpar_codigos(c.get("edicoes"))
            except (AttributeError, TypeError, ValueError):
                continue
            if nome and norm(nome) not in vistas:
                vistas.add(norm(nome))
                limpas.append({"qtd": max(1, min(999, qtd)), "nome": nome, "liga": liga_card_url(nome),
                               "edicoes": codigos, "edicao": edicao.para_pagina(codigos)})
        lojas = self._marcadas()
        if not limpas:
            return {"erro": "A lista não tem nenhuma carta para buscar."}
        if len(limpas) > LISTA_MAX_CARTAS:
            return {"erro": f"A lista tem {len(limpas)} cartas diferentes; o máximo é {LISTA_MAX_CARTAS}."}
        if not lojas:
            return {"erro": "Marque ao menos uma loja."}
        if not HAS_SCRAPING:
            return {"erro": "sem_bibliotecas"}

        with self._lock:
            sid, ctl = self._nova_busca("", 0)  # orçamento 0: só o freio; nova busca ou Cancelar param a lista

        compradas = [frozenset()]  # a página troca pela adiar_compradas; cada loja lê antes de cada carta
        nomes_cartas = [c["nome"] for c in limpas]
        nomes = lista.Nomes(nomes_cartas, lambda c: resolve_names(c, urgente=False), ctl.stop)  # sem pressa

        def postar_de(loja):
            def postar(tipo, dados):
                if ctl.stop.is_set():
                    return
                if tipo == "lista":
                    i = dados["i"]
                    dados = {"i": i, "res": serializar.resultado(dados["res"], nomes.de(i), nomes_cartas[i])}
                self._enviar(tipo, sid, {**dados, "loja": loja["url"]})
            return postar

        def loja_job(loja, indices):
            postar = postar_de(loja)
            avisou = []

            def verificando():  # a loja pediu a verificação: a página marca a loja com 🛡 (uma vez)
                # a loja mandada pelo navegador desde o começo (lista longa) não pediu nada: o 🛡 e a
                # explicação da janela só vêm quando a verificação aparece (mostrou_verificacao)
                if not avisou and rede.pediu_verificacao(loja):
                    avisou.append(1)
                    postar("listaverifica", {})

            def mostrou_verificacao():  # a janela apareceu com a verificação: a página explica (cada vez)
                avisou.append(1)
                postar("listaverifica", {})

            rede.ao_usar_navegador(verificando)
            janela_do_navegador.ao_mostrar_verificacao(mostrou_verificacao)
            janela_do_navegador.cancelar_se(ctl.stop.is_set)
            try:
                with self._lock:
                    freio = self._freios.setdefault(loja["url"], lista.Freio())
                freio.nova_lista()
                medida = lista.Medida(loja, self._registro_lista, freio.agora, freio.ultimo)
                lista.buscar_na_loja(loja, nomes_cartas, nomes, ctl.stop, postar, freio=freio, indices=indices,
                                     medida=medida, adiadas=lambda: compradas[0])
            except Exception as e:  # noqa: BLE001 - uma loja com erro não derruba as outras
                postar("listadesiste", {"de": -1, "msg": f"{type(e).__name__}: {e}"[:120]})
            finally:
                rede.ao_usar_navegador(None)
                janela_do_navegador.ao_mostrar_verificacao(None)
                janela_do_navegador.cancelar_se(None)

        def comecar(buscar):
            # buscar: {url da loja: [posições das cartas a buscar]}; loja que não aparece busca todas
            por_loja = {}
            for loja in lojas:
                pedidas = buscar.get(loja["url"]) if isinstance(buscar, dict) else None
                por_loja[loja["url"]] = None if pedidas is None else sorted(
                    {i for i in pedidas if isinstance(i, int) and 0 <= i < len(nomes_cartas)})
            if any(v is None for v in por_loja.values()):
                precisa = None
            else:
                precisa = {i for v in por_loja.values() for i in v}
            quantas = ", ".join(f"{s['name']} {len(nomes_cartas) if por_loja[s['url']] is None else len(por_loja[s['url']])}"
                                for s in lojas)
            self._registro_lista(f"--- Lista de {len(nomes_cartas)} cartas; a buscar em cada loja: {quantas}. "
                                 f"Pausa entre pedidos: {lista.faixa_pausa(lista.LISTA_PAUSA, None)}, "
                                 f"mais lenta a cada bloqueio")
            threading.Thread(target=nomes.trabalhar, args=(precisa,), daemon=True).start()
            for loja in lojas:
                threading.Thread(target=loja_job, args=(loja, por_loja[loja["url"]]), daemon=True).start()

        with self._lock:
            self._comecar = (sid, comecar)
            self._compradas = (sid, compradas)
        return {"sid": sid, "cartas": limpas,
                "lojas": [self._loja_da_busca(s) for s in lojas]}

    def comecar_lista(self, sid, buscar=None):
        """A página já guardou a lista preparada por buscar_lista: começa a busca (uma vez só).

        buscar: {url da loja: [posições das cartas]} quando a pessoa editou a lista e parte dela já
        foi buscada há pouco (a página reaproveita esses resultados); None = buscar tudo."""
        with self._lock:
            pronta, self._comecar = self._comecar, None
            if not pronta or pronta[0] != sid or sid != self._sid:
                return False
        pronta[1](buscar)
        return True

    def adiar_compradas(self, sid, posicoes):
        """A pessoa marcou (ou desmarcou) cartas como compradas (✓) com a lista ainda buscando: cada loja
        deixa essas cartas para o fim e busca primeiro as outras. posicoes: todas as marcadas agora."""
        with self._lock:
            atual = self._compradas
        if not atual or atual[0] != sid or sid != self._sid or not isinstance(posicoes, list):
            return False
        atual[1][0] = frozenset(i for i in posicoes if isinstance(i, int) and not isinstance(i, bool))
        return True

    def carregar_loja(self, loja_url, item_urls):
        """Botão "Carregar todos os preços" de uma loja: lê as páginas dos itens pedidos, uma por vez,
        no mesmo ritmo e com o mesmo freio dos detalhes automáticos (até AUTO_TOTAL_CAP por clique).

        Os resultados chegam como os automáticos (autostart, offers, autostep, autoend, autostop).
        Devolve {total, restantes} ou {erro}.
        """
        with self._lock:
            res = self._resultados.get(loja_url) if self._sid == self._sid_busca else None
            ctl, postar = self._ctl, self._postar
            if res is None or ctl is None or postar is None:
                return {"erro": "Faça a busca de novo para carregar os preços."}
            if ctl.stop.is_set():
                # parado por bloqueio: depois da pausa, a pessoa pode tentar de novo (com um orçamento novo)
                if self._bloqueio_em is None:
                    return {"erro": "Faça a busca de novo para carregar os preços."}
                falta = self._falta_pausa()
                if falta:
                    return {"erro": f"Uma loja limitou as requisições. Tente novamente em {falta} s.",
                            "espera": falta}
                self._ctl = ctl = AutoCtl(AUTO_TOTAL_CAP)  # nova busca ou cancelar param este também
                self._bloqueio_em = None
            if loja_url in self._carregando:
                return {"total": 0, "restantes": 0}
            pedidos = set(item_urls or [])
            # só itens desta busca e desta loja, ainda sem edições, na ordem da lista (menor preço primeiro)
            faltam = [it for it in res.items if it.url in pedidos and it.offers is None]
            todo = faltam[:AUTO_TOTAL_CAP]
            if not todo:
                return {"total": 0, "restantes": 0}
            self._carregando.add(loja_url)
            carregando = self._carregando
            sid = self._sid

        lote = AutoCtl(AUTO_TOTAL_CAP, stop=ctl.stop)  # nova busca ou bloqueio param este lote também

        def trabalho():
            janela_do_navegador.cancelar_se(lambda: sid != self._sid)
            try:
                load_items(res.store, todo, lote, postar)
            except Exception:  # noqa: BLE001 - um extra; nunca derruba o programa
                pass
            finally:
                with self._lock:
                    carregando.discard(loja_url)

        threading.Thread(target=trabalho, daemon=True).start()
        return {"total": len(todo), "restantes": len(faltam) - len(todo)}

    def _publicar_nomes(self, sid, nomes, ok):
        """Guarda os nomes exatos e manda para a página quais itens de cada loja batem com eles."""
        with self._lock:
            if sid != self._sid:
                return None
            self._nomes = nomes
            marcas = {url: [serializar.item(i, nomes)["exato"] for i in res.items]
                      for url, res in self._resultados.items()}
        dados = {"nomes": sorted(nomes), "ok": ok, "marcas": marcas}
        self._enviar("names", sid, dados)
        return dados

    def nomes_exatos(self, carta, lojas):
        """A pessoa marcou "Apenas nome exato" depois da busca (ou numa busca do histórico).
        lojas: {url da loja: [nomes dos itens]}. Devolve {nomes, ok, marcas: {url: [bate?]}}."""
        nomes, ok = resolve_names(edicao.separar(carta)[0] if isinstance(carta, str) else "")
        with self._lock:
            if isinstance(carta, str) and norm(carta) == norm(self._carta):
                self._nomes = nomes  # resultados que ainda chegarem desta busca já vêm marcados
        marcas = {url: [matches_exact(n, nomes) for n in itens] for url, itens in (lojas or {}).items()}
        return {"nomes": sorted(nomes), "ok": ok, "marcas": marcas}

    def arte(self, nome, edicao="", codigo=""):
        """Imagem da carta para mostrar ao passar o mouse (Scryfall). Devolve {url} ("" se não houver)."""
        if not HAS_SCRAPING:
            return {"url": ""}
        return {"url": card_art(nome, edicao, codigo)}

    def arte_falhou(self, nome, edicao="", codigo=""):
        """A imagem que veio do Scryfall não abriu: esquece o endereço guardado."""
        if HAS_SCRAPING:
            forget_art(nome, edicao, codigo)

    # ---- detalhes de um produto (sob demanda) ---------------------------------------
    def detalhes(self, loja_url, item_url):
        """Lê a página de um produto ("Ver edições e preços"). Devolve {status, ofertas, msg}.

        Segue a mesma pausa do "Carregar todos os preços": durante ela devolve status "espera" (com os
        segundos que faltam), e um bloqueio aqui também começa a pausa (status "blocked", com "pausa").
        """
        with self._lock:
            falta = self._falta_pausa()
        if falta:
            return {"status": "espera", "espera": falta, "msg": "", "ofertas": []}
        loja = next((s for s in self._lojas if s["url"] == loja_url), None) or {"name": "", "url": loja_url}
        data = fetch_product(loja, item_url)
        resposta = {"status": data.get("status"), "msg": data.get("msg", ""),
                    "ofertas": serializar.ofertas(data.get("offers") or [])}
        with self._lock:
            res = self._resultados.get(loja_url)
            if res and data.get("status") == "ok":
                for it in res.items:
                    if it.url == item_url:
                        it.offers = data["offers"]
            if data.get("status") == "blocked":  # a loja limitou: pausa tudo, como nos automáticos
                if self._ctl:
                    self._ctl.stop.set()
                self._bloqueio_em = time.monotonic()
                resposta["pausa"] = BLOCK_COOLDOWN
        return resposta

    def _falta_pausa(self):
        """Segundos que faltam da pausa depois de um bloqueio (0 = liberado). Chamar com o _lock."""
        if self._bloqueio_em is None:
            return 0
        falta = BLOCK_COOLDOWN - (time.monotonic() - self._bloqueio_em)
        return int(falta) + 1 if falta > 0 else 0
