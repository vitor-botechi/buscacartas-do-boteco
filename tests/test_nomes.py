"""Base de nomes das cartas: autocompletar, "Você quis dizer", nome exato e cartas novas (sem rede)."""

import json

from buscador import nomes
from buscador.nomes import Base
from buscador.scryfall import matches_exact
from buscador.texto import suffixes

CARTAS = [
    ["Omnath, Locus of Mana", "11110000-0000-0000-0000-000000000001", ["Omnath, Locus de Mana"]],
    ["Omnath, Locus of Rage", "11110000-0000-0000-0000-000000000002", ["Omnath, Locus de Fúria"]],
    ["Omnath, Locus of the Roil", "11110000-0000-0000-0000-000000000003", ["Omnath, Locus do Turbilhão"]],
    ["Henrika Domnathi", "11110000-0000-0000-0000-000000000004", []],
    ["Sol Ring", "11110000-0000-0000-0000-000000000005", ["Anel Solar"]],
    ["Windfall", "11110000-0000-0000-0000-000000000006", ["Sorte Inesperada"]],
    ["Unexpected Windfall", "11110000-0000-0000-0000-000000000007", ["Sorte Inesperada"]],
    ["Lightning Bolt", "11110000-0000-0000-0000-000000000008", ["Relâmpago", "Raio"]],
    ["Delver of Secrets // Insectile Aberration", "11110000-0000-0000-0000-000000000009",
     ["Sondador de Segredos // Aberração Insetoide"]],
]


def base():
    return Base(caminho_local="nao-usado.json", cartas=CARTAS)


# ---- nome exato: o que vem entre parênteses pode ser outra carta ---------------------------------

def test_suffixes():
    assert suffixes("Sorte Inesperada (Unexpected Windfall)") == ["Unexpected Windfall"]
    assert suffixes("Ilha (#266) (Foil)") == ["Foil", "#266"]
    assert suffixes("Sol Ring") == []


def test_nome_exato_nao_aceita_outra_carta_entre_parenteses():
    nomes_aceitos = {"windfall", "sorte inesperada"}
    assert matches_exact("Sorte Inesperada", nomes_aceitos)
    assert not matches_exact("Sorte Inesperada (Unexpected Windfall)", nomes_aceitos)
    assert matches_exact("Sorte Inesperada (Windfall)", nomes_aceitos)  # o nome dela mesma: aceita
    # a Jackpot escreve "PT (EN) / EN": já não batia antes
    assert not matches_exact("Sorte Inesperada (Unexpected Windfall) / Unexpected Windfall", nomes_aceitos)


def test_nome_exato_face_que_e_outra_carta(monkeypatch):
    # "Emeritus of Conflict // Lightning Bolt" é outra carta: a face de trás tem o nome do Lightning Bolt
    b = Base(caminho_local="nao-usado.json", cartas=CARTAS + [
        ["Emeritus of Conflict // Lightning Bolt", "11110000-0000-0000-0000-000000000010", []]])
    monkeypatch.setattr(nomes, "BASE", b)
    bolt = {"lightning bolt", "raio", "relampago"}
    assert matches_exact("Raio / Lightning Bolt", bolt)
    assert not matches_exact("Emeritus of Conflict // Lightning Bolt", bolt)
    assert not matches_exact("Emeritus of Conflict // Lightning Bolt (#123)", bolt)
    # buscando o Emeritus: a carta dele sim, o Lightning Bolt comum não
    emeritus = {"emeritus of conflict // lightning bolt", "emeritus of conflict", "lightning bolt"}
    assert matches_exact("Emeritus of Conflict // Lightning Bolt", emeritus)
    assert matches_exact("Emeritus of Conflict", emeritus)
    assert not matches_exact("Lightning Bolt", emeritus)
    assert not matches_exact("Raio / Lightning Bolt", emeritus)
    # face que não é carta sozinha continua valendo (duas faces de verdade)
    delver = {"delver of secrets // insectile aberration", "delver of secrets", "insectile aberration",
              "sondador de segredos // aberracao insetoide", "sondador de segredos"}
    assert matches_exact("Sondador de Segredos // Aberração Insetoide / Delver of Secrets // Insectile Aberration",
                         delver)
    assert matches_exact("Delver of Secrets", delver)
    assert matches_exact("Insectile Aberration", delver)
    assert b.carta_sozinha("Raio") and b.carta_sozinha("lightning bolt")
    assert not b.carta_sozinha("Emeritus of Conflict") and not b.carta_sozinha("Delver of Secrets")


