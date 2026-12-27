"""Busca de uma lista inteira de cartas: leitura da lista colada e a busca, carta por carta, em cada loja.

Ritmo próprio, mais lento que o da busca de uma carta (ver config.LISTA_*): em cada loja, uma requisição
por vez, com pausa entre elas; as lojas andam ao mesmo tempo (são sites diferentes). Por carta: uma busca
(só a primeira página) e, para os itens com o nome exato, a página do produto (onde preço e unidades estão
em texto), no máximo LISTA_ITENS_POR_CARTA. Se uma loja der sinal de bloqueio, só ela para (Freio):
espera (LISTA_RETOMAR), tenta sozinha de novo e passa a ir mais devagar; depois da última espera,
desiste e as cartas que faltavam nela ficam como "não verificada". As outras lojas continuam.
Cada pedido, bloqueio e pausa fica anotado em debug/lista.txt (Medida), para medir o ritmo com números.
"""

import math
import random
import re
import threading
import time

from buscador import edicao, rede
from buscador.config import (
    LISTA_FATOR_NAVEGADOR,
    LISTA_NAVEGADOR_A_PARTIR,
    LISTA_ESPERA_PEDIDO,
    LISTA_ESQUECER,
    LISTA_ITENS_POR_CARTA,
    LISTA_PAGINAS_POR_CARTA,
    LISTA_PAUSA,
    LISTA_PAUSA_MAX,
    LISTA_PAUSA_PASSO,
    LISTA_RETOMAR,
)
from buscador.rede import fetch_product, safe_search
from buscador.scryfall import matches_exact
from buscador.texto import clean_card_name, frente, is_art_card, norm

# ---- leitura da lista ----------------------------------------------------------------------------

# títulos de seção das listas exportadas (Arena, MTGO, Moxfield, LigaMagic...): não são cartas
SECAO_RE = re.compile(
    r"^(deck|main ?deck|main ?board|mainboard|sideboard|side ?board|side|commander|commanders|comandante|"
    r"companion|companheiro|maybeboard|maybe|considering|tokens?|lands?|terrenos?|"
    r"criaturas?|creatures?|instants?|m[aá]gicas? instant[aâ]neas?|sorceries|sorcery|feiti[cç]os?|"
    r"artifacts?|artefatos?|enchantments?|encantamentos?|planeswalkers?|batalhas?|battles?|outros?|others?)"
    r"\s*:?\s*(\(\d+\))?\s*:?$", re.I)
QTD_RE = re.compile(r"^(\d{1,3})\s*[xX]?\s+(.+)$|^(\d{1,3})[xX](\S.*)$")
QTD_FIM_RE = re.compile(r"^(.+?)\s+[xX]?(\d{1,3})[xX]?$")  # "Lightning Bolt x4"

BASICOS = {norm(n) for n in (
    "Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes",
    "Snow-Covered Plains", "Snow-Covered Island", "Snow-Covered Swamp", "Snow-Covered Mountain",
    "Snow-Covered Forest", "Snow-Covered Wastes",
    "Planície", "Ilha", "Pântano", "Montanha", "Floresta", "Ermos",
)}


def _sem_marcas(nome):
    """Tira as marcações das listas exportadas (categoria, foil, etiquetas); a edição fica."""
    nome = re.sub(r"\^[^^]*\^", " ", nome)                 # Archidekt: ^Have,#37d67a^
    nome = re.sub(r"\[[^\]]*\]", " ", nome)                # [C21], [Ramp]
    nome = re.sub(r"\*[A-Za-z]{1,6}\*", " ", nome)         # *F*, *E*, *CMDR*
    nome = re.sub(r"\s#\S*", " ", nome)                    # #123, #!Commander
    return clean_card_name(nome)


def edicoes_da_linha(linha):
    """Códigos das edições pedidas na linha: "1 Sol Ring (CMM) 410 *F*" -> ["cmm"]."""
    linha = re.sub(r"\s+-\s*(foil|etched|non-?foil)\s*$", "", _sem_marcas(clean_card_name(linha or "")), flags=re.I)
    return edicao.da_linha(linha)


