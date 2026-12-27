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
A janela que trava (a página não carrega) é descartada, e a próxima leitura abre outra; a página de uma
busca que a pessoa já trocou por outra é abandonada (`cancelar_se`).
Cada passo fica anotado em debug/navegador.txt (`Registro`), para diagnosticar quando não der certo.
"""
import threading
import time

from buscador.lojas.ligamagic import is_challenge
from buscador.registro import Registro

ESPERA_CARREGAR = 25   # segundos para a página da loja carregar (sem verificação pendente)
ESPERA_VERIFICAR = 60  # segundos para a pessoa concluir a verificação, se o Cloudflare pedir um clique
INTERVALO = 0.4        # de quanto em quanto tempo olha se a página terminou
ESPERA_EM_BRANCO = 5   # segundos para a página em branco (antes de abrir de novo o mesmo endereço)
ESPERA_RECURSOS = 5    # com o texto da página completo, segundos à espera do resto (imagens, scripts)
ESPERA_RESPOSTA = 6    # segundos para a janela entregar o HTML da página
ESPERA_ESTADO = 1      # segundos para ela dizer o estado da página (a que acabou de nascer não responde: repete)

# estado da página aberta: o marcador __bc some quando a página nova começa a carregar. A página em branco
# (a janela acabou de nascer, ou _em_branco) também é "velha": a da loja ainda não chegou. A verificação de
# mentira do modo de teste não tem endereço (about:blank), por isso o desafio conta mais.
_ESTADO_JS = """(function () {
  var html = document.documentElement ? document.documentElement.outerHTML : "";
  var navegacao = (performance.getEntriesByType && performance.getEntriesByType("navigation")[0]) || {};
  var desafio = /challenges\\.cloudflare\\.com|_cf_chl_opt/.test(html);
  return { velha: window.__bc === 1 || (location.protocol === "about:" && !desafio),
           pronta: document.readyState === "complete", texto: document.readyState !== "loading",
           desafio: desafio, url: location.href,
           titulo: document.title, status: navegacao.responseStatus || 0 };
})()"""


# pedidos que a página fez ao próprio site da loja até agora, fora a página em si
_PEDIDOS_JS = """(function () {
  try { return performance.getEntriesByType("resource").filter(function (e) {
    return new URL(e.name).host === location.host; }).length; } catch (e) { return null; }
})()"""


class RespostaDoNavegador:
    """Parecida com a resposta do requests (text, status_code, url, headers), para o resto do código ler igual.
    motivo: "travou" quando a página não carregou (a loja não disse nada); "" nos outros casos."""

    def __init__(self, text, url, status_code=200, motivo=""):
        self.text, self.url, self.status_code, self.headers = text, url, status_code, {}
        self.motivo = motivo


def _resumo(estado, erro=""):
    """Uma linha com o que a janela está mostrando, para o registro."""
    if not estado:
        return f"sem resposta da página ({erro})" if erro else "sem resposta da página"
    if estado.get("velha"):
        return "ainda na página anterior"
    return ", ".join(["verificação do Cloudflare" if estado.get("desafio") else "página da loja",
                      "carregada" if estado.get("pronta") else "carregando",
                      f"título \"{str(estado.get('titulo') or '')[:60]}\""])


_local = threading.local()


def ao_mostrar_verificacao(funcao):
    """Nesta thread, chama funcao() quando a janela aparecer com a verificação do site (None desliga): a
    busca de lista marca a loja com 🛡 e explica a janela. A leitura roda na thread de quem pediu a página."""
    _local.ao_mostrar = funcao


def cancelar_se(funcao):
    """Nesta thread, abandona a leitura quando funcao() devolver True (None desliga): a pessoa fez outra
    busca, e a página da anterior não pode segurar a fila da loja."""
    _local.cancelada = funcao


def _cancelada():
    funcao = getattr(_local, "cancelada", None)
    return bool(funcao and funcao())


def _avaliar(janela, script, limite=None):
    """O resultado de `script` na página da janela, sem esperar que ela termine de carregar.

    O evaluate_js do pywebview só responde depois da página inteira: com uma imagem ou script que não chega,
    espera 20 s e dá erro, e nem a verificação do site, que já estava na página, era vista. Aqui a pergunta
    vai direto ao navegador, com um limite de tempo. Sem esse caminho, usa o evaluate_js de sempre."""
    try:
        direto, uid = janela.gui.evaluate_js, janela.uid
    except AttributeError:
        return janela.evaluate_js(script)
    resposta = []

    def perguntar():
        try:
            resposta.append(direto(script, uid, True))
        except Exception:  # noqa: BLE001 (a janela fechou, ou está entre uma página e outra)
            resposta.append(None)

    t = threading.Thread(target=perguntar, daemon=True)
    t.start()
    t.join(limite or ESPERA_RESPOSTA)
    if not resposta:
        raise TimeoutError("a janela não respondeu")
    return resposta[0]


def _host(url):
    return url.split("/")[2].lower() if "//" in url else url.lower()


class Navegador:
    """O navegador do programa: uma janela (NavegadorDaLoja) para cada loja que pediu a verificação, criada
    na primeira página dela. Lojas diferentes são lidas em paralelo; a mesma loja, uma página por vez."""

    def __init__(self, criar=None, agora=time.monotonic, dormir=time.sleep, anotar=None, simular=False):
        self.anotar = anotar or Registro("navegador.txt")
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
        self.anotar = anotar or Registro("navegador.txt")
        self._agora, self._dormir = agora, dormir
        self._lock = threading.Lock()
        self._fila = threading.Condition()
        self._esperando = []  # (prioridade, ordem) de quem espera a vez
        self._ordem = 0
        self._janela = None
        self._endereco = None  # o último endereço aberto na janela
        self._atual = None  # o endereço em que ela parou (a verificação ou a loja podem levar a outro)
        self._fechado = False  # o programa está fechando: não abre mais janela
        self._visivel = False
        self._aguardando = False  # a verificação ficou esperando o clique: a janela continua à vista

    # ---- janela ----------------------------------------------------------------------------------
    def _fechou(self, janela):
        if janela is not self._janela:
            return  # uma janela que o programa já descartou
        if not self._fechado:
            self.anotar("a pessoa fechou a janela")
        self._janela = None  # a pessoa fechou: na próxima leitura, abre outra

    def fechar(self):
        """Fecha a janela (ao fechar o programa: senão a janela escondida o manteria aberto)."""
        self._fechado = True
        self._descartar()

    def _descartar(self):
        """Fecha esta janela; a próxima leitura abre outra."""
        janela, self._janela = self._janela, None
        self._endereco, self._atual, self._visivel = None, None, False
        if janela is not None:
            try:
                janela.destroy()
            except Exception:  # noqa: BLE001
                pass

    def _abrir(self, titulo, url, html=None, loja=""):
        if self._janela is None:
            self.anotar("abrindo o navegador do programa (escondido até aparecer a verificação)")
            self._visivel = False
            janela = self._janela = self._criar(titulo, url, html) if html else self._criar(titulo, url)
            self._endereco = url
            try:
                janela.events.closed += lambda: self._fechou(janela)
            except AttributeError:
                pass
            return
        if not html and url in (self._endereco, self._atual):
            self._em_branco(loja)
        try:
            _avaliar(self._janela, "window.__bc = 1", ESPERA_ESTADO)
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
        avisar = getattr(_local, "ao_mostrar", None) if sim else None
        if avisar:
            try:
                avisar()
            except Exception:  # noqa: BLE001 (o aviso à página não pode parar a leitura)
                pass

    # ---- leitura ---------------------------------------------------------------------------------
    def obter(self, url, loja="", prioridade=1):
        """Abre `url` na janela, espera a página da loja (passando pela verificação, se houver) e devolve
        uma RespostaDoNavegador. Se a verificação não terminar a tempo (ou a janela for fechada), devolve
        a própria página de verificação com o código 403, que o resto do programa trata como bloqueio. Se a
        página não carregar, a janela é descartada e a resposta vem vazia, com o motivo "travou".

        Uma página por vez; quem espera é atendido pela prioridade (0 = busca, antes de 1 = página de
        produto), e na ordem de chegada dentro dela: as buscas de todas as lojas vêm antes dos preços."""
        chegou = self._agora()
        with self._fila:
            self._ordem += 1
            vez = (prioridade, self._ordem)
            self._esperando.append(vez)
            while min(self._esperando) != vez and not _cancelada():
                self._fila.wait(INTERVALO)
        try:
            if _cancelada():
                self.anotar(f"[{loja}] a pessoa fez outra busca: não abre {url}")
                return RespostaDoNavegador("", url, 403)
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
        com_texto = None  # desde quando o texto da página está completo
        while True:
            janela = self._janela
            if janela is None:  # fechada pela pessoa
                self.anotar(f"[{loja}] desistiu: a janela foi fechada ({self._agora() - inicio:.1f} s)")
                return RespostaDoNavegador("", url, 403)
            if _cancelada():
                self.anotar(f"[{loja}] a pessoa fez outra busca: larga esta página ({self._agora() - inicio:.1f} s)")
                return RespostaDoNavegador("", url, 403)
            erro = ""
            try:
                estado = _avaliar(janela, _ESTADO_JS, ESPERA_ESTADO) or {}
            except Exception as e:  # noqa: BLE001 (entre uma página e outra)
                estado, erro = {}, type(e).__name__
            resumo = _resumo(estado, erro)
            if resumo != visto:
                visto = resumo
                self.anotar(f"[{loja}] {self._agora() - inicio:5.1f} s: {resumo}")
            if estado and not estado.get("velha"):
                self._mostrar(janela, bool(estado.get("desafio")), loja)
                if not estado.get("texto") or estado.get("desafio"):
                    com_texto = None
                elif com_texto is None:
                    com_texto = self._agora()
                # falta só uma imagem ou script que não chega: o texto, que é o que o programa lê, já está aí
                demorou = com_texto is not None and self._agora() - com_texto >= ESPERA_RECURSOS
                if estado.get("desafio"):
                    desafio_visto = True
                elif estado.get("pronta") or demorou:
                    try:
                        html = _avaliar(janela, "document.documentElement.outerHTML") or ""
                    except Exception:  # noqa: BLE001 (não entregou agora: pergunta de novo, até o limite)
                        html = ""
                    if html and not is_challenge(html):
                        codigo = estado.get("status") or 200  # 0: o navegador não informou
                        try:  # quantos pedidos a página fez ao próprio site (scripts, imagens...): pesa no limite da loja
                            extras = _avaliar(janela, _PEDIDOS_JS)
                        except Exception:  # noqa: BLE001
                            extras = None
                        self.anotar(f"[{loja}] lida em {self._agora() - inicio:.1f} s ({len(html)} caracteres"
                                    + (f", HTTP {codigo}" if codigo != 200 else "")
                                    + ("" if estado.get("pronta") else ", sem esperar imagens e scripts")
                                    + (f", +{extras} pedidos ao site" if isinstance(extras, int) else "") + ")")
                        # get_current_url espera a página inteira: só quando a página não disse o endereço
                        self._atual = estado.get("url") or janela.get_current_url() or url
                        return RespostaDoNavegador(html, self._atual, codigo)
            limite = ESPERA_VERIFICAR if desafio_visto else ESPERA_CARREGAR
            if self._agora() - inicio > limite:
                if not desafio_visto:  # a janela pode ter ficado presa: a próxima leitura abre outra
                    self.anotar(f"[{loja}] desistiu depois de {limite} s: a página não carregou (descarta a janela)")
                    self._descartar()
                    return RespostaDoNavegador("", url, 403, "travou")
                html = ""
                try:
                    html = _avaliar(janela, "document.documentElement.outerHTML") or ""
                except Exception:  # noqa: BLE001
                    pass
                self.anotar(f"[{loja}] desistiu depois de {limite} s: "
                            "a verificação não terminou (a janela continua à vista)")
                self._aguardando = True  # ninguém confirmou: deixa a verificação na tela para quem voltar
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
