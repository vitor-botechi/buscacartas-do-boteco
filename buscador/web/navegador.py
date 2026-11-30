"""Navegador do programa: lê as lojas que pedem a verificação de segurança do Cloudflare.

Algumas conexões recebem, já no primeiro pedido, a página "Just a moment..." do Cloudflare: um teste que
só um navegador de verdade passa. Para essas lojas, o programa abre a página com o navegador que o
pywebview já usa (no Windows, o Edge/WebView2), sem disfarce nenhum, e lê o HTML que ele recebeu.

A janela fica escondida enquanto mostra a página da loja (o mesmo que o pedido simples leria) e aparece
sempre que a verificação do Cloudflare está na tela: a verificação acontece à vista da pessoa, nunca
escondida. Quase sempre ela passa sozinha em poucos segundos e a janela some; se o Cloudflare pedir um
clique ("Confirme que é humano"), quem clica é a pessoa: o programa nunca clica nem resolve o desafio.

Cada loja que pediu a verificação tem a sua janela (`Navegador` guarda uma `NavegadorDaLoja` por loja):
as lojas são lidas em paralelo, como pelo pedido simples, e cada uma passa pela própria verificação. O
ritmo não muda: uma página por vez em cada loja, no ritmo de quem pediu (busca, preços ou lista).
Cada passo fica anotado em debug/navegador.txt (`Registro`), para diagnosticar quando não der certo.
"""
import os
import platform
import threading
import time

from buscador.config import app_dir
from buscador.lojas.ligamagic import is_challenge

ESPERA_CARREGAR = 25   # segundos para a página da loja carregar (sem verificação pendente)
ESPERA_VERIFICAR = 60  # segundos para a pessoa concluir a verificação, se o Cloudflare pedir um clique
INTERVALO = 0.4        # de quanto em quanto tempo olha se a página terminou
ESPERA_EM_BRANCO = 5   # segundos para a página em branco (antes de abrir de novo o mesmo endereço)
REGISTRO_MAX = 256 * 1024  # o registro recomeça do zero quando passa deste tamanho

# estado da página aberta: o marcador __bc some quando a página nova começa a carregar
_ESTADO_JS = """(function () {
  var html = document.documentElement ? document.documentElement.outerHTML : "";
  var navegacao = (performance.getEntriesByType && performance.getEntriesByType("navigation")[0]) || {};
  return { velha: window.__bc === 1, pronta: document.readyState === "complete",
           desafio: /challenges\\.cloudflare\\.com|_cf_chl_opt/.test(html),
           titulo: document.title, status: navegacao.responseStatus || 0 };
})()"""


# pedidos que a página fez ao próprio site da loja até agora, fora a página em si
_PEDIDOS_JS = """(function () {
  try { return performance.getEntriesByType("resource").filter(function (e) {
    return new URL(e.name).host === location.host; }).length; } catch (e) { return null; }
})()"""


class RespostaDoNavegador:
    """Parecida com a resposta do requests (text, status_code, url, headers), para o resto do código ler igual."""

    def __init__(self, text, url, status_code=200):
        self.text, self.url, self.status_code, self.headers = text, url, status_code, {}


class Registro:
    """Anota cada passo da janela em debug/navegador.txt, para quem não consegue ler uma loja mandar o
    arquivo. Só endereços das lojas, títulos das páginas e tempos: nada da pessoa."""

    def __init__(self, caminho=None):
        self._caminho = caminho or os.path.join(app_dir(), "debug", "navegador.txt")
        self._lock = threading.Lock()
        self._comecou = False

    def __call__(self, texto):
        with self._lock:
            try:
                if not self._comecou:
                    self._comecou = True
                    os.makedirs(os.path.dirname(self._caminho), exist_ok=True)
                    grande = os.path.exists(self._caminho) and os.path.getsize(self._caminho) > REGISTRO_MAX
                    from buscador import __version__
                    with open(self._caminho, "w" if grande else "a", encoding="utf-8") as f:
                        f.write(f"\n=== BuscaCartas {__version__} | {time.strftime('%d/%m/%Y %H:%M:%S')} | "
                                f"{platform.platform()} ===\n")
                with open(self._caminho, "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%H:%M:%S')} {texto}\n")
            except OSError:
                pass


