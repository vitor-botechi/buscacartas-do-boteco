"""Requisições às lojas: busca, páginas seguintes, página do produto com cache curto e gravação em debug/."""

import os
import re
import threading
import time

try:
    import requests
except ImportError:  # sem a biblioteca a busca interna fica desligada (ver HAS_SCRAPING abaixo)
    requests = None

from buscador.armazenamento import host_key
from buscador.config import CACHE_TTL, HEADERS, LOJA_PAUSA, MAX_PAGES, PAGE_SIZE, TIMEOUT, app_dir
from buscador.lojas.ligamagic import (
    BLOCK_MARKERS,
    is_challenge,
    BeautifulSoup,
    NONE_PHRASES,
    build_search_url,
    parse_product_page,
    parse_results,
    product_from_page,
    theme_color,
    svg_colors,
    theme_logo,
)
from buscador.modelos import Item, StoreResult


# o app abre mesmo sem as bibliotecas; só a busca interna fica desativada
HAS_SCRAPING = requests is not None and BeautifulSoup is not None


def fetch_store_look(base):
    """Abre a página inicial de uma loja nova (uma requisição só, ao adicionar).

    Devolve (o site respondeu?, cor ou None, segunda cor ou None, endereço da logo ou ""). Sem as
    bibliotecas, não confere. Se a logo for SVG, as cores vêm dela (mais uma requisição, à imagem),
    como nas lojas padrão; senão, a cor do site.
    """
    if not HAS_SCRAPING:
        return True, None, None, ""
    try:
        r = requests.get(base + "/", headers=HEADERS, timeout=TIMEOUT)
    except requests.RequestException:
        return False, None, None, ""
    if r.status_code in (403, 429, 503):  # o site existe, mas barrou a leitura
        return True, None, None, ""
    if r.status_code != 200:
        return False, None, None, ""
    cor, logo = theme_color(r.text), theme_logo(r.text)
    cores = logo_colors(logo) if logo.lower().endswith(".svg") else []
    if cores:
        return True, cores[0], (cores[1] if len(cores) > 1 else None), logo
    return True, cor, None, logo


def logo_colors(url):
    """Cores de uma logo em SVG (texto); qualquer erro, nenhuma."""
    try:
        r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        return svg_colors(r.text[:200_000]) if r.status_code == 200 else []
    except requests.RequestException:
        return []


def save_debug(store, url, r):
    """Grava o HTML recebido em debug/ e imprime um resumo no console (para diagnóstico)."""
    try:
        folder = os.path.join(app_dir(), "debug")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"debug_{host_key(store['url'])}.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"<!-- {url} | HTTP {r.status_code} -->\n{r.text}")
        print(f"[{store['name']}] HTTP {r.status_code} | {len(r.text)} bytes | "
              f"links de produto: {r.text.count('view=ecom/item&')} | com refid: {r.text.count('refid=')}")
    except OSError:
        pass


def safe_search(store, card, max_pages=MAX_PAGES):
    """Qualquer erro inesperado vira um resultado 'error' em vez de travar a busca."""
    try:
        return search_store(store, card, max_pages)
    except Exception as e:  # noqa: BLE001
        url = build_search_url(store["url"], card)
        return StoreResult(store, url, "error", msg=f"{type(e).__name__}: {e}"[:120])


# ---- navegador do programa (web/navegador.py) ------------------------------------------------------
# Lojas que pediram a verificação do Cloudflare: os pedidos seguintes vão direto pelo navegador do programa
# (o pedido simples só repetiria a verificação). Se pela janela a loja recusar por excesso de pedidos, ou a
# página não carregar, a loja sai daqui e o próximo pedido volta a ser o simples (`_voltar_ao_simples`):
# antes ela ficava presa à janela até o programa fechar.
_navegador = None
_pelo_navegador = set()
_pediram = set()  # lojas que pediram a verificação num pedido simples (as outras foram mandadas antes)
_local = threading.local()