def limpar_linha(nome):
    """Tira da linha o que não é o nome da carta: edição, número de coleção, foil e marcações."""
    nome = _sem_marcas(nome)
    # (CMM) 410 / (cmm) / (PLST) LRW-256 / (SLD) 123★ no fim
    prev = None
    while prev != nome:
        prev = nome
        nome = re.sub(r"\s*\([A-Za-z0-9]{2,6}\)(\s+[\w★†-]+)?\s*$", "", nome).strip()
    nome = re.sub(r"\s+-\s*(foil|etched|non-?foil)\s*$", "", nome, flags=re.I)
    return nome.strip(" -–;,")


def ler_linha(linha):
    """(quantidade, nome) de uma linha; None se a linha não for uma carta (título, comentário, vazia)."""
    linha = clean_card_name(linha)
    if not linha or linha.startswith(("//", "#")):
        return None
    linha = re.sub(r"^SB:\s*", "", linha, flags=re.I)  # MTGO antigo: "SB: 2 Counterspell"
    if SECAO_RE.match(linha):
        return None
    qtd = 1
    m = QTD_RE.match(linha)
    if m:
        qtd, linha = int(m.group(1) or m.group(3)), (m.group(2) or m.group(4))
    else:
        m = QTD_FIM_RE.match(linha)
        if m and re.search(r"[xX]", linha[len(m.group(1)):]):  # só aceita "Nome x4" / "Nome 4x"
            qtd, linha = int(m.group(2)), m.group(1)
    nome = limpar_linha(linha)
    # sem nenhuma letra (ou só "4x"): não é carta
    if not re.search(r"[^\W\d_]", nome) or re.fullmatch(r"\d+\s*[xX]", nome) or qtd <= 0:
        return None
    return qtd, nome


def ler_lista(texto):
    """Lê a lista colada. Devolve {"cartas": [{qtd, nome, basico, edicoes}], "ignoradas": [linhas]}.

    A mesma carta em várias linhas (deck e sideboard) soma; a ordem é a da primeira vez que aparece.
    edicoes: códigos das edições pedidas nas linhas da carta ("1 Sol Ring (CMM) 410"), sem repetir.
    "ignoradas" são as linhas com texto que não viraram carta, exceto títulos de seção conhecidos.
    """
    cartas, por_nome, ignoradas = [], {}, []
    for linha in (texto or "").splitlines():
        lida = ler_linha(linha)
        if lida is None:
            limpa = clean_card_name(linha)
            if limpa and not limpa.startswith(("//", "#")) and not SECAO_RE.match(re.sub(r"^SB:\s*", "", limpa, flags=re.I)):
                ignoradas.append(limpa)
            continue
        qtd, nome = lida
        k = norm(nome)
        if k in por_nome:
            por_nome[k]["qtd"] += qtd
        else:
            por_nome[k] = {"qtd": qtd, "nome": nome, "basico": k in BASICOS, "edicoes": []}
            cartas.append(por_nome[k])
        eds = por_nome[k]["edicoes"]
        eds += [c for c in edicoes_da_linha(linha) if c not in eds]
        del eds[edicao.MAX_EDICOES:]
    return {"cartas": cartas, "ignoradas": ignoradas}


def trocar_nome(texto, nome, novo):
    """Troca, no texto colado, o nome de uma carta por outro em todas as linhas dela ("Você quis dizer").
    A quantidade e o resto da linha (edição, número) ficam como estavam."""
    alvo, linhas = norm(nome or ""), (texto or "").split("\n")
    for k, linha in enumerate(linhas):
        lida = ler_linha(linha)
        if lida is None or norm(lida[1]) != alvo:
            continue
        qtd, lido = lida
        i = linha.find(lido)
        linhas[k] = linha[:i] + novo + linha[i + len(lido):] if i >= 0 else f"{qtd} {novo}"
    return "\n".join(linhas)


def segundos_estimados(n_cartas):
    """Tempo aproximado da busca: as lojas andam juntas; em cada uma, LISTA_PAGINAS_POR_CARTA páginas por
    carta, cada uma depois da pausa média (1,25 x LISTA_PAUSA)."""
    return round(n_cartas * LISTA_PAGINAS_POR_CARTA * LISTA_PAUSA * 1.25)


# ---- busca ---------------------------------------------------------------------------------------