def _resumo(estado, erro=""):
    """Uma linha com o que a janela está mostrando, para o registro."""
    if not estado:
        return f"sem resposta da página ({erro})" if erro else "sem resposta da página"
    if estado.get("velha"):
        return "ainda na página anterior"
    return ", ".join(["verificação do Cloudflare" if estado.get("desafio") else "página da loja",
                      "carregada" if estado.get("pronta") else "carregando",
                      f"título \"{str(estado.get('titulo') or '')[:60]}\""])


def _host(url):
    return url.split("/")[2].lower() if "//" in url else url.lower()


class Navegador:
    """O navegador do programa: uma janela (NavegadorDaLoja) para cada loja que pediu a verificação, criada
    na primeira página dela. Lojas diferentes são lidas em paralelo; a mesma loja, uma página por vez."""

    def __init__(self, criar=None, agora=time.monotonic, dormir=time.sleep, anotar=None, simular=False):
        self.anotar = anotar or Registro()
        self._criar, self._agora, self._dormir = criar, agora, dormir
        self._simular, self._simulacoes = simular, 0
        self._lojas = {}
        self._lock = threading.Lock()
        self._fechado = False

    def _proxima_simulacao(self):
        """Modo de teste: as verificações de mentira alternam entre passar sozinha e pedir o clique."""
        with self._lock:
            self._simulacoes += 1
            return self._simulacoes % 2 == 0

    def da_loja(self, url):
        with self._lock:
            if self._fechado:
                return None
            host = _host(url)
            if host not in self._lojas:
                self._lojas[host] = NavegadorDaLoja(
                    criar=self._criar, agora=self._agora, dormir=self._dormir, anotar=self.anotar,
                    simular=self._proxima_simulacao if self._simular else False)
            return self._lojas[host]

    def obter(self, url, loja="", prioridade=1):
        nav = self.da_loja(url)
        if nav is None:
            return RespostaDoNavegador("", url, 403)
        return nav.obter(url, loja, prioridade)

    def fechar(self):
        """Fecha todas as janelas (ao fechar o programa)."""
        with self._lock:
            self._fechado = True
            lojas = list(self._lojas.values())
        for nav in lojas:
            nav.fechar()


