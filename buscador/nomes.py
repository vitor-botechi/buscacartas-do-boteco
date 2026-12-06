"""Base com o nome de todas as cartas (inglês e português): o autocompletar do campo da carta, o
"Você quis dizer" e o "Apenas nome exato" (saber se o que vem entre parênteses é outra carta).

A base vem pronta no programa (dados/nomes.jsonl, gerada por instalador/gerar_nomes.py a cada versão).
Uma vez por semana, o programa pergunta ao Scryfall só pelas cartas lançadas depois (atualizar), em
segundo plano e no ritmo de scry_get, e guarda o que vier em nomes.json, na pasta de app_dir().
Sem internet, segue com o que tem. Procurar na base não faz nenhuma consulta.
"""

import datetime
import difflib
import json
import os
import re
import sys
import threading
import time

from buscador.texto import norm, strip_suffix

ARQUIVO_BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dados", "nomes.jsonl")

NOMES_DIAS = 7          # de quanto em quanto tempo procurar cartas novas
NOMES_MARGEM = 14       # dias: as cartas novas são procuradas desde a última vez, menos esta folga
NOMES_MAX_PAGINAS = 15  # por consulta (175 cartas por página): uma coleção nova inteira cabe com folga

# formatos que não são cartas vendidas avulsas com nome próprio
FORA_DA_BASE = {"token", "double_faced_token", "emblem", "art_series", "vanguard"}

IMAGEM = "https://cards.scryfall.io/small/front/{a}/{b}/{id}.jpg"


def cabe_na_base(carta):
    """A carta do Scryfall entra na base? (existe em papel e não é ficha, emblema nem Art Series)"""
    return (bool(carta.get("name")) and "paper" in (carta.get("games") or ["paper"])
            and carta.get("layout") not in FORA_DA_BASE)


def nome_impresso(carta):
    """Nome impresso numa carta em português; nas de duas faces, "Frente // Verso"."""
    faces = [f.get("printed_name") for f in carta.get("card_faces") or []]
    if faces and all(faces):
        return " // ".join(faces)
    return carta.get("printed_name") or ""


def imagem(id_):
    return IMAGEM.format(a=id_[0], b=id_[1], id=id_) if id_ and len(id_) > 2 else ""


def _palavras(texto):
    """'Omnath, Locus of Mana' (já normalizado) -> 'omnath locus of mana' (para achar começo de palavra)."""
    return " ".join(re.sub(r"[^\w']+", " ", texto).split())


def _base_do_pacote():
    """Onde está a base: no .exe, o PyInstaller a coloca em _MEIPASS."""
    raiz = getattr(sys, "_MEIPASS", None)
    if raiz:
        return os.path.join(raiz, "buscador", "dados", "nomes.jsonl")
    return ARQUIVO_BASE