class Nomes:
    """Nomes aceitos de cada carta da lista (Scryfall), resolvidos uma vez, na ordem da lista,
    enquanto as lojas buscam. As lojas esperam o nome da carta que vão conferir."""

    def __init__(self, cartas, resolver, parar):
        self._cartas = cartas
        self._resolver = resolver
        self._parar = parar
        self._nomes = [None] * len(cartas)
        self._prontos = [threading.Event() for _ in cartas]

    def trabalhar(self, precisa=None):
        """precisa: índices das cartas que alguma loja vai buscar (None = todas); as outras ficam
        com o nome digitado, sem consultar o Scryfall."""
        for i, carta in enumerate(self._cartas):
            if self._parar.is_set():
                break
            if precisa is not None and i not in precisa:
                self._nomes[i] = {norm(carta)}
                self._prontos[i].set()
                continue
            try:
                nomes, _ok = self._resolver(carta)
            except Exception:  # noqa: BLE001 - sem Scryfall, vale o nome digitado
                nomes = {norm(carta)}
            self._nomes[i] = nomes
            self._prontos[i].set()
        for e in self._prontos:  # parou: ninguém fica esperando
            e.set()

    def de(self, i):
        self._prontos[i].wait(timeout=30)
        return self._nomes[i] or {norm(self._cartas[i])}


def esperar(segundos, parar, dormir=None):
    """Espera em pedacinhos, para parar logo quando a pessoa cancela. False se parou."""
    dormir = dormir or time.sleep
    falta = segundos
    while falta > 0:
        if parar.is_set():
            return False
        passo = min(0.25, falta)
        dormir(passo)
        falta -= passo
    return not parar.is_set()


class Freio:
    """Pausa e ritmo de UMA loja na busca da lista (cada loja tem o seu: o teste real mostrou que a
    proteção barra uma loja enquanto as outras seguem respondendo).

    Cada bloqueio novo usa a próxima espera de `retomar` e deixa a loja mais lenta dali em diante
    (`ritmo` sobe LISTA_PAUSA_PASSO, até LISTA_PAUSA_MAX): ela se ajusta ao limite da loja. Uma carta
    lida com sucesso depois da pausa volta as esperas para a primeira. Depois da última espera, desiste.
    agora: relógio em segundos (trocado nos testes).
    """

    def __init__(self, retomar=None, agora=None):
        self.retomar = tuple(LISTA_RETOMAR if retomar is None else retomar)
        self.agora = agora or time.monotonic
        self._lock = threading.Lock()
        self.ate = 0.0
        self.tentativa = 0
        self.desistiu = False
        self.verificacao = False  # o último bloqueio foi a verificação do site (ninguém confirmou)
        self.ritmo = LISTA_PAUSA  # pausa mínima entre requisições desta loja (sorteada até 1,5x)
        self.ultimo = None  # quando saiu (ou voltou) o último pedido a esta loja, também numa lista anterior
        self.pedindo = False  # um pedido a esta loja espera resposta (pode ser de uma lista cancelada)

    def saiu(self):
        """Logo antes de um pedido à loja."""
        self.ultimo = self.agora()
        self.pedindo = True

    def voltou(self):
        """Quando a resposta do pedido chega: a pausa até o próximo conta daqui."""
        self.ultimo = self.agora()
        self.pedindo = False

    def nova_lista(self):
        """A mesma loja numa lista nova (a pessoa cancelou, editou ou buscou outra lista): continuam o último
        pedido, a pausa em andamento e o ritmo; a desistência e as tentativas zeram (as tentativas só se a pausa
        já acabou). Sem pedido há mais de LISTA_ESQUECER, o ritmo volta ao normal."""
        with self._lock:
            agora = self.agora()
            if self.desistiu or self.ate <= agora:
                self.tentativa = 0
            self.desistiu = False
            self.verificacao = False
            if self.ultimo is None or agora - self.ultimo > LISTA_ESQUECER:
                self.ritmo = LISTA_PAUSA

    def falta(self):
        """Segundos que faltam da pausa (sobra de arredondamento, menos de 0,01 s, conta como zero)."""
        with self._lock:
            falta = self.ate - self.agora()
            return falta if falta > 0.01 else 0.0

    def bloqueou(self):
        with self._lock:
            agora = self.agora()
            if self.ate - agora > 0.01 or self.desistiu:  # já em pausa
                return
            if self.tentativa >= len(self.retomar):
                self.desistiu = True
                return
            self.ate = agora + self.retomar[self.tentativa]
            self.tentativa += 1
            self.ritmo = min(LISTA_PAUSA_MAX, self.ritmo + LISTA_PAUSA_PASSO)

    def deu_certo(self):
        with self._lock:
            if self.ate <= self.agora():
                self.tentativa = 0