class NavegadorDaLoja:
    """A janela de uma loja que pede verificação (uma página por vez, na ordem de prioridade).

    criar: função (titulo, url) -> janela do pywebview (trocada nos testes).
    anotar: função (texto) que registra cada passo (padrão: debug/navegador.txt).
    simular: modo de teste (verificação de mentira antes da 1ª página): True, ou uma função que diz se
    a verificação de mentira pede o clique.
    """

    def __init__(self, criar=None, agora=time.monotonic, dormir=time.sleep, anotar=None, simular=False):
        self._criar = criar or _criar_janela
        self._simular, self._simuladas = simular, set()  # modo de teste: verificação de mentira (_simulacao)
        self.anotar = anotar or Registro()
        self._agora, self._dormir = agora, dormir
        self._lock = threading.Lock()
        self._fila = threading.Condition()
        self._esperando = []  # (prioridade, ordem) de quem espera a vez
        self._ordem = 0
        self._janela = None
        self._endereco = None  # o último endereço aberto na janela
        self._fechado = False  # o programa está fechando: não abre mais janela
        self._visivel = False
        self._aguardando = False  # a verificação ficou esperando o clique: a janela continua à vista

    # ---- janela ----------------------------------------------------------------------------------
    def _fechou(self):
        if not self._fechado:
            self.anotar("a pessoa fechou a janela")
        self._janela = None  # a pessoa fechou: na próxima leitura, abre outra

    def fechar(self):
        """Fecha a janela (ao fechar o programa: senão a janela escondida o manteria aberto)."""
        self._fechado = True
        janela, self._janela = self._janela, None
        if janela is not None:
            try:
                janela.destroy()
            except Exception:  # noqa: BLE001
                pass

    def _abrir(self, titulo, url, html=None, loja=""):
        if self._janela is None:
            self.anotar("abrindo o navegador do programa (escondido até aparecer a verificação)")
            self._visivel = False
            self._janela = self._criar(titulo, url, html) if html else self._criar(titulo, url)
            self._endereco = url
            try:
                self._janela.events.closed += self._fechou
            except AttributeError:
                pass
            return
        if not html and url == self._endereco:
            self._em_branco(loja)
        try:
            self._janela.evaluate_js("window.__bc = 1")
        except Exception:  # noqa: BLE001 (página ainda carregando: o marcador não é necessário)
            pass
        self._janela.set_title(titulo)
        self._endereco = url
        if html:
            self._janela.load_html(html)
        else:
            self._janela.load_url(url)

    def _em_branco(self, loja):
        """O mesmo endereço de novo (a loja barrou e a lista tenta outra vez): o navegador ignora o pedido de
        abrir o endereço que já está aberto, e a leitura ficaria esperando uma página que não vem (20 s sem
        resposta e WebViewException a cada tentativa). Passa antes por uma página em branco, que não faz
        pedido nenhum à loja."""
        self.anotar(f"[{loja}] mesmo endereço da última página: passando antes por uma página em branco")
        try:
            self._janela.load_url("about:blank")
            self._janela.events.loaded.wait(ESPERA_EM_BRANCO)
        except Exception:  # noqa: BLE001 (sem a página em branco, tenta abrir assim mesmo)
            pass

    def _mostrar(self, janela, sim, loja):
        """Mostra a janela enquanto a verificação está na tela; esconde quando ela sai."""
        if sim == self._visivel:
            return
        self._visivel = sim
        self.anotar(f"[{loja}] " + ("mostrando a janela: verificação do Cloudflare na tela" if sim
                                    else "escondendo a janela"))
        try:
            janela.show() if sim else janela.hide()
        except Exception:  # noqa: BLE001
            pass

    # ---- leitura ---------------------------------------------------------------------------------
    def obter(self, url, loja="", prioridade=1):
        """Abre `url` na janela, espera a página da loja (passando pela verificação, se houver) e devolve
        uma RespostaDoNavegador. Se a verificação não terminar a tempo (ou a janela for fechada), devolve
        a própria página de verificação com o código 403, que o resto do programa trata como bloqueio.

        Uma página por vez; quem espera é atendido pela prioridade (0 = busca, antes de 1 = página de
        produto), e na ordem de chegada dentro dela: as buscas de todas as lojas vêm antes dos preços."""
        chegou = self._agora()
        with self._fila:
            self._ordem += 1
            vez = (prioridade, self._ordem)
            self._esperando.append(vez)
            self._fila.wait_for(lambda: min(self._esperando) == vez)
        try:
            with self._lock:
                espera = self._agora() - chegou
                self.anotar(f"[{loja}] abrindo {url}" + (f" (esperou a vez {espera:.1f} s)" if espera >= 1 else ""))
                try:
                    return self._obter(url, loja)
                finally:
                    if self._janela is not None and not self._aguardando:
                        self._mostrar(self._janela, False, loja)
        finally:
            with self._fila:
                self._esperando.remove(vez)
                self._fila.notify_all()

    def _obter(self, url, loja):
        if self._fechado:
            self.anotar(f"[{loja}] o programa está fechando: não abre")
            return RespostaDoNavegador("", url, 403)
        html = None
        if self._simular:
            host = _host(url)
            if host not in self._simuladas:
                self._simuladas.add(host)
                pede = self._simular() if callable(self._simular) else len(self._simuladas) % 2 == 0
                html = _simulacao(url, loja, pede_clique=pede)
                self.anotar(f"[{loja}] modo de teste: verificação de mentira antes da página")
        self._abrir(f"BuscaCartas: verificação de segurança do site {loja}" if loja else "BuscaCartas", url, html, loja)
        inicio = self._agora()
        self._aguardando = False
        desafio_visto = False
        visto = None  # último estado anotado (só anota quando muda)
        while True:
            janela = self._janela
            if janela is None:  # fechada pela pessoa
                self.anotar(f"[{loja}] desistiu: a janela foi fechada ({self._agora() - inicio:.1f} s)")
                return RespostaDoNavegador("", url, 403)
            erro = ""
            try:
                estado = janela.evaluate_js(_ESTADO_JS) or {}
            except Exception as e:  # noqa: BLE001 (entre uma página e outra)
                estado, erro = {}, type(e).__name__
            resumo = _resumo(estado, erro)
            if resumo != visto:
                visto = resumo
                self.anotar(f"[{loja}] {self._agora() - inicio:5.1f} s: {resumo}")
            if estado and not estado.get("velha"):
                self._mostrar(janela, bool(estado.get("desafio")), loja)
                if estado.get("desafio"):
                    desafio_visto = True
                elif estado.get("pronta"):
                    html = janela.evaluate_js("document.documentElement.outerHTML") or ""
                    if not is_challenge(html):
                        codigo = estado.get("status") or 200  # 0: o navegador não informou
                        try:  # quantos pedidos a página fez ao próprio site (scripts, imagens...): pesa no limite da loja
                            extras = janela.evaluate_js(_PEDIDOS_JS)
                        except Exception:  # noqa: BLE001
                            extras = None
                        self.anotar(f"[{loja}] lida em {self._agora() - inicio:.1f} s ({len(html)} caracteres"
                                    + (f", HTTP {codigo}" if codigo != 200 else "")
                                    + (f", +{extras} pedidos ao site" if isinstance(extras, int) else "") + ")")
                        return RespostaDoNavegador(html, janela.get_current_url() or url, codigo)
            limite = ESPERA_VERIFICAR if desafio_visto else ESPERA_CARREGAR
            if self._agora() - inicio > limite:
                html = ""
                try:
                    html = janela.evaluate_js("document.documentElement.outerHTML") or ""
                except Exception:  # noqa: BLE001
                    pass
                self.anotar(f"[{loja}] desistiu depois de {limite} s: "
                            + ("a verificação não terminou (a janela continua à vista)" if desafio_visto
                               else "a página não carregou"))
                self._aguardando = desafio_visto  # ninguém confirmou: deixa a verificação na tela para quem voltar
                return RespostaDoNavegador(html, url, 403)
            self._dormir(INTERVALO)