def test_nome_exato_continua_aceitando_detalhes_entre_parenteses():
    assert matches_exact("Anel Solar (Human)", {"sol ring", "anel solar"})
    assert matches_exact("Ilha (#266) (Foil)", {"island", "ilha"})


# ---- autocompletar --------------------------------------------------------------------------------

def test_sugerir_comeco_antes_do_meio():
    s = base().sugerir("omnath")
    assert [x["en"] for x in s] == ["Omnath, Locus of Mana", "Omnath, Locus of Rage",
                                    "Omnath, Locus of the Roil", "Henrika Domnathi"]
    assert s[0]["pt"] == "Omnath, Locus de Mana"
    assert s[0]["img"] == "https://cards.scryfall.io/small/front/1/1/11110000-0000-0000-0000-000000000001.jpg"
    assert s[3]["pt"] == ""  # sem nome em português


def test_sugerir_em_portugues_sem_acento_e_por_palavras():
    assert [x["en"] for x in base().sugerir("anel")] == ["Sol Ring"]
    s = base().sugerir("furia")
    assert s[0]["en"] == "Omnath, Locus of Rage" and s[0]["pt"] == "Omnath, Locus de Fúria"
    assert [x["en"] for x in base().sugerir("locus mana")] == ["Omnath, Locus of Mana"]
    assert base().sugerir("raio")[0]["pt"] == "Raio"  # mostra o nome em português que bateu


def test_sugerir_cartas_de_duas_faces_pela_face():
    assert base().sugerir("insectile")[0]["en"] == "Delver of Secrets // Insectile Aberration"


def test_sugerir_texto_curto_nao_sugere():
    assert base().sugerir("o") == []
    assert base().sugerir("") == []


def test_sugerir_limite():
    assert len(base().sugerir("o", n=2)) == 0
    assert len(base().sugerir("om", n=2)) == 2


# ---- você quis dizer ------------------------------------------------------------------------------

def test_parecidos_com_erro_de_digitacao():
    assert [x["en"] for x in base().parecidos("Windfsll")] == ["Windfall"]
    p = base().parecidos("anel solr")
    assert p and p[0]["en"] == "Sol Ring" and p[0]["pt"] == "Anel Solar"
    assert base().parecidos("Lightnig Bolt")[0]["en"] == "Lightning Bolt"


def test_parecidos_parte_do_nome_com_erro():
    assert base().parecidos("omanth, locus")[0]["en"].startswith("Omnath, Locus")


def test_parecidos_nao_sugere_quando_o_texto_esta_num_nome():
    assert base().parecidos("Windfal") == []       # parte de um nome: o autocompletar já mostra
    assert base().parecidos("Sol Ring") == []       # nome certo
    assert base().parecidos("xyzwq") == []          # nada parecido


def test_quis_dizer_da_lista_colada():
    b = base()
    assert [x["en"] for x in b.quis_dizer("Lightnig Bolt")] == ["Lightning Bolt"]  # erro de digitação
    assert [x["en"] for x in b.quis_dizer("Continue")] == []
    assert [x["en"] for x in b.quis_dizer("Windfal")] == ["Windfall", "Unexpected Windfall"]  # parte do nome
    assert [x["en"] for x in b.quis_dizer("omnath")][:2] == ["Omnath, Locus of Mana", "Omnath, Locus of Rage"]
    assert b.quis_dizer("Sol Ring") == [] and b.quis_dizer("anel solar") == []  # carta certa
    assert b.quis_dizer("Insectile Aberration") == []  # uma face
    assert b.quis_dizer("xyzwq") == []


def test_quis_dizer_guarda_o_resultado(monkeypatch):
    b = base()
    assert b.quis_dizer("Lightnig Bolt")
    monkeypatch.setattr(b, "parecidos", lambda *a: 1 / 0)  # a lista é lida de novo a cada tecla
    assert b.quis_dizer("lightnig bolt")[0]["en"] == "Lightning Bolt"


def test_quis_dizer_sem_a_base():
    assert Base(caminho_base="nao-existe.jsonl", caminho_local="nao-existe.json").quis_dizer("Lightnig Bolt") == []