# ---- registro da lista (debug/lista.txt) ---------------------------------------------------------

def _s(segundos):
    """3.25 -> "3,2 s"; 60 -> "1 min"; 75 -> "1 min 15 s"."""
    if segundos >= 60:
        minutos, resto = divmod(round(segundos), 60)
        return f"{minutos} min {resto} s" if resto else f"{minutos} min"
    return f"{segundos:.1f}".replace(".", ",") + " s"


def _vezes(n, palavra):
    return f"{n} {palavra}" + ("" if n == 1 else "s")


def faixa_pausa(ritmo, loja):
    """A pausa entre pedidos que a loja está usando: "6,0 a 9,0 s" (vezes LISTA_FATOR_NAVEGADOR pelo navegador)."""
    if loja and rede.pelo_navegador(loja):
        ritmo *= LISTA_FATOR_NAVEGADOR
    return f"{_s(ritmo)[:-2]} a {_s(ritmo * 1.5)}"


def _barrada(msg, http):
    partes = ([f"HTTP {http}"] if http else []) + (["verificação do site"] if msg == "verificacao" else [])
    return "BARRADA" + (f" ({', '.join(partes)})" if partes else "")


def situacao_produto(data):
    status = data.get("status")
    if status == "ok":
        n = len(data.get("offers") or [])
        return f"{n} {'oferta' if n == 1 else 'ofertas'}"
    if status == "blocked":
        return _barrada("", data.get("http", 0))
    if status == "empty":
        return "sem estoque"
    return f"erro ({data.get('msg', '')})"


def situacao_busca(res):
    if res.status == "blocked":
        return _barrada(res.msg, getattr(res, "http", 0))
    if res.status == "error":
        return f"erro ({res.msg})"
    return {"none": "não tem", "soldout": "esgotada", "unknown": "não deu para ler"}.get(res.status, res.status)


class Medida:
    """Mede o ritmo de UMA loja na busca da lista e anota no registro (debug/lista.txt): cada pedido
    (quanto tempo depois do anterior, quanto a loja levou para responder e o que voltou), cada bloqueio
    (depois de quantos pedidos seguidos, a pausa e o ritmo novo) e um resumo no fim. Serve para decidir o
    ritmo da lista com números; não muda nada no ritmo.
    anotar: quem grava a linha (Registro); agora: relógio em segundos (trocado nos testes)."""

    def __init__(self, loja, anotar=None, agora=None, anterior=None):
        """anterior: quando saiu o último pedido a esta loja numa lista anterior (Freio.ultimo)."""
        self.loja = loja
        self.nome = loja.get("name") or loja.get("url", "")
        self.anotar = anotar or (lambda texto: None)
        self.agora = agora or time.monotonic
        self.inicio = self.desde = self.agora()
        self.pedidos = self.seguidos = self.bloqueios = 0
        self._saiu = self._primeiro = None
        self._anterior = anterior

    def _linha(self, texto):
        self.anotar(f"[{self.nome}] {texto}")

    def saiu(self):
        """Logo antes de um pedido (depois da pausa)."""
        self._saiu = self.agora()

    def pedido(self, texto, guardada=False):
        """Depois da resposta. guardada: a página veio do cache, sem pedido à loja."""
        if guardada:
            self._linha(f"{texto} (guardada, sem pedido)")
            return
        agora = self.agora()
        saiu = self._saiu if self._saiu is not None else agora
        self.pedidos += 1
        self.seguidos += 1
        partes = [f"{self.pedidos}º pedido"]
        if self._anterior is not None:
            da = " da lista anterior" if self._primeiro is None else ""
            partes.append(f"{_s(saiu - self._anterior)} depois do anterior{da}")
        if rede.pelo_navegador(self.loja):
            partes.append("pelo navegador")
        if self._primeiro is None:
            self._primeiro = saiu
        self._anterior = saiu
        self._linha(f"{', '.join(partes)}: {texto} (resposta em {_s(agora - saiu)})")

    def bloqueio(self, freio):
        """Depois de freio.bloqueou()."""
        self.bloqueios += 1
        antes = f"depois de {_vezes(self.seguidos, 'pedido')} em {_s(self.agora() - self.desde)}"
        if freio.desistiu:
            self._linha(f"barrada de novo {antes}, depois da última espera: desiste")
        else:
            self._linha(f"barrada {antes}: pausa de {_s(freio.falta())} ({freio.tentativa}ª espera de "
                        f"{len(freio.retomar)}); pausa entre pedidos agora {faixa_pausa(freio.ritmo, self.loja)}")
        self.seguidos = 0

    def retoma(self):
        self.desde = self.agora()
        self._linha("acabou a pausa: tentando de novo")

    def fim(self, como, freio):
        partes = [f"{_vezes(self.pedidos, 'pedido')} em {_s(self.agora() - self.inicio)}"]
        if self.pedidos > 1:
            partes.append(f"média de {_s((self._anterior - self._primeiro) / (self.pedidos - 1))} entre pedidos")
        partes.append(_vezes(self.bloqueios, "bloqueio"))
        partes.append(f"pausa entre pedidos no fim {faixa_pausa(freio.ritmo, self.loja)}")
        self._linha(f"{como}: {', '.join(partes)}")