def usar_navegador(navegador, sempre=False):
    """Liga o navegador do programa para as lojas que pedem verificação (None desliga).
    sempre=True manda todas as lojas por ele (só para testar o caminho, sem precisar do bloqueio)."""
    global _navegador, _sempre
    _navegador, _sempre = navegador, sempre
    _pelo_navegador.clear()
    _pediram.clear()
    _pausa_ate.clear()


_sempre = False


def pelo_navegador(store):
    """A loja está sendo lida pelo navegador do programa (pediu a verificação nesta sessão)?"""
    return _navegador is not None and (_sempre or host_key(store["url"]) in _pelo_navegador)


def ir_pelo_navegador(store):
    """Manda a loja pelo navegador do programa desde já, sem esperar que ela peça a verificação (busca de
    lista longa: pelo pedido simples, a verificação vem depois de ~6 pedidos). Vale até a loja recusar por
    excesso de pedidos, como para a loja que pediu (a lista manda de novo). False se o navegador do programa não está ligado."""
    if _navegador is None:
        return False
    host = host_key(store["url"])
    if host not in _pelo_navegador:
        _pelo_navegador.add(host)
        anotar = getattr(_navegador, "anotar", None)
        if anotar:
            anotar(f"[{store.get('name', '')}] lista longa: vai pelo navegador, sem esperar a verificação")
    return True


def pediu_verificacao(store):
    """A loja pediu a verificação do site num pedido simples (e não foi mandada antes pelo programa)?"""
    return host_key(store["url"]) in _pediram


def ao_usar_navegador(funcao):
    """Nesta thread, chama funcao() quando um pedido for para o navegador do programa (None desliga):
    a página mostra "Verificando…" na comanda da loja enquanto isso."""
    _local.ao_usar = funcao


def _pelo_nav(nav, store, url):
    avisar = getattr(_local, "ao_usar", None)
    if avisar:
        avisar()
    busca = "view=ecom/itens" in url  # página de busca: passa na frente das páginas de produto
    return nav.obter(url, store.get("name", ""), prioridade=0 if busca else 1)


# ---- loja que pediu um tempo (429) -----------------------------------------------------------------
_pausa_ate = {}  # loja -> até quando as buscas nela não saem (time.monotonic)


class SemPedido:
    """Resposta de uma busca que nem saiu: a loja acabou de recusar por excesso de pedidos."""

    def __init__(self, url):
        self.text, self.url, self.status_code, self.headers, self.motivo = "", url, 429, {}, ""


def falta_pausa(store):
    """Segundos que faltam da pausa da loja (0 = pode buscar; sobra de menos de 1 s conta como zero)."""
    falta = _pausa_ate.get(host_key(store["url"]), 0) - time.monotonic()
    return falta if falta >= 1 else 0


def _voltar_ao_simples(store):
    host = host_key(store["url"])
    _pelo_navegador.discard(host)
    _pediram.discard(host)


def get(store, url):
    """Pede a página `url` da loja: direto ou, se a loja pediu a verificação de segurança, pelo navegador.

    A busca recusada por excesso de pedidos (429, sem verificação) começa uma pausa de LOJA_PAUSA segundos,
    em que as buscas nesta loja não saem (SemPedido): insistir só prolonga o bloqueio. As páginas de produto
    têm a pausa delas (BLOCK_COOLDOWN)."""
    busca = "view=ecom/itens" in url
    if busca and falta_pausa(store):
        return SemPedido(url)
    r = _pedir(store, url)
    if r.status_code == 429 and not is_challenge(r.text, getattr(r, "headers", None)):
        if busca:
            _pausa_ate[host_key(store["url"])] = time.monotonic() + LOJA_PAUSA
        _voltar_ao_simples(store)
    elif getattr(r, "motivo", "") == "travou":
        _voltar_ao_simples(store)
    return r


def _pedir(store, url):
    nav = _navegador
    host = host_key(store["url"])
    if nav is not None and (_sempre or host in _pelo_navegador):
        return _pelo_nav(nav, store, url)
    r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    if nav is not None and is_challenge(r.text, getattr(r, "headers", None)):
        anotar = getattr(nav, "anotar", None)
        if anotar:
            anotar(f"[{store.get('name', '')}] pediu a verificação (HTTP {r.status_code}): vai pelo navegador")
        _pelo_navegador.add(host)
        _pediram.add(host)
        return _pelo_nav(nav, store, url)
    return r