def test_eh_carta():
    b = base()
    assert b.eh_carta("Unexpected Windfall") and b.eh_carta("sorte inesperada")
    assert b.eh_carta("Insectile Aberration")  # uma face
    assert not b.eh_carta("Foil") and not b.eh_carta("#266")


# ---- base em arquivo e cartas novas ---------------------------------------------------------------

def escrever_base(caminho, gerado="2026-11-01"):
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(json.dumps({"versao": 1, "gerado": gerado}) + "\n")
        for c in CARTAS[:2]:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")


class Resposta:
    def __init__(self, status, dados=None):
        self.status_code, self._dados = status, dados

    def json(self):
        return self._dados


def test_carrega_base_e_cartas_novas_guardadas(tmp_path):
    escrever_base(tmp_path / "nomes.jsonl")
    with open(tmp_path / "nomes.json", "w", encoding="utf-8") as f:
        json.dump({"versao": 1, "verificado": 0, "cartas": [
            ["Carta Nova", "22220000-0000-0000-0000-000000000001", ["Carta Nova PT"]],
            ["Omnath, Locus of Mana", "outra-imagem", ["Omnath, Lócus de Mana"]]]}, f)
    b = Base(caminho_base=str(tmp_path / "nomes.jsonl"), caminho_local=str(tmp_path / "nomes.json"))
    assert b.gerado == "" and b.cartas is None  # só carrega quando precisa
    assert b.sugerir("carta nova pt")[0]["en"] == "Carta Nova"
    assert b.gerado == "2026-11-01"
    # quem já estava mantém a imagem e ganha o nome em português novo
    assert b.cartas["Omnath, Locus of Mana"] == ["11110000-0000-0000-0000-000000000001",
                                                 ["Omnath, Locus de Mana", "Omnath, Lócus de Mana"]]


def test_sem_arquivo_nao_quebra(tmp_path):
    b = Base(caminho_base=str(tmp_path / "nao-tem.jsonl"), caminho_local=str(tmp_path / "nomes.json"))
    assert b.sugerir("omnath") == [] and b.parecidos("omnth") == [] and not b.eh_carta("Sol Ring")


def test_atualizar_procura_cartas_novas_uma_vez_por_semana(tmp_path):
    escrever_base(tmp_path / "nomes.jsonl", gerado="2026-11-20")
    agora = [1_800_000_000.0]
    b = Base(caminho_base=str(tmp_path / "nomes.jsonl"), caminho_local=str(tmp_path / "nomes.json"),
             agora=lambda: agora[0])
    pedidos = []

    def consultar(path, params, urgente=True):
        pedidos.append((path, dict(params), urgente))
        if params["q"].startswith("date>="):
            if params["page"] == 1:
                return Resposta(200, {"has_more": True, "data": [
                    {"name": "Carta Nova", "id": "33330000-0000-0000-0000-000000000001", "games": ["paper"],
                     "layout": "normal"},
                    {"name": "Ficha Nova", "id": "x", "games": ["paper"], "layout": "token"},
                    {"name": "Omnath, Locus of Mana", "id": "reimpressao", "games": ["paper"], "layout": "normal"}]})
            return Resposta(200, {"has_more": False, "data": [
                {"name": "Outra Nova", "id": "33330000-0000-0000-0000-000000000002", "games": ["paper"]}]})
        return Resposta(200, {"has_more": False, "data": [
            {"name": "Carta Nova", "printed_name": "Carta Novinha"},
            {"name": "Omnath, Locus of Rage", "printed_name": "Omnath, Lócus da Fúria"},
            {"name": "Omnath, Locus of Mana", "printed_name": "Omnath, Locus de Mana"}]})  # já conhecido

    assert b.atualizar(consultar)
    assert [p[1]["q"] for p in pedidos] == ["date>=2026-11-06 game:paper"] * 2 + ["lang:pt date>=2026-11-06 game:paper"]
    assert all(not p[2] for p in pedidos)  # sem pressa: as consultas da tela passam na frente
    assert b.sugerir("carta novinha")[0]["en"] == "Carta Nova"
    assert b.sugerir("outra nova")[0]["en"] == "Outra Nova"
    assert b.sugerir("ficha nova") == []
    assert b.cartas["Omnath, Locus of Mana"][0] == "11110000-0000-0000-0000-000000000001"
    assert b.sugerir("lócus da fúria")[0]["en"] == "Omnath, Locus of Rage"
    guardado = json.loads((tmp_path / "nomes.json").read_text(encoding="utf-8"))
    assert [c[0] for c in guardado["cartas"]] == ["Carta Nova", "Omnath, Locus of Rage", "Outra Nova"]

    # antes de uma semana, não procura de novo
    pedidos.clear()
    agora[0] += 6 * 86400
    assert not b.atualizar(consultar) and pedidos == []
    # depois, procura desde a última vez (menos a folga) e mantém o que já tinha
    agora[0] += 2 * 86400
    b2 = Base(caminho_base=str(tmp_path / "nomes.jsonl"), caminho_local=str(tmp_path / "nomes.json"),
              agora=lambda: agora[0])
    assert b2.sugerir("carta novinha")[0]["en"] == "Carta Nova"
    assert b2.atualizar(consultar)
    ate = guardado["ate"]
    import datetime
    desde = (datetime.date.fromisoformat(ate) - datetime.timedelta(days=nomes.NOMES_MARGEM)).isoformat()
    assert pedidos[0][1]["q"] == f"date>={desde} game:paper"