CANCELOU, FREIO = "cancelou", "freio"


def uma_carta(loja, carta, nomes, pausar, medida=None):
    """Busca UMA carta numa loja. Devolve (StoreResult com só os itens de nome exato, bloqueou?).

    pausar(): a pausa antes de cada requisição; devolve True para seguir, CANCELOU (a pessoa cancelou:
    devolve (None, False)) ou FREIO (a loja está em pausa: devolve (None, True), para esperar e repetir).
    medida: anota cada pedido no registro da lista (Medida).
    """
    medida = medida or Medida(loja)

    def seguir():
        r = pausar()
        return r is True, (None, r == FREIO)

    ok, parar = seguir()
    if not ok:
        return parar
    res = safe_search(loja, carta, 1)
    if res.status == "none" and frente(carta):
        # carta de duas faces: a loja escreve só a frente; tenta de novo com ela (com a pausa de sempre)
        medida.pedido(f'busca "{carta}": {situacao_busca(res)}; tenta só a frente')
        ok, parar = seguir()
        if not ok:
            return parar
        carta = frente(carta)
        res = safe_search(loja, carta, 1)
    if res.status != "found":
        medida.pedido(f'busca "{carta}": {situacao_busca(res)}')
        return res, res.status == "blocked"
    total = len(res.items)
    res.items = [i for i in res.items if not is_art_card(i.name) and matches_exact(i.name, nomes)]
    medida.pedido(f'busca "{carta}": achou {total}, {len(res.items)} com o nome exato')
    if not res.items:
        res.status = "none"
        return res, False
    for it in [i for i in res.items if i.offers is None][:LISTA_ITENS_POR_CARTA]:
        ok, parar = seguir()
        if not ok:
            return parar
        guardada = rede.produto_guardado(it.url)
        data = fetch_product(loja, it.url)
        medida.pedido(f'produto "{it.name}": {situacao_produto(data)}', guardada=guardada)
        if data["status"] == "blocked":
            return res, True
        if data["status"] in ("ok", "empty"):
            it.offers = data["offers"]
    return res, False


def _pausa(ritmo, loja):
    """Pausa sorteada antes da próxima requisição; mais longa se a loja vai pelo navegador do programa."""
    if rede.pelo_navegador(loja):
        ritmo *= LISTA_FATOR_NAVEGADOR
    return random.uniform(ritmo, ritmo * 1.5)