class Base:
    """Os nomes, carregados na primeira vez que alguém precisa (uns décimos de segundo).

    cartas: nome em inglês -> [id da imagem, [nomes em português]]. As procuras leem listas que só
    são trocadas inteiras (nunca alteradas), então podem rodar em várias threads ao mesmo tempo.
    """

    def __init__(self, caminho_base=None, caminho_local=None, agora=time.time, cartas=None):
        self._caminho_base = caminho_base
        self._caminho_local = caminho_local  # None = nomes.json na pasta do programa (config.app_dir)
        self._agora = agora
        self._trava = threading.Lock()
        self._atualizando = threading.Lock()
        self.gerado = ""
        self.local = {}  # o que está em nomes.json: {"verificado", "ate", "cartas"}
        self.cartas = None
        self._linhas = []
        self._conhecidos = frozenset()
        self._em_ingles = {}
        if cartas is not None:  # base pronta (testes)
            self.cartas = {en: [id_, list(pts)] for en, id_, pts in cartas}
            self._indexar()

    # ---- carregar --------------------------------------------------------------------------------
    def caminho_local(self):
        if self._caminho_local is None:
            from buscador.config import app_dir
            self._caminho_local = os.path.join(app_dir(), "nomes.json")
        return self._caminho_local

    def carregar(self):
        if self.cartas is not None:
            return
        with self._trava:
            if self.cartas is not None:
                return
            cartas = {}
            try:
                with open(self._caminho_base or _base_do_pacote(), encoding="utf-8") as f:
                    cabecalho = json.loads(f.readline() or "{}")
                    self.gerado = cabecalho.get("gerado", "")
                    for linha in f:
                        if linha.strip():
                            en, id_, pts = json.loads(linha)
                            cartas[en] = [id_, pts]
            except (OSError, ValueError):
                pass  # sem a base: o programa funciona como antes, sem sugestões
            try:
                with open(self.caminho_local(), encoding="utf-8") as f:
                    local = json.load(f)
                if not isinstance(local, dict) or local.get("versao") != 1:
                    raise ValueError("versão diferente")
                self.local = local
                _juntar(cartas, local.get("cartas", []))
            except (OSError, ValueError, TypeError):
                self.local = {}
            self.cartas = cartas
            self._indexar()

    def _indexar(self):
        linhas, conhecidos, em_ingles, inteiros = [], set(), {}, set()
        self._en_por_norm = {norm(en): en for en in self.cartas}
        for en, (_, pts) in self.cartas.items():
            for nome, pt in [(en, None)] + [(p, p) for p in pts]:
                n = norm(nome)
                linhas.append((" " + _palavras(n), n, en, pt))
                conhecidos.add(n)
                if "//" not in n:
                    inteiros.add(n)
                faces = [parte.strip() for parte in n.split("//") if parte.strip()]
                conhecidos.update(faces)
                if pt:  # nome em português (e cada face dele) -> nomes em inglês
                    for chave in {n, *faces[:1]}:
                        em_ingles.setdefault(chave, set()).add(en)
        self._linhas, self._conhecidos = linhas, frozenset(conhecidos)
        self._inteiros = frozenset(inteiros)
        self._em_ingles = em_ingles
        self._quis = {}  # quis_dizer já calculados (a lista colada é lida de novo a cada tecla)

    # ---- procurar --------------------------------------------------------------------------------
    def eh_carta(self, texto):
        """O texto é o nome de uma carta (inglês ou português, ou uma face)?"""
        self.carregar()
        return norm(texto or "") in self._conhecidos

    def carta_sozinha(self, texto):
        """O texto é o nome inteiro de uma carta de uma face só (inglês ou português)? "Lightning Bolt"
        sim; "Emeritus of Conflict" não (é só a frente de "Emeritus of Conflict // Lightning Bolt")."""
        self.carregar()
        return norm(texto or "") in self._inteiros

    def ingles_de(self, texto):
        """Nome(s) em inglês da carta pelo nome inteiro, em inglês ou português, sem consulta:
        'Raio' -> ['Lightning Bolt']; 'Sorte Inesperada' -> as duas. [] se não está na base."""
        self.carregar()
        n = norm(texto or "")
        if n in self._en_por_norm:
            return [self._en_por_norm[n]]
        return sorted(self._em_ingles.get(n, ()))

    def nome_em_ingles(self, nome_item, preferidos=()):
        """Nome em inglês para mostrar ao lado do nome que a loja escreveu em português:
        'Anel Solar (Human)' -> 'Sol Ring'. "" se o nome já está em inglês, já traz o inglês
        ('Sorte Inesperada (Unexpected Windfall)', 'Anel Solar / Sol Ring') ou não está na base.

        Cartas diferentes podem ter o mesmo nome em português (Windfall e Unexpected Windfall são
        "Sorte Inesperada"): fica a que está em preferidos (nomes normalizados da carta buscada); se
        nenhuma estiver, vão todas: 'Unexpected Windfall ou Windfall'.
        """
        self.carregar()
        inteiro = norm(nome_item or "")
        base = strip_suffix(nome_item or "").split(" / ")[0]
        achados = self._em_ingles.get(norm(base))
        if not achados or any(norm(en) in inteiro for en in achados):
            return ""
        escolhidos = [en for en in achados if norm(en) in preferidos] or sorted(achados)
        return " ou ".join(escolhidos)

    def sugerir(self, texto, n=8):
        """Cartas cujo nome tem o texto, para o autocompletar: [{"en", "pt", "img"}].

        Primeiro as que começam com o texto, depois as que têm uma palavra começando assim, depois as que
        têm o texto no meio e, por último, as que têm todas as palavras digitadas; dentro de cada grupo,
        os nomes mais curtos. Acento, maiúscula e pontuação não contam.
        """
        self.carregar()
        t = _palavras(norm(texto or ""))
        if len(t) < 2:
            return []
        palavras = t.split()
        melhores = {}
        inicio = " " + t  # as frases começam com espaço: " omnath locus of mana"
        for frase, nome, en, pt in self._linhas:
            if frase.startswith(inicio):
                nota = 0
            elif inicio in frase:
                nota = 1
            elif t in frase:
                nota = 2
            elif len(palavras) > 1 and all(p in frase for p in palavras):
                nota = 3
            else:
                continue
            chave = (nota, len(nome), nome)
            atual = melhores.get(en)
            if atual is None or chave < atual[0]:
                melhores[en] = (chave, pt)
        escolhidas = sorted(melhores.items(), key=lambda kv: kv[1][0])[:n]
        return [self._sugestao(en, pt) for en, (_, pt) in escolhidas]

    def parecidos(self, texto, n=3):
        """Para o "Você quis dizer": nomes parecidos com o texto, quando ele não está em nenhum nome
        (com o texto dentro de algum nome, é só uma busca pela parte do nome, não um erro)."""
        self.carregar()
        t = norm(texto or "")
        if len(_palavras(t)) < 3 or t in self._conhecidos or self.sugerir(texto, 1):
            return []
        # Compara com o nome inteiro e com o começo do nome, com uma letra a mais ou a menos (quem
        # digitou só uma parte, com erro: "omnth"). Começo parecido sugere só a parte corrigida
        # ("Omnath"), que a busca nas lojas já traz com todas as cartas que têm esse nome.
        tam = len(t)
        inteiros, partes = {}, {}
        comparar = difflib.SequenceMatcher(None, "", t, autojunk=False)
        for _, nome, en, pt in self._linhas:
            alvos = [(nome, False)]
            if len(nome) > tam + 2:
                alvos += [(nome[:k], True) for k in sorted({tam - 1, tam, tam + 1}) if k > 1]
            for alvo, parte in alvos:
                if abs(len(alvo) - tam) > max(2, tam // 3):
                    continue
                comparar.set_seq1(alvo)
                if comparar.real_quick_ratio() < 0.8 or comparar.quick_ratio() < 0.8:
                    continue
                nota = comparar.ratio()
                if nota < 0.8:
                    continue
                if not parte:
                    if nota > inteiros.get(en, (0, None))[0]:
                        inteiros[en] = (nota, pt)
                    continue
                # as palavras do nome original que o começo comparado alcança: "Omnath, Locus" -> "Omnath"
                trecho = " ".join((pt or en).split()[:len(_palavras(alvo).split())]).rstrip(",:;-")
                chave = norm(trecho)
                if chave and chave != t and nota > partes.get(chave, (0, ""))[0]:
                    partes[chave] = (nota, trecho)
        achados = [(nota, 0, len(en), en, self._sugestao(en, pt)) for en, (nota, pt) in inteiros.items()]
        ja = {norm(x) for en, (_, pt) in inteiros.items() for x in (en, pt) if x}  # "Relâmpago" inteiro e em parte
        achados += [(nota, 1, len(trecho), trecho, {"en": trecho, "pt": "", "img": ""})
                    for chave, (nota, trecho) in partes.items() if chave not in ja]
        if not achados:
            return []
        achados.sort(key=lambda a: (-a[0], a[1], a[2], a[3]))
        melhor = achados[0][0]  # só os quase tão parecidos quanto o melhor
        return [a[4] for a in achados if a[0] >= melhor - 0.05][:n]

    def quis_dizer(self, texto, n=3):
        """Para uma linha da lista colada que não é o nome de nenhuma carta: as cartas que a pessoa
        provavelmente quis dizer. Primeiro os nomes parecidos (erro de digitação: "Lightnig Bolt");
        sem eles, as cartas que têm o texto no nome ("Continue" -> "Continue?", "Omnath" -> as Omnath),
        porque a lista busca só o nome exato. [] se é uma carta ou se a base não abriu."""
        self.carregar()
        chave = norm(texto or "")
        if not self.cartas or not chave or chave in self._conhecidos:
            return []
        if chave not in self._quis:
            if len(self._quis) > 500:
                self._quis.clear()
            self._quis[chave] = self.parecidos(texto, n) or self.sugerir(texto, n)
        return self._quis[chave]

    def _sugestao(self, en, pt):
        id_, pts = self.cartas[en]
        return {"en": en, "pt": pt or (pts[0] if pts else ""), "img": imagem(id_)}

    # ---- cartas novas ----------------------------------------------------------------------------
    def precisa_atualizar(self):
        self.carregar()
        verificado = self.local.get("verificado", 0)
        return not isinstance(verificado, (int, float)) or self._agora() - verificado >= NOMES_DIAS * 86400

    def atualizar(self, consultar=None):
        """Procura no Scryfall as cartas lançadas desde a última vez (no máximo uma vez por semana).
        Devolve True se procurou. Qualquer falha (sem internet, 429): fica para a próxima vez que o
        programa abrir, sem aviso."""
        if consultar is None:
            from buscador.scryfall import scry_get as consultar
        if not self._atualizando.acquire(blocking=False):
            return False
        try:
            if not self.precisa_atualizar():
                return False
            desde = self._desde()
            novas = {}
            try:
                for c in self._paginas(consultar, f"date>={desde} game:paper", {"unique": "cards"}):
                    if cabe_na_base(c) and c["name"] not in self.cartas and c.get("id"):
                        novas[c["name"]] = [c["id"], []]
                for c in self._paginas(consultar, f"lang:pt date>={desde} game:paper",
                                       {"unique": "prints", "include_multilingual": "true"}):
                    pt, en = nome_impresso(c), c.get("name")
                    alvo = novas.get(en) or (self.cartas.get(en) and [self.cartas[en][0], []])
                    if pt and alvo and pt != en and pt not in self.cartas.get(en, [None, []])[1]:
                        novas.setdefault(en, alvo)
                        if pt not in novas[en][1]:
                            novas[en][1].append(pt)
            except Exception:  # noqa: BLE001 (rede, 429, resposta estranha): tenta de novo outro dia
                return False
            guardadas = {en: [id_, pts] for en, id_, pts in self.local.get("cartas", [])}
            _juntar(guardadas, [[en, id_, pts] for en, (id_, pts) in novas.items()])
            hoje = datetime.date.fromtimestamp(self._agora()).isoformat()
            self.local = {"versao": 1, "verificado": self._agora(), "ate": hoje,
                          "cartas": [[en, id_, pts] for en, (id_, pts) in sorted(guardadas.items())]}
            self._gravar()
            if novas:
                cartas = {en: [id_, list(pts)] for en, (id_, pts) in self.cartas.items()}
                _juntar(cartas, self.local["cartas"])
                self.cartas = cartas
                self._indexar()
            return True
        finally:
            self._atualizando.release()

    def _desde(self):
        """Data a partir da qual procurar: a da última procura (ou a da base), menos a folga."""
        for texto in (self.local.get("ate"), self.gerado):
            try:
                data = datetime.date.fromisoformat(texto)
                return (data - datetime.timedelta(days=NOMES_MARGEM)).isoformat()
            except (TypeError, ValueError):
                continue
        hoje = datetime.date.fromtimestamp(self._agora())
        return (hoje - datetime.timedelta(days=60)).isoformat()

    @staticmethod
    def _paginas(consultar, busca, extras):
        for pagina in range(1, NOMES_MAX_PAGINAS + 1):
            r = consultar("/cards/search", {"q": busca, "page": pagina, **extras}, urgente=False)
            if r.status_code == 404:  # nenhuma carta
                return
            if r.status_code != 200:
                raise RuntimeError(f"Scryfall respondeu {r.status_code}")
            dados = r.json()
            yield from dados.get("data", [])
            if not dados.get("has_more"):
                return

    def _gravar(self):
        temp = self.caminho_local() + ".tmp"
        try:
            with open(temp, "w", encoding="utf-8") as f:
                json.dump(self.local, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(temp, self.caminho_local())
        except OSError:
            pass  # sem como gravar: procura de novo na próxima vez


def _juntar(cartas, novas):
    """Acrescenta [[en, id, [pts]]] em cartas (en -> [id, pts]), sem trocar a imagem de quem já está."""
    for item in novas:
        try:
            en, id_, pts = item
        except (TypeError, ValueError):
            continue
        if en not in cartas:
            cartas[en] = [id_, list(pts)]
        else:
            cartas[en] = [cartas[en][0], cartas[en][1] + [p for p in pts if p not in cartas[en][1]]]


BASE = Base()


def atualizar_em_segundo_plano():
    """Carrega a base e procura cartas novas sem segurar a abertura do programa."""
    def tarefa():
        BASE.carregar()
        BASE.atualizar()
    threading.Thread(target=tarefa, daemon=True, name="nomes").start()