def _simulacao(url, loja, pede_clique):
    """Página de mentira com cara de verificação do Cloudflare, para ver a janela aparecer e sumir sem
    ser barrado (BUSCACARTAS_NAVEGADOR=simular). Passa sozinha em 3 s ou espera o clique."""
    import html as h
    import json
    ir = f"location.href = {json.dumps(url)};"
    acao = (f'<label style="display:inline-flex;gap:10px;align-items:center;border:1px solid #ccc;padding:14px 18px;'
            f'border-radius:6px;cursor:pointer"><input type="checkbox" onchange="{h.escape(ir)}"> Confirme que é humano</label>'
            if pede_clique else f"<p>Verificando... <script>setTimeout(function () {{ {ir} }}, 3000);</script></p>")
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>Just a moment...</title>"
            f"<script>window._cf_chl_opt = {{ simulacao: true }};</script></head>"
            f"<body style='font-family:Segoe UI,sans-serif;padding:40px;background:#fff;color:#222;color-scheme:light'>"
            f"<p style='background:#fff3cd;padding:8px 12px;border-radius:4px'>Simulação (modo de teste do BuscaCartas): "
            f"não é o Cloudflare de verdade.</p><h2>{h.escape(loja or 'Loja')}</h2>"
            f"<p>Verificando se você é humano. Isso pode levar alguns segundos.</p>{acao}</body></html>")


def _criar_janela(titulo, url, html=None):
    import webview
    return webview.create_window(titulo, url=None if html else url, html=html, width=900, height=640,
                                 hidden=True, background_color="#ffffff")