def buscar_na_loja(loja, cartas, nomes, parar, postar, dormir=None, freio=None, indices=None, medida=None,
                   adiadas=None):
    """Busca a lista inteira numa loja, carta por carta.

    freio: a pausa e o ritmo desta loja (Freio). medida: o registro desta loja (Medida).
    indices: as cartas (posições em `cartas`) que esta loja ainda precisa buscar (None = todas). Ao
    editar a lista, as que já foram buscadas há pouco ficam de fora.
    adiadas: função que dá as posições das cartas que a pessoa marcou como compradas (✓) enquanto a
    lista roda; elas vão para o fim da fila (as outras vêm primeiro) e voltam ao lugar se desmarcadas.
    postar(tipo, dados): "lista" (resultado de uma carta: {"i", "res"}), "listapausa" ({"segundos",
    "tentativa"}), "listaretoma", "listadesiste" ({"de": índice da primeira carta não verificada, "verificacao": parou na verificação do site}) e
    "listafim".
    """
    freio = freio or Freio()
    medida = medida or Medida(loja, agora=freio.agora, anterior=freio.ultimo)
    primeira = [True]
    pedindo = [False]  # esta busca tem um pedido à loja esperando resposta

    def voltou():
        if pedindo[0]:
            pedindo[0] = False
            freio.voltou()

    def pausar():
        voltou()  # pausar vem logo depois de cada pedido (menos o último, ver abaixo)
        if primeira[0]:
            # 1º pedido (ou o 1º depois de uma pausa longa): só espera o que falta da pausa normal desde o
            # último pedido a esta loja, que pode ter sido numa lista anterior. Se a lista anterior foi
            # cancelada com um pedido no meio (a verificação do site pode levar até ~60 s), espera a resposta.
            primeira[0] = False
            esperou = 0.0
            while freio.pedindo and esperou < LISTA_ESPERA_PEDIDO:
                if not esperar(0.5, parar, dormir):
                    return CANCELOU
                esperou += 0.5
            falta = 0 if freio.ultimo is None else _pausa(freio.ritmo, loja) - (freio.agora() - freio.ultimo)
            if falta > 0 and not esperar(falta, parar, dormir):
                return CANCELOU
        elif not esperar(_pausa(freio.ritmo, loja), parar, dormir):
            return CANCELOU
        if parar.is_set():
            return CANCELOU
        if freio.falta() > 0:
            return FREIO
        freio.saiu()
        pedindo[0] = True
        medida.saiu()
        return True

    fila = list(range(len(cartas)) if indices is None else indices)
    lugar = {j: n for n, j in enumerate(fila)}  # ordem da lista, para a carta desmarcada voltar ao lugar
    longa = len(fila) >= LISTA_NAVEGADOR_A_PARTIR
    if longa:
        # pelo pedido simples, a loja pediria a verificação depois de ~6 pedidos: vai pelo navegador desde já
        rede.ir_pelo_navegador(loja)
    k = 0
    como = "cancelada"
    try:
        while k < len(fila):
            fim = adiadas() if adiadas else ()
            fila[k:] = sorted(fila[k:], key=lambda j: (j in fim, lugar[j]))
            i = fila[k]
            if parar.is_set():
                return
            if freio.desistiu:
                como = f"desistiu ({len(fila) - k} de {len(fila)} cartas sem verificar)"
                postar("listadesiste", {"de": i, "verificacao": freio.verificacao})
                return
            falta = freio.falta()
            if falta > 0:
                postar("listapausa", {"segundos": math.ceil(falta), "tentativa": freio.tentativa})
                if not esperar(falta, parar, dormir):
                    return
                postar("listaretoma", {})
                medida.retoma()
                primeira[0] = True  # depois da espera longa, a próxima requisição sai sem pausa curta
                continue
            try:
                res, bloqueou = uma_carta(loja, cartas[i], nomes.de(i), pausar, medida)
            finally:
                voltou()
            if parar.is_set():  # cancelada com a página aberta: ela foi largada, e a loja não barrou nada
                return
            if bloqueou:
                if longa:
                    rede.ir_pelo_navegador(loja)  # o bloqueio tira a loja da janela; a lista longa continua nela
                if res is not None:
                    freio.verificacao = getattr(res, "msg", "") == "verificacao"
                    freio.bloqueou()
                    medida.bloqueio(freio)
                continue
            if res is None:
                return
            freio.deu_certo()
            postar("lista", {"i": i, "res": res})
            k += 1
        como = "terminou"
        postar("listafim", {})
    except Exception:
        como = "parou por um erro"
        raise
    finally:
        medida.fim(como, freio)