def test_atualizar_com_falha_tenta_de_novo_depois(tmp_path):
    escrever_base(tmp_path / "nomes.jsonl")
    b = Base(caminho_base=str(tmp_path / "nomes.jsonl"), caminho_local=str(tmp_path / "nomes.json"))

    def sem_internet(path, params, urgente=True):
        raise OSError("sem internet")

    assert not b.atualizar(sem_internet)
    assert not (tmp_path / "nomes.json").exists()
    assert b.precisa_atualizar()
    assert not b.atualizar(lambda *a, **k: Resposta(429, {}))
    assert b.precisa_atualizar()


def test_atualizar_sem_cartas_novas(tmp_path):
    escrever_base(tmp_path / "nomes.jsonl")
    b = Base(caminho_base=str(tmp_path / "nomes.jsonl"), caminho_local=str(tmp_path / "nomes.json"))
    assert b.atualizar(lambda *a, **k: Resposta(404, {}))
    assert not b.precisa_atualizar()
    assert len(b.cartas) == 2


def test_parecidos_parte_do_nome_sugere_so_a_parte_corrigida():
    assert [x["en"] for x in base().parecidos("omnth")] == ["Omnath"]


# ---- nome em inglês ao lado do nome da loja -------------------------------------------------------

def test_nome_em_ingles_ao_lado_do_portugues():
    b = base()
    assert b.nome_em_ingles("Anel Solar") == "Sol Ring"
    assert b.nome_em_ingles("Anel Solar (Human)") == "Sol Ring"
    assert b.nome_em_ingles("Relâmpago (Art Card)") == "Lightning Bolt"
    assert b.nome_em_ingles("Sondador de Segredos") == "Delver of Secrets // Insectile Aberration"  # uma face


def test_nome_em_ingles_vazio_quando_ja_esta_escrito():
    b = base()
    assert b.nome_em_ingles("Sol Ring") == ""                                    # já em inglês
    assert b.nome_em_ingles("Anel Solar / Sol Ring") == ""                       # a loja escreveu os dois
    assert b.nome_em_ingles("Sorte Inesperada (Unexpected Windfall)") == ""      # idem, entre parênteses
    assert b.nome_em_ingles("Carta Que Não Existe") == ""


def test_nome_em_ingles_de_nome_repetido_em_portugues():
    b = base()
    assert b.nome_em_ingles("Sorte Inesperada", {"windfall"}) == "Windfall"     # a carta buscada
    assert b.nome_em_ingles("Sorte Inesperada") == "Unexpected Windfall ou Windfall"


def test_resultado_traz_o_nome_em_ingles():
    from buscador.modelos import Item
    from buscador.web import serializar

    assert serializar.item(Item(name="Sorte Inesperada", price=None, url="u"), carta="Windfall")["en"] == "Windfall"
    assert serializar.item(Item(name="Anel Solar", price=None, url="u"))["en"] == "Sol Ring"
    assert serializar.item(Item(name="Sol Ring", price=None, url="u"))["en"] == ""
