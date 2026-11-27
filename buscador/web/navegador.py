"""Navegador do programa: lê as lojas que pedem a verificação de segurança do Cloudflare.

Algumas conexões recebem, já no primeiro pedido, a página "Just a moment..." do Cloudflare: um teste que
só um navegador de verdade passa. Para essas lojas, o programa abre a página numa janela própria, à vista
da pessoa, com o navegador que o pywebview já usa (no Windows, o Edge/WebView2), sem disfarce nenhum. Quase
sempre a verificação passa sozinha; se o Cloudflare pedir um clique ("Confirme que é humano"), quem clica
é a pessoa: o programa nunca clica nem resolve o desafio. Com a página da loja aberta, o programa lê o
HTML que o navegador recebeu e desenha a comanda como sempre.

O ritmo não muda: uma página por vez, só quando a pessoa busca, no mesmo ritmo das outras lojas.
"""
import threading
import time

from buscador.lojas.ligamagic import is_challenge

ESPERA_CARREGAR = 25   # segundos para a página da loja carregar (sem verificação pendente)
ESPERA_VERIFICAR = 60  # segundos para a pessoa concluir a verificação, se o Cloudflare pedir um clique
INTERVALO = 0.4        # de quanto em quanto tempo olha se a página terminou
ESCONDER_DEPOIS = 2.5  # segundos sem leitura até a janela sumir

# estado da página aberta: o marcador __bc some quando a página nova começa a carregar
_ESTADO_JS = """(function () {
  var html = document.documentElement ? document.documentElement.outerHTML : "";
  return { velha: window.__bc === 1, pronta: document.readyState === "complete",
           desafio: /challenges\\.cloudflare\\.com|_cf_chl_opt/.test(html) };
})()"""


class RespostaDoNavegador:
    """Parecida com a resposta do requests (text, status_code, url, headers), para o resto do código ler igual."""

    def __init__(self, text, url, status_code=200):
        self.text, self.url, self.status_code, self.headers = text, url, status_code, {}


class NavegadorDaLoja:
    """Uma janela do programa que abre as páginas das lojas que pedem verificação (uma página por vez).

    criar: função (titulo, url) -> janela do pywebview (trocada nos testes).
    """

    def __init__(self, criar=None, agora=time.monotonic, dormir=time.sleep):
        self._criar = criar or _criar_janela
        self._agora, self._dormir = agora, dormir
        self._lock = threading.Lock()
        self._fila = threading.Condition()
        self._esperando = []  # (prioridade, ordem) de quem espera a vez
        self._ordem = 0
        self._janela = None
        self._fechado = False  # o programa está fechando: não abre mais janela
        self._ultima = 0.0

    # ---- janela ----------------------------------------------------------------------------------
    def _fechou(self):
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

    def _abrir(self, titulo, url):
        if self._janela is None:
            self._janela = self._criar(titulo, url)
            try:
                self._janela.events.closed += self._fechou
            except AttributeError:
                pass
            return
        try:
            self._janela.evaluate_js("window.__bc = 1")
        except Exception:  # noqa: BLE001 (página ainda carregando: o marcador não é necessário)
            pass
        self._janela.set_title(titulo)
        self._janela.load_url(url)
        self._janela.show()

    def _esconder_depois(self):
        """Some com a janela se nenhuma loja for lida em seguida (evita piscar entre uma loja e outra)."""
        def talvez_esconder():
            self._dormir(ESCONDER_DEPOIS)
            with self._lock:
                if self._janela is not None and self._agora() - self._ultima >= ESCONDER_DEPOIS - 0.05:
                    try:
                        self._janela.hide()
                    except Exception:  # noqa: BLE001
                        pass
        threading.Thread(target=talvez_esconder, daemon=True).start()

    # ---- leitura ---------------------------------------------------------------------------------
    def obter(self, url, loja="", prioridade=1):
        """Abre `url` na janela, espera a página da loja (passando pela verificação, se houver) e devolve
        uma RespostaDoNavegador. Se a verificação não terminar a tempo (ou a janela for fechada), devolve
        a própria página de verificação com o código 403, que o resto do programa trata como bloqueio.

        Uma página por vez; quem espera é atendido pela prioridade (0 = busca, antes de 1 = página de
        produto), e na ordem de chegada dentro dela: as buscas de todas as lojas vêm antes dos preços."""
        with self._fila:
            self._ordem += 1
            vez = (prioridade, self._ordem)
            self._esperando.append(vez)
            self._fila.wait_for(lambda: min(self._esperando) == vez)
        try:
            with self._lock:
                try:
                    return self._obter(url, loja)
                finally:
                    self._ultima = self._agora()
                    self._esconder_depois()
        finally:
            with self._fila:
                self._esperando.remove(vez)
                self._fila.notify_all()

    def _obter(self, url, loja):
        if self._fechado:
            return RespostaDoNavegador("", url, 403)
        self._abrir(f"BuscaCartas: lendo {loja} (verificação de segurança do site)" if loja else "BuscaCartas", url)
        inicio = self._agora()
        desafio_visto = False
        while True:
            janela = self._janela
            if janela is None:  # fechada pela pessoa
                return RespostaDoNavegador("", url, 403)
            try:
                estado = janela.evaluate_js(_ESTADO_JS) or {}
            except Exception:  # noqa: BLE001 (entre uma página e outra)
                estado = {}
            if estado and not estado.get("velha"):
                if estado.get("desafio"):
                    desafio_visto = True
                elif estado.get("pronta"):
                    html = janela.evaluate_js("document.documentElement.outerHTML") or ""
                    if not is_challenge(html):
                        return RespostaDoNavegador(html, janela.get_current_url() or url)
            limite = ESPERA_VERIFICAR if desafio_visto else ESPERA_CARREGAR
            if self._agora() - inicio > limite:
                html = ""
                try:
                    html = janela.evaluate_js("document.documentElement.outerHTML") or ""
                except Exception:  # noqa: BLE001
                    pass
                return RespostaDoNavegador(html, url, 403)
            self._dormir(INTERVALO)


def _criar_janela(titulo, url):
    import webview
    return webview.create_window(titulo, url=url, width=900, height=640, focus=False,
                                 background_color="#ffffff")