def fetch_page(store, card, page):
    url = build_search_url(store["url"], card, page)
    return url, get(store, url)


def search_store(store, card, max_pages=MAX_PAGES):
    url = build_search_url(store["url"], card)
    if not HAS_SCRAPING:
        return StoreResult(store, url, "error", msg="Bibliotecas ausentes")
    try:
        _, r = fetch_page(store, card, 1)
    except requests.RequestException as e:
        return StoreResult(store, url, "error", msg=str(e)[:120])

    if not isinstance(r, SemPedido):
        save_debug(store, url, r)
    prod = product_from_page(r.text, r.url)
    if prod:
        name, purl, offers, pstatus = prod
        if offers:
            return StoreResult(store, url, "found", [Item(name, offers[0].price, purl, True, offers)])
        return StoreResult(store, url, "none" if pstatus == "empty" else "unknown")

    items, text = parse_results(r.text, store["url"])

    if not items:
        if r.status_code in (403, 429, 503) or any(m in text for m in BLOCK_MARKERS):
            # "verificacao": desafio do Cloudflare para esta conexão (não passa com o tempo); "limite": excesso
            # de pedidos (passa em alguns segundos); "travou": a página não carregou na janela; "": outra recusa
            motivo = ("verificacao" if is_challenge(r.text, getattr(r, "headers", None))
                      else getattr(r, "motivo", "") or ("limite" if r.status_code == 429 else ""))
            return StoreResult(store, url, "blocked", msg=motivo, http=r.status_code)
        # página de busca válida (tem o filtro de estoque) e sem produtos = não tem a carta
        if "txt_estoque" in r.text or any(p in text for p in NONE_PHRASES):
            return StoreResult(store, url, "none")
        return StoreResult(store, url, "unknown")

    # páginas seguintes (se houver mais resultados que cabem numa página)
    m = re.search(r"\d+-\d+ de (\d+)", text)
    total = int(m.group(1)) if m else len(items)
    pages = min(max_pages, -(-total // PAGE_SIZE))
    seen = {i.url for i in items}
    for page in range(2, pages + 1):
        try:
            _, rp = fetch_page(store, card, page)
        except requests.RequestException:
            break
        more, _ = parse_results(rp.text, store["url"])
        items += [i for i in more if i.url not in seen]
        seen.update(i.url for i in more)

    # a loja já devolve só itens com estoque, do menor para o maior preço
    return StoreResult(store, url, "found", items)


PRODUCT_CACHE = {}


def fetch_product(store, url):
    """Abre UMA página de produto e lê as ofertas (com cache curto para não repetir requisições)."""
    hit = PRODUCT_CACHE.get(url)
    if hit and time.time() - hit[0] < CACHE_TTL:
        return hit[1]
    data = _fetch_product(store, url)
    if data["status"] in ("ok", "empty"):
        PRODUCT_CACHE[url] = (time.time(), data)
    return data


def produto_guardado(url):
    """True se fetch_product(url) agora viria do cache (sem requisição)."""
    hit = PRODUCT_CACHE.get(url)
    return bool(hit and time.time() - hit[0] < CACHE_TTL)


def _fetch_product(store, url):
    if not HAS_SCRAPING:
        return {"status": "error", "msg": "Bibliotecas ausentes", "offers": []}
    try:
        r = get(store, url)
    except requests.RequestException as e:
        return {"status": "error", "msg": str(e)[:120], "offers": []}
    try:
        folder = os.path.join(app_dir(), "debug")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, f"debug_produto_{host_key(store['url'])}.html"), "w",
                  encoding="utf-8") as f:
            f.write(f"<!-- {url} | HTTP {r.status_code} -->\n{r.text}")
    except OSError:
        pass
    if r.status_code in (403, 429, 503) or is_challenge(r.text, getattr(r, "headers", None)):
        return {"status": "blocked", "offers": [], "http": r.status_code}
    offers, status = parse_product_page(r.text)
    return {"status": status, "offers": offers}
