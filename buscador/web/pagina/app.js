"use strict";
/* Tela do BuscaCartas do Boteco. O Python (buscador/web/ponte.py) faz as buscas; aqui só se
   desenha a tela e se guarda o estado dela (o que está aberto, histórico Voltar/Avançar).
   Acontecimentos da busca chegam por app.evento(tipo, sid, dados); os de uma busca antiga
   (sid diferente) são ignorados. */

const $ = (id) => document.getElementById(id);
const api = () => window.pywebview.api;
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const dinheiro = (v) => (v == null ? "—" : new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(v));
const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;
const norm = (s) => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/\s+/g, " ").trim();
const clonar = (o) => JSON.parse(JSON.stringify(o));
// "8 s", "2 min 05 s"
function duracaoTexto(seg) {
  const s = Math.max(1, Math.round(seg));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
}
function linhaDuracao() {
  return tela.duracao ? [{ texto: `⏱ Busca completa em ${duracaoTexto(tela.duracao)}.`, tipo: "tempo" }] : [];
}
// "A", "A e B", "A, B e C" (ou "A, B ou C")
function juntarNomes(nomes, conjuncao = "e") {
  return nomes.length < 2 ? nomes.join("") : `${nomes.slice(0, -1).join(", ")} ${conjuncao} ${nomes[nomes.length - 1]}`;
}
// botão "LigaMagic ↗": abre a página da carta no navegador, para comparar preços (o programa não lê esse site)
function botaoLiga(url) {
  return url ? `<button class="abrir liga" data-abrir="${esc(url)}" title="Ver esta carta na LigaMagic, no navegador, para comparar preços">LigaMagic ↗</button>` : "";
}
// A oferta é da edição pedida? ed: {codigos, nomes} (edicao.py). Pelo código do ícone da loja (quase sempre
// o mesmo do Scryfall) ou, se a loja escreve o nome em inglês, pelo nome ("Doctor Who (Surge Foil)" vale).
function daEdicao(o, ed) {
  if (!ed) return false;
  if (o.edicao_cod && ed.codigos.includes(String(o.edicao_cod).toLowerCase())) return true;
  const nome = String(o.edicao || "").replace(/[’‘´`]/g, "'");
  return Boolean(nome) && [nome, nome.replace(/(\s*\([^)]*\))+\s*$/, "")].some((n) => ed.nomes.includes(norm(n)));
}
// a edição pedida primeiro; dentro de cada grupo, a ordem que já estava
const pedidaPrimeiro = (ofertas, ed) => (ed ? [...ofertas.filter((o) => daEdicao(o, ed)), ...ofertas.filter((o) => !daEdicao(o, ed))] : ofertas);
// etiqueta com o código da edição pedida, ao lado do nome da carta (lista) ou no item (busca)
const etiquetaEdicao = (ed) => (ed ? `<span class="ed-pedida" title="Edição pedida: as ofertas dela vêm primeiro">${esc(ed.texto)}</span>` : "");

// cores e logo da loja nas comandas: {logo (html), estilo (variáveis --cor-loja e --cor-loja2)}
const corValida = (c) => /^#[0-9a-f]{6}$/i.test(c || "");
const corDaLoja = (l) => (corValida(l.cor) ? l.cor : "#6b7280");
function visualDaLoja(l) {
  const cor = corDaLoja(l);                          // cor da loja: faixa, fundo e botões
  const cor2 = corValida(l.cor2) ? l.cor2 : cor;     // segunda cor da logo (Deckmaster: amarelo)
  const logo = /^https:\/\/[^\s"'<>]+\.(jpg|jpeg|png|gif|webp|svg)$/i.test(l.logo || "")
    ? `<img class="logo" src="${esc(l.logo)}" alt="" onerror="this.remove()">` : "";
  return { logo, estilo: `--cor-loja:${cor};--cor-loja2:${cor2}` };
}
// lojas que pediram a verificação de segurança do site (lidas pelo navegador do programa, mais devagar)
function linhaVerificacao() {
  // a que pediu um tempo ou não carregou já diz isso na comanda: não há mais verificação nenhuma
  const nomes = (tela.verificadas || []).map((u) => tela.res[u]).filter((r) => r && !["limite", "travou"].includes(r.msg))
    .map((r) => r.loja.nome);
  if (!nomes.length) return [];
  return [{ texto: `🛡 ${juntarNomes(nomes)} ${nomes.length === 1 ? "pediu" : "pediram"} uma verificação de segurança do site: `
    + "a leitura vai pelo navegador do programa e demora um pouco mais.", tipo: "dica" }];
}

function idade(seg) {
  let m = Math.floor(seg / 60);
  if (m < 60) return `há ${m} min`;
  const h = Math.floor(m / 60); m %= 60;
  return `há ${h} h` + (m ? ` ${m} min` : "");
}

let cfg = { itens_por_loja: 8, historico_max: 10, velho_depois: 1800, auto_max: 10 };
let lojas = [];
let historico = [];
let avancar = [];
let tela = novaTela();
let tutorialAtivo = false;
let idiomaNome = "pt";  // nome da carta em destaque: "pt" (como a loja escreve) ou "en" (botão "Nome das cartas")  // o tutorial (tutorial.js) está mostrando a busca de exemplo

function novaTela() {
  return {
    sid: 0, carta: "", liga: "", exato: false, nomes: null, nomesOk: true, tempo: Date.now(),
    edicao: null,  // edição pedida ("Sol Ring (CMM)"): {codigos, nomes, texto} (edicao.py); null = qualquer uma
    inicio: Date.now(), duracao: 0,  // quanto a busca levou até terminar (segundos; 0 = não terminou)
    verificadas: [],  // lojas que pediram a verificação de segurança do site (url)
    ordem: [], res: {}, pendentes: 0, lojasTotal: 0, lojasFeitas: 0,
    autoAtivo: 0, autoTotal: 0, autoFeito: 0, carregando: {}, aviso: "", liberaEm: 0, bloqueio: "",
    abertos: {}, fechadas: {}, expandidas: {}, recolhido: false, detalhes: {},
    lista: null,  // busca de uma lista inteira (lista.js)
    parecidos: [],  // "Você quis dizer" (sugestoes.js)
  };
}

/* ---------------- lojas (coluna da esquerda) ---------------- */
function desenharLojas() {
  $("lojas").innerHTML = lojas.map((l, i) => `
    <div class="loja${l.marcada ? "" : " off"}" data-i="${i}" title="${esc(l.url)}" draggable="true">
      <span class="alca" title="Arraste para mudar a ordem">⠿</span>
      <span class="chave"></span><span class="nome">${esc(l.nome)}</span>
      ${l.padrao ? "" : `<button class="remover" data-remover="${i}" title="Remover esta loja">✕</button>`}
    </div>`).join("");
}
$("lojas").addEventListener("click", async (e) => {
  const rem = e.target.closest("[data-remover]");
  if (rem) {
    const l = lojas[+rem.dataset.remover];
    const sim = await perguntar(`Remover a loja ${l.nome}?`,
      "Ela sai da lista e deixa de ser pesquisada. Para voltar a usá-la, é só adicioná-la de novo em “+ Adicionar loja”.",
      "Remover", true);
    if (sim) { lojas = await api().remover_loja(l.url); desenharLojas(); }
    return;
  }
  const el = e.target.closest(".loja");
  if (!el) return;
  const l = lojas[+el.dataset.i];
  l.marcada = !l.marcada;
  desenharLojas();
  lojas = await api().marcar_lojas({ [l.url]: l.marcada });
});
// arrastar uma loja para mudar a ordem (vale para as próximas buscas)
let arrastando = null;
$("lojas").addEventListener("dragstart", (e) => {
  const el = e.target.closest(".loja");
  if (!el) return;
  arrastando = +el.dataset.i;
  el.classList.add("arrastando");
  e.dataTransfer.effectAllowed = "move";
  e.dataTransfer.setData("text/plain", "");
});
function limparMarcas() {
  document.querySelectorAll(".loja.antes, .loja.depois").forEach((x) => x.classList.remove("antes", "depois"));
}
function destino(e) {
  const el = e.target.closest(".loja");
  if (!el) return null;
  const r = el.getBoundingClientRect();
  return { el, i: +el.dataset.i, depois: e.clientY > r.top + r.height / 2 };
}
$("lojas").addEventListener("dragover", (e) => {
  if (arrastando === null) return;
  e.preventDefault();
  const d = destino(e);
  limparMarcas();
  if (d && d.i !== arrastando) d.el.classList.add(d.depois ? "depois" : "antes");
});
$("lojas").addEventListener("drop", async (e) => {
  e.preventDefault();
  const d = destino(e);
  limparMarcas();
  if (arrastando === null || !d || d.i === arrastando) return;
  const [loja] = lojas.splice(arrastando, 1);
  let para = d.i + (d.depois ? 1 : 0);
  if (arrastando < para) para -= 1;
  lojas.splice(para, 0, loja);
  arrastando = null;
  desenharLojas();
  lojas = await api().ordenar_lojas(lojas.map((l) => l.url));
  desenharLojas();
});
$("lojas").addEventListener("dragend", () => {
  arrastando = null;
  limparMarcas();
  document.querySelectorAll(".loja.arrastando").forEach((x) => x.classList.remove("arrastando"));
});

async function marcarTodas(valor) {
  const m = {};
  lojas.forEach((l) => { l.marcada = valor; m[l.url] = valor; });
  desenharLojas();
  lojas = await api().marcar_lojas(m);
}
$("todas").onclick = () => marcarTodas(true);
$("nenhuma").onclick = () => marcarTodas(false);

/* janela de pergunta (no lugar do confirm() do navegador, que mostra "127.0.0.1 diz") */
let respostaPergunta = null;
function perguntar(titulo, texto, sim, perigo = false) {
  $("pergunta-titulo").textContent = titulo;
  $("pergunta-texto").textContent = texto;
  $("pergunta-sim").textContent = sim;
  $("pergunta-sim").classList.toggle("perigo", perigo);
  $("pergunta").hidden = false;
  $("pergunta-nao").focus();  // o padrão é não fazer nada
  return new Promise((resolve) => { respostaPergunta = resolve; });
}
function responder(valor) {
  if ($("pergunta").hidden) return;
  $("pergunta").hidden = true;
  const r = respostaPergunta; respostaPergunta = null;
  if (r) r(valor);
}
$("pergunta-sim").onclick = () => responder(true);
$("pergunta-nao").onclick = () => responder(false);
$("pergunta").addEventListener("mousedown", (e) => { if (e.target === $("pergunta")) responder(false); });

// confere, enquanto a pessoa digita, se parece o endereço de um site (o Python confere de novo e abre o site)
function pareceLink(texto) {
  const t = texto.trim().replace(/^https?:\/\//i, "").split(/[/?#]/)[0].toLowerCase();
  return /^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}(:\d+)?$/.test(t);
}
$("loja-link").addEventListener("input", () => {
  const v = $("loja-link").value;
  const ok = pareceLink(v);
  $("adicionar-loja").disabled = !ok;
  $("loja-erro").textContent = v.trim() && !ok ? "Isso ainda não parece o link de um site. Exemplo: www.minhaloja.com.br" : "";
});

function abrirModal() {
  $("loja-link").value = ""; $("loja-nome").value = ""; $("loja-erro").textContent = "";
  $("adicionar-loja").disabled = true; $("adicionar-loja").textContent = "Adicionar";
  $("modal").hidden = false;
  $("loja-link").focus();
}
function fecharModal() { $("modal").hidden = true; }
$("adicionar").onclick = abrirModal;
$("cancelar-loja").onclick = fecharModal;
$("modal").addEventListener("mousedown", (e) => { if (e.target === $("modal")) fecharModal(); });
$("form-loja").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!pareceLink($("loja-link").value)) return;
  $("adicionar-loja").disabled = true; $("adicionar-loja").textContent = "Conferindo o site…";
  const r = await api().adicionar_loja($("loja-link").value, $("loja-nome").value);
  $("adicionar-loja").disabled = false; $("adicionar-loja").textContent = "Adicionar";
  if (r.erro) { $("loja-erro").textContent = r.erro; return; }
  lojas = r.lojas; desenharLojas(); fecharModal();
});

/* ---------------- campo e botões ---------------- */
function avisar(msg, alerta = true) {
  $("resumo").textContent = msg;
  $("resumo").classList.toggle("alerta", alerta);
}
// rodapé em linhas separadas: [{texto, tipo: "principal" | "aviso" | "dica", contagem?}]
function avisarLinhas(linhas) {
  const resumo = $("resumo");
  resumo.classList.remove("alerta");
  resumo.replaceChildren(...linhas.map((l) => {
    const div = document.createElement("div");
    div.className = `linha-${l.tipo}`;
    div.append(l.texto);
    if (l.contagem) {  // "… em <8> s": o número é atualizado pelo relógio da pausa
      const n = document.createElement("span");
      n.className = "contagem";
      n.textContent = l.contagem;
      div.append(n, " s.");
    }
    if (l.liga) div.insertAdjacentHTML("beforeend", ` ${botaoLiga(l.liga)}`);  // nenhuma loja tem a carta
    return div;
  }));
}
async function colar() {
  let nome = await api().colar();
  if (nome === null) {  // fora do Windows: tenta pela área de transferência do navegador
    try { nome = await api().limpar_nome(await navigator.clipboard.readText()); } catch { nome = ""; }
  }
  $("carta").focus();
  if (!nome) { avisar("Não há texto copiado. Copie o nome da carta e clique em “📋 Colar nome”."); return; }
  $("carta").value = nome;
  avisar(`Colado: “${nome}”. Aperte Enter ou clique em Buscar.`, false);
}
$("colar").onclick = colar;
$("colar").addEventListener("keydown", (e) => {
  // com o foco no botão: Ctrl+V cola; digitar uma letra leva o texto para o campo
  if (e.ctrlKey && e.key.toLowerCase() === "v") { e.preventDefault(); colar(); return; }
  if (e.ctrlKey || e.altKey || e.metaKey) return;
  if (e.key.length === 1 && e.key !== " ") {
    e.preventDefault();
    $("carta").value = e.key;
    $("carta").focus();
  }
});
// ao voltar para o programa (Alt+Tab), o foco vai para "Colar nome": Enter cola, Enter de novo busca
// (a dica que explica isso só aparece ao passar o mouse no botão). O foco muda já na SAÍDA da janela:
// assim, ao voltar, ele aparece direto no botão, sem passar pelo campo. Clicar no campo ao voltar foca o campo.
window.addEventListener("blur", () => {
  if (!$("modal").hidden || !$("pergunta").hidden || !$("janela-lista").hidden) return;
  if (document.activeElement !== $("colar")) $("colar").focus({ preventScroll: true });
});

$("buscar").onclick = () => buscar();
$("carta").addEventListener("keydown", (e) => { if (e.key === "Enter" && !sugestaoEnter()) buscar(); });
$("navegador").onclick = () => {
  const carta = $("carta").value.trim();
  if (!carta) { avisar("Digite o nome da carta."); return; }
  if (!lojas.some((l) => l.marcada)) { avisar("Marque ao menos uma loja."); return; }
  api().abrir_lojas(carta);
};
$("auto").addEventListener("change", async () => { $("auto").value = await api().salvar_auto_limite($("auto").value); });
$("exato").addEventListener("change", aoMarcarExato);
$("recolher").onclick = alternarRecolher;
$("voltar").onclick = () => navegar(historico, avancar);
$("avancar").onclick = () => navegar(avancar, historico);
document.addEventListener("keydown", (e) => {
  if (e.altKey && e.key === "ArrowLeft") { e.preventDefault(); navegar(historico, avancar); }
  if (e.altKey && e.key === "ArrowRight") { e.preventDefault(); navegar(avancar, historico); }
  if (e.key === "Escape" && !$("pergunta").hidden) responder(false);
  else if (e.key === "Escape" && !$("modal").hidden) fecharModal();
  else if (e.key === "Escape" && !$("janela-lista").hidden) fecharJanelaLista();
});
$("resumo").addEventListener("click", (e) => {
  const b = e.target.closest(".abrir");
  if (b) abrirUmaVez(b.dataset.abrir);
});
$("abrir-achadas").onclick = () => {
  const urls = tela.ordem.map((u) => tela.res[u]).filter((r) => r && (temCarta(r) || ["blocked", "unknown", "error"].includes(r.status)))
    .map((r) => r.url_busca);
  if (urls.length) api().abrir(urls);
};

/* ---------------- busca ---------------- */
function telaCompleta() { return Boolean(tela.carta && tela.ordem.length && tela.pendentes === 0); }

function guardarNoHistorico(novaCarta) {
  if (!telaCompleta() || norm(novaCarta) === norm(tela.carta)) return;  // repetir a mesma busca só atualiza
  historico.push(clonar(tela));
  historico.splice(0, Math.max(0, historico.length - cfg.historico_max));
  avancar = [];
}

async function buscar(semHistorico = false) {
  const carta = $("carta").value;
  if (!semHistorico) guardarNoHistorico(carta.trim());
  fecharSugestoes();
  const r = await api().buscar(carta, $("exato").checked, $("auto").value);
  if (r.erro === "sem_bibliotecas") {
    if (await perguntar("Faltam bibliotecas",
      "Para ler os resultados aqui dentro é preciso instalar: pip install requests beautifulsoup4. Quer abrir as buscas no navegador por enquanto?",
      "Abrir no navegador")) {
      api().abrir_lojas(carta);
    }
    return;
  }
  if (r.erro) { avisar(r.erro); return; }
  tela = novaTela();
  tela.sid = r.sid;
  tela.carta = r.carta;
  tela.liga = r.liga || "";  // "LigaMagic ↗" no resumo, quando nenhuma loja tem a carta
  tela.edicao = r.edicao || null;
  tela.exato = $("exato").checked;
  tela.lojasTotal = tela.pendentes = r.lojas.length;
  for (const l of r.lojas) {
    tela.ordem.push(l.url);
    tela.res[l.url] = { loja: { nome: l.nome, url: l.url, cor: l.cor, cor2: l.cor2, logo: l.logo, padrao: l.padrao }, url_busca: l.url_busca, status: "buscando", msg: "", itens: [] };
  }
  $("carta").value = r.carta;
  procurarParecidos(r.sid, r.carta);
  textoRecolher(false);
  atualizarNavegacao();
  desenhar();
  avisar(`Buscando “${r.carta}” em ${plural(r.lojas.length, "loja", "lojas")}…`, false);
  assumirSid(r.sid);
}

/* Acontecimentos que chegam antes de a página saber o sid da busca: o Scryfall responde na hora o
   que está guardado no disco, e o "names" podia chegar antes de buscar() receber o sid e ser jogado
   fora (o "Apenas nome exato" marcado não escondia nada). Ficam guardados até a tela assumir a busca. */
let sidConhecido = 0;
let adiantados = [];
function assumirSid(sid) {
  sidConhecido = Math.max(sidConhecido, sid);
  const meus = adiantados.filter((a) => a[1] === sid);
  adiantados = adiantados.filter((a) => a[1] > sid);
  meus.forEach(([tipo, s, dados]) => app.evento(tipo, s, dados));
}

function itemDe(lojaUrl, itemUrl) {
  const r = tela.res[lojaUrl];
  return r ? r.itens.find((i) => i.url === itemUrl) : null;
}

const app = {
  evento(tipo, sid, dados) {
    if (sid > sidConhecido) {  // busca que a página ainda não recebeu (ver assumirSid)
      adiantados.push([tipo, sid, dados]);
      adiantados.splice(0, Math.max(0, adiantados.length - 500));
      return;
    }
    if (sid !== tela.sid) return;
    if (tipo.startsWith("lista")) {
      eventoLista(tipo, dados);
    } else if (tipo === "result") {
      tela.res[dados.loja.url] = dados;
      tela.pendentes = Math.max(0, tela.pendentes - 1);
      tela.lojasFeitas += 1;
    } else if (tipo === "verificando") {
      const r = tela.res[dados];
      if (r && r.status === "buscando") r.status = "verificando";
      tela.verificadas = tela.verificadas || [];
      if (!tela.verificadas.includes(dados)) tela.verificadas.push(dados);
    } else if (tipo === "names") {
      aplicarNomes(tela, dados);
    } else if (tipo === "offers") {
      const [lojaUrl, itemUrl, ofertas] = dados;
      const it = itemDe(lojaUrl, itemUrl);
      if (it) it.ofertas = ofertas;
    } else if (tipo === "autostart") {
      const [, urls] = dados;
      tela.autoAtivo += 1; tela.autoTotal += urls.length;
      urls.forEach((u) => { tela.carregando[u] = true; });
    } else if (tipo === "autostep") {
      tela.autoFeito += 1;
      delete tela.carregando[dados[1]];
    } else if (tipo === "autoend") {
      const [, resto] = dados;
      tela.autoAtivo = Math.max(0, tela.autoAtivo - 1);
      tela.autoFeito += resto.length;
      resto.forEach((u) => delete tela.carregando[u]);
    } else if (tipo === "autostop") {
      tela.bloqueio = dados.loja;  // o rodapé mostra o aviso, com a contagem
      pausar(dados.pausa);
    }
    if (!tela.duracao && tela.pendentes === 0 && tela.autoAtivo === 0) tela.duracao = (Date.now() - tela.inicio) / 1000;
    desenhar();
  },
};
window.app = app;

function aplicarNomes(t, dados) {
  t.nomes = dados.nomes;
  t.nomesOk = dados.ok;
  for (const [url, marcas] of Object.entries(dados.marcas || {})) {
    const r = t.res[url];
    if (r) r.itens.forEach((it, i) => { it.exato = marcas[i]; });
  }
}

async function aoMarcarExato() {
  tela.exato = $("exato").checked;
  if (tela.exato && tela.nomes === null && tela.ordem.length) {
    desenhar();
    avisar("Consultando o Scryfall para reconhecer o nome exato…", false);
    const t = tela;
    const itens = {};
    t.ordem.forEach((u) => { if (t.res[u]) itens[u] = t.res[u].itens.map((i) => i.nome); });
    const dados = await api().nomes_exatos(t.carta, itens);
    aplicarNomes(t, dados);
    if (t !== tela) return;
  }
  desenhar();
}

/* ---------------- o que aparece de cada loja ---------------- */
function visiveis(r) {
  if (tela.exato && tela.nomes) return r.itens.filter((i) => i.exato === true);
  return r.itens;
}
function temCarta(r) { return r.status === "found" && visiveis(r).length > 0; }
const chave = (lojaUrl, itemUrl) => `${lojaUrl}|${itemUrl}`;

function textoStatus(r) {
  const itens = visiveis(r);
  switch (r.status) {
    case "buscando": return ["buscando", '<span class="girando"></span>Buscando…'];
    case "verificando": return ["buscando", '<span class="girando"></span>O site pediu uma verificação: lendo pelo navegador do programa…'];
    case "found":
      if (itens.length) return ["found", `✓ Encontrada · ${plural(itens.length, "resultado", "resultados")}`];
      return ["exato", `Nenhum com o nome exato (${r.itens.length} parecidos escondidos)`];
    case "soldout": return ["soldout", "Cadastrada, mas indisponível"];
    case "none": return ["none", "Não encontrada"];
    case "blocked": return ["blocked", {
      verificacao: "⚠ Verificação do site não concluída: busque de novo ou abra no navegador",
      limite: "⚠ A loja pediu um tempo: espere uns 30 segundos e busque de novo",
      travou: "⚠ A página da loja não carregou: busque de novo ou abra no navegador",
    }[r.msg] || "⚠ A loja bloqueou a leitura: tente novamente em alguns segundos ou abra no navegador"];
    case "unknown": return ["unknown", r.loja.padrao ? "⚠ Não consegui ler: abra no navegador"
      : "⚠ Não consegui ler os resultados: confira se o link da loja está certo ou abra no navegador"];
    default: return ["error", (r.loja.padrao ? "⚠ Não consegui acessar o site: abra no navegador"
      : "⚠ Não consegui acessar o site: confira se o link da loja está certo") + (r.msg ? ` (${esc(r.msg.slice(0, 70))})` : "")];
  }
}

function qualidade(q) {
  const cls = ["M", "NM", "SP", "MP", "HP", "D"].includes(q) ? q : "outro";
  return q ? `<span class="etq q-${cls}">${esc(q)}</span>` : "";
}

const COLUNAS = '<colgroup><col class="c-edicao"><col class="c-idioma"><col class="c-qual"><col class="c-estoque"><col class="c-extras"><col class="c-preco"></colgroup>';

/* ---------------- ordenar as edições pelas colunas ----------------
   Um clique no título ordena todas as tabelas por aquela coluna, do jeito mais útil primeiro (melhor
   estado, mais unidades, menor preço...); outro clique inverte; o terceiro volta ao normal (do menor
   para o maior preço, a ordem da loja). Vale até fechar o programa. Empate: fica a ordem da loja. */
const ORDEM_PADRAO = { col: "preco", inverso: false };
let ordenacao = { ...ORDEM_PADRAO };
const ESTADOS = ["M", "NM", "SP", "MP", "HP", "D"];
const textoExtras = (o) => [o.pre ? "Pré-venda" : "", o.extras || "", o.promo ? "Promoção" : ""].filter(Boolean).join(" ");
// cada coluna: título, valor para comparar (null = sem dado, sempre no fim) e como se lê a ordem
const ORDENAVEIS = {
  edicao: { titulo: "Edição", valor: (o) => norm(o.edicao) || null, ordem: ["por edição, de A a Z", "por edição, de Z a A"] },
  idioma: { titulo: "Idioma", valor: (o) => norm(o.idioma) || null, ordem: ["por idioma, de A a Z", "por idioma, de Z a A"] },
  qual: { titulo: "Estado", valor: (o) => (o.qualidade ? (ESTADOS.includes(o.qualidade) ? ESTADOS.indexOf(o.qualidade) : ESTADOS.length) : null),
    ordem: ["por estado, do melhor (M, NM) para o pior", "por estado, do pior para o melhor (M, NM)"] },
  estoque: { titulo: "Unid.", valor: (o) => (typeof o.estoque === "number" ? -o.estoque : null),
    ordem: ["por unidades, de quem tem mais para quem tem menos", "por unidades, de quem tem menos para quem tem mais"] },
  extras: { titulo: "Extras", valor: (o) => { const t = norm(textoExtras(o)); return t ? "0" + t : "1"; },
    ordem: ["por extras (Foil, promoção...) primeiro", "sem extras primeiro"] },
  preco: { titulo: "Preço", valor: (o) => (typeof o.preco === "number" ? o.preco : null),
    ordem: ["do menor para o maior preço", "do maior para o menor preço"] },
};
const ordemNormal = () => ordenacao.col === ORDEM_PADRAO.col && ordenacao.inverso === ORDEM_PADRAO.inverso;
const textoOrdem = () => ORDENAVEIS[ordenacao.col].ordem[ordenacao.inverso ? 1 : 0];

function ordenadas(ofertas) {
  if (ordemNormal()) return ofertas;  // já vêm da loja do menor para o maior preço
  const { valor } = ORDENAVEIS[ordenacao.col];
  const sinal = ordenacao.inverso ? -1 : 1;
  return ofertas.map((o, i) => ({ o, i, v: valor(o) })).sort((a, b) => {
    if (a.v === null || b.v === null) return (a.v === null) - (b.v === null) || a.i - b.i;  // sem dado: no fim
    const c = typeof a.v === "number" ? a.v - b.v : a.v.localeCompare(b.v, "pt-BR");
    return sinal * c || a.i - b.i;
  }).map((x) => x.o);
}

function cabecalhoOfertas() {
  const th = Object.entries(ORDENAVEIS).map(([col, c]) => {
    const ativa = ordenacao.col === col;
    const seta = ativa ? `<span class="seta-ordem">${ordenacao.inverso ? "▼" : "▲"}</span>` : "";
    const dica = ativa ? `Ordenado ${c.ordem[ordenacao.inverso ? 1 : 0]}. Clique para ${ordenacao.inverso ? "voltar à ordem normal" : "inverter"}.`
      : `Ordenar ${c.ordem[0]}`;
    return `<th class="th-${col}${ativa ? " ativa" : ""}" data-ordenar="${col}" title="${esc(dica)}">${c.titulo}${seta}</th>`;
  }).join("");
  return `<thead><tr>${th}</tr></thead>`;
}

function ordenarPor(col) {
  if (ordenacao.col !== col) ordenacao = { col, inverso: false };
  else if (!ordenacao.inverso) ordenacao = { col, inverso: true };
  else ordenacao = { ...ORDEM_PADRAO };
  desenhar();
}

// bandeira que a própria loja usa para o idioma (só imagens da web, nunca outro tipo de endereço)
function bandeira(url, idioma) {
  if (!/^https:\/\/[^\s"'<>]+\.(svg|png|gif|jpg)$/i.test(url || "")) return "";
  return `<img class="bandeira" src="${esc(url)}" alt="" title="${esc(idioma)}" onerror="this.remove()">`;
}

function linhaOferta(o, itemUrl, nomeDoItem, pedida = false) {
  const extras = [];
  if (o.pre) {
    const dica = o.pre_data ? `Pré-venda: envio previsto para ${esc(o.pre_data)}` : "Pré-venda";
    extras.push(`<span class="etq pre" title="${dica}">Pré-venda${o.pre_data ? " · " + esc(o.pre_data) : ""}</span>`);
  }
  if (o.extras) {
    const foil = /foil/i.test(o.extras);
    extras.push(`<span class="etq ${foil ? "foil" : "q-outro"}">${esc(o.extras.replace(/\s*,\s*/g, ", "))}</span>`);
  }
  if (o.promo) extras.push(`<span class="etq promo">-${o.promo}%</span>`);
  if (o.fotos) extras.push(`<span class="etq fotos" title="A loja tirou ${o.fotos === 1 ? "uma foto" : o.fotos + " fotos"} deste item.
Clique na linha para abrir a página na loja e ver.">📷 Fotos</span>`);
  if (o.obs) extras.push(`<span class="etq obs" title="Observação da loja:
${esc(o.obs)}">Contém obs.</span>`);
  const riscado = o.preco_original ? `<span class="riscado">${dinheiro(o.preco_original)}</span>` : "";
  const lang = o.idioma === "Português" ? "pt" : "en";
  // a arte aparece só com o mouse em cima do nome da edição (imagem da própria loja; senão, Scryfall)
  const nomeEdicao = `<span class="nome-arte" data-arte="${esc(nomeDoItem)}" data-edicao="${esc(o.edicao)}" data-codigo="${esc(o.edicao_cod || "")}" data-imagem="${esc(o.imagem || "")}">${esc(o.edicao)}</span>`;
  const marca = pedida ? '<span class="marca-pedida" title="Edição pedida">✓</span>' : "";
  return `<tr class="oferta${pedida ? " pedida" : ""}" data-abrir="${esc(itemUrl)}" title="Clique para abrir a página na loja">
    <td class="edicao">${marca}${nomeEdicao}</td>
    <td class="${lang}">${bandeira(o.bandeira, o.idioma)}${esc(o.idioma || "—")}</td>
    <td>${qualidade(o.qualidade)}</td>
    <td class="un">${o.estoque ?? "?"} un.</td>
    <td class="extras">${extras.join(" ")}</td>
    <td class="preco">${riscado}${dinheiro(o.preco)}</td></tr>`;
}

// nome do item; com o mouse em cima, a arte da carta (da edição mais barata, se as ofertas já foram lidas)
function nomeItem(it) {
  const img = (it.ofertas || []).map((o) => o.imagem).find(Boolean) || "";
  // a loja escreve o nome em português; o outro nome vem ao lado, menor (quem conhece a carta só por um deles).
  // Com "Inglês" em destaque, os detalhes entre parênteses da loja vão junto: "Sol Ring (Human)  Anel Solar"
  let principal = it.nome, segundo = it.en || "";
  if (idiomaNome === "en" && it.en) {
    const detalhes = (it.nome.match(/(\s*\([^)]*\))+\s*$/) || [""])[0];
    principal = it.en + detalhes;
    segundo = it.nome.slice(0, it.nome.length - detalhes.length).trim();
  }
  const outro = segundo ? `<span class="item-en" title="${idiomaNome === "en" ? "Nome na loja" : "Nome em inglês"}">${esc(segundo)}</span>` : "";
  return `<span class="item-nome nome-arte" data-arte="${esc(it.nome)}" data-imagem="${esc(img)}">${esc(principal)}</span>${outro}`;
}

/* ---------------- loja mais barata de cada carta ----------------
   ★ no item da loja com o menor preço daquela carta, comparando as lojas. A mesma carta pelo nome em inglês
   ("Anel Solar" numa loja e "Sol Ring" na outra). Só com os preços já carregados, sem pré-venda nem Art Card,
   e só quando ao menos duas lojas têm a carta com preço. Com a edição pedida ("Sol Ring (CMM)"), se alguma
   loja tem, só os preços dela contam. Nenhuma requisição: usa o que já está na tela. */
const ehArtCard = (nome) => /\bart (card|series)\b/.test(norm(nome));
function chaveDaCarta(it) {
  if (it.en) return norm(it.en);
  const lados = String(it.nome || "").replace(/(\s*\([^)]*\))+\s*$/, "").split(" / ");  // "Nome PT / Nome EN"
  return norm(lados[lados.length - 1]);
}
// Map chave(loja, item) -> menor preço, dos itens que ganham a ★
function maisBaratas() {
  const grupos = new Map();
  for (const url of tela.ordem) {
    const r = tela.res[url];
    if (!r || r.status !== "found") continue;
    for (const it of visiveis(r)) {
      if (!it.ofertas || ehArtCard(it.nome)) continue;
      const comPreco = it.ofertas.filter((o) => o.preco != null && !o.pre);
      if (!comPreco.length) continue;
      const daPedida = comPreco.filter((o) => daEdicao(o, tela.edicao));
      const menor = (os) => (os.length ? Math.min(...os.map((o) => o.preco)) : null);
      const c = chaveDaCarta(it);
      if (!grupos.has(c)) grupos.set(c, []);
      grupos.get(c).push({ k: chave(url, it.url), loja: url, menor: menor(comPreco), pedida: menor(daPedida) });
    }
  }
  const marcadas = new Map();
  for (const g of grupos.values()) {
    const temPedida = g.some((x) => x.pedida != null);
    const conta = g.filter((x) => !temPedida || x.pedida != null).map((x) => ({ ...x, p: temPedida ? x.pedida : x.menor }));
    if (new Set(conta.map((x) => x.loja)).size < 2) continue;  // uma loja só: não há com quem comparar
    const min = Math.min(...conta.map((x) => x.p));
    for (const x of conta) if (x.p <= min + 0.005) marcadas.set(x.k, x.p);
  }
  return marcadas;
}
const DICA_ESTRELA = "Mais barata: o menor preço desta carta entre as lojas (só os preços já carregados, sem pré-venda)";

function blocoItem(r, it, estrelas = new Map()) {
  const k = chave(r.loja.url, it.url);
  const abrir = `${botaoLiga(it.liga)}<button class="abrir" data-abrir="${esc(it.url)}" title="Abrir a página do produto na loja">Abrir ↗</button>`;
  if (it.ofertas) {
    const aberto = tela.abertos[k] ?? !tela.recolhido;
    if (!it.ofertas.length) {
      return `<div class="item"><div class="item-cab"><span class="seta"></span>${nomeItem(it)}
        <span class="info">sem ofertas em estoque no momento</span>${abrir}</div></div>`;
    }
    const precos = it.ofertas.map((o) => o.preco).filter((p) => p != null);
    const menor = precos.length ? `a partir de <b>${dinheiro(Math.min(...precos))}</b>` : "";
    const ed = tela.edicao;
    let naEdicao = "";  // a edição pedida: quanto custa nela, ou que este item não tem
    if (ed) {
      const daPedida = it.ofertas.filter((o) => daEdicao(o, ed)).map((o) => o.preco).filter((p) => p != null);
      naEdicao = daPedida.length
        ? `<span class="etq ed-tem" title="Ofertas da edição pedida, no alto da tabela">✓ ${esc(ed.texto)} a partir de ${dinheiro(Math.min(...daPedida))}</span>`
        : `<span class="etq ed-nao" title="Este item não tem a edição pedida; as edições abaixo são outras">sem a ${esc(ed.texto)}</span>`;
    }
    const estrela = estrelas.has(k) ? `<span class="etq mais-barata" title="${esc(DICA_ESTRELA)}${ed && estrelas.get(k) != null ? `, na edição ${esc(ed.texto)}` : ""}">★ mais barata</span>` : "";
    return `<div class="item${aberto ? "" : " fechado"}"><div class="item-cab" data-alternar="${esc(k)}">
        <span class="seta">▾</span>${nomeItem(it)}
        <span class="info">${estrela}${naEdicao}${plural(it.ofertas.length, "oferta", "ofertas")} · ${menor}</span>${abrir}</div>
      <div class="corpo"><table>${COLUNAS}${cabecalhoOfertas()}<tbody>${pedidaPrimeiro(ordenadas(it.ofertas), ed).map((o) => linhaOferta(o, it.url, it.nome, daEdicao(o, ed))).join("")}</tbody></table></div></div>`;
  }
  const d = tela.detalhes[k];
  let direita;
  if (tela.carregando[it.url] || (d && d.estado === "carregando")) {
    direita = '<span class="info"><span class="girando"></span>carregando edições e preços…</span>';
  } else {
    const espera = segundosDePausa();  // mesma pausa do "Carregar todos os preços"
    direita = espera
      ? `<span class="info"></span><button class="pedir" disabled title="Uma loja limitou as requisições: espere um pouco para tentar de novo">Ver edições e preços · <span class="contagem">${espera}</span> s</button>`
      : `<span class="info"></span><button class="pedir" data-detalhes="${esc(k)}">Ver edições e preços</button>`;
  }
  const msg = d && d.estado === "erro" ? `<div class="msg aviso">${esc(d.msg)}</div>` : "";
  return `<div class="item"><div class="item-cab" data-detalhes="${esc(k)}"><span class="seta">▸</span>
    ${nomeItem(it)}${direita}${abrir}</div>${msg}</div>`;
}

function blocoLoja(url, i) {
  const r = tela.res[url];
  const [cls, texto] = textoStatus(r);
  const itens = visiveis(r);
  const n = cfg.itens_por_loja;
  const grande = itens.length > n;
  const tudo = grande && tela.expandidas[url];
  const mostrar = tudo || !grande ? itens : itens.slice(0, n);
  const fechada = tela.fechadas[url] ?? tela.recolhido;  // "Recolher tudo" fecha também as lojas
  const estrelas = maisBaratas();
  let corpo = mostrar.map((it) => blocoItem(r, it, estrelas)).join("");
  // ★ também no cabeçalho: a comanda fechada ainda mostra que esta loja tem o menor preço
  const temEstrela = itens.some((it) => estrelas.has(chave(url, it.url)));
  if (grande) {
    corpo += tudo ? `<button class="mais" data-mais="${esc(url)}">▲ Mostrar menos</button>`
      : `<button class="mais" data-mais="${esc(url)}">▼ Mostrar mais ${itens.length - n}</button>`;
  }
  const temItens = mostrar.length > 0;
  // "Carregar todos os preços": itens visíveis ainda sem edições (o preço da lista não vem em texto)
  let lote = "";
  if (r.status === "found") {
    const semPreco = itens.filter((it) => !it.ofertas);
    const carregandoAqui = itens.some((it) => tela.carregando[it.url]);
    if (carregandoAqui) {
      const falta = itens.filter((it) => tela.carregando[it.url]).length;
      lote = `<span class="lote-info"><span class="girando"></span>carregando preços (faltam ${falta})</span>`;
    } else if (semPreco.length >= 2) {
      const espera = segundosDePausa();
      lote = espera
        ? `<button class="pedir" data-lote="${esc(url)}" disabled title="Uma loja limitou as requisições: espere um pouco para tentar de novo">Carregar todos os preços · aguarde <span class="contagem">${espera}</span> s</button>`
        : `<button class="pedir" data-lote="${esc(url)}" title="Abre a página de cada item desta loja, um por vez e com calma, para mostrar edições e o menor preço">Carregar todos os preços (${semPreco.length})</button>`;
    }
  }
  const apagada = ["none", "soldout", "exato"].includes(cls);  // sem a carta: fica mais clara que as outras
  const { logo, estilo } = visualDaLoja(r.loja);
  return `<div class="cartao${fechada || !temItens ? " fechado" : ""}${apagada ? " apagada" : ""}" style="${estilo}">
    <div class="cab" data-loja="${esc(url)}"><span class="seta">${temItens ? "▾" : ""}</span>
      ${logo}<span class="nome">${esc(r.loja.nome)}</span><span class="pedido" title="Pedido nº ${i + 1} desta busca">nº ${i + 1}</span><span class="status st-${cls}">${texto}</span>${temEstrela ? `<span class="etq mais-barata" title="${esc(DICA_ESTRELA)}">★ mais barata</span>` : ""}
      ${lote}<button class="abrir" data-abrir="${esc(r.url_busca)}" title="Abrir esta busca no navegador">Abrir no navegador ↗</button></div>
    <div class="corpo">${corpo}</div></div>`;
}

// leque de cartas com a lupa, o mesmo desenho da tela de abertura do .exe (instalador/abertura.png).
// Ao abrir o programa, as cartas se abrem e a lupa passa por elas, uma vez só.
let lequeAnimado = false;
function leque() {
  const animar = lequeAnimado ? "" : " animar";
  lequeAnimado = true;
  const carta = (cls) => `<div class="carta ${cls}"><i class="titulo"></i><i class="arte"></i><i></i><i></i><i class="curta"></i></div>`;
  return `<div class="leque${animar}" aria-hidden="true">${carta("c1")}${carta("c2")}${carta("c3")}<div class="lupa"></div></div>`;
}

function desenhar() {
  if (tutorialAtivo) return;
  mostrarParecidos();  // a tela de verdade volta a ser desenhada ao fechar o tutorial
  const area = $("resultados");
  const rolagem = area.scrollTop;
  if (tela.lista) {
    const frete = document.activeElement && document.activeElement.matches("[data-frete]") ? document.activeElement.selectionStart ?? -1 : null;
    area.innerHTML = desenharLista();
    area.scrollTop = rolagem;
    if (frete !== null) {  // o campo do frete foi redesenhado: volta o cursor para ele
      const campo = area.querySelector("[data-frete]");
      if (campo) { campo.focus(); try { if (frete >= 0) campo.setSelectionRange(frete, frete); } catch { /* number não aceita */ } }
    }
    desenharProgresso();
    if (tela.pendentes === 0) resumirLista();
    else {
      const verif = tela.lista.lojas.filter((l) => tela.lista.estado[l.url].verificou).map((l) => l.nome);
      avisarLinhas([{ texto: "As cartas aparecem conforme cada loja responde: clique num preço para abrir a carta na loja e já ir comprando. Cancelar guarda o que já chegou.", tipo: "dica" }]
        .concat(verif.length ? [{ texto: `🛡 ${juntarNomes(verif)} ${verif.length === 1 ? "pediu" : "pediram"} uma verificação de segurança do site: a leitura vai pelo navegador do programa e demora um pouco mais.`, tipo: "dica" }] : []));
    }
    return;
  }
  if (!tela.ordem.length) {
    area.innerHTML = `<div class="vazio lousa-inicio">${leque()}<p class="titulo-giz">O que vai ser hoje?</p>
      <p class="texto-giz">Escreve o nome da carta ali em cima e clica em Buscar:<br>
      a gente passa nas lojas marcadas e traz o que tiver, com edição, idioma, qualidade e preço.</p></div>`;
  } else {
    area.innerHTML = tela.ordem.map(blocoLoja).join("");
  }
  area.scrollTop = rolagem;
  desenharProgresso();
  if (tela.ordem.length && tela.pendentes === 0) resumir();
  else if (tela.pendentes > 0 && (tela.verificadas || []).length) {
    avisarLinhas([{ texto: `Buscando “${tela.carta}” em ${plural(tela.ordem.length, "loja", "lojas")}…`, tipo: "principal" }]
      .concat(linhaVerificacao()));
  }
}

function desenharProgresso() {
  if (tela.lista) {
    const L = tela.lista;
    const feito = L.lojas.reduce((s, l) => s + (lojaTerminou(L.estado[l.url]) ? L.cartas.length : L.estado[l.url].feitas), 0);
    $("progresso").classList.toggle("ativo", tela.pendentes > 0);
    $("barra").style.width = tela.pendentes > 0 ? `${(feito / (L.cartas.length * L.lojas.length)) * 100}%` : "0";
    return;
  }
  const total = Math.max(1, tela.lojasTotal + tela.autoTotal);
  const feito = Math.min(total, tela.lojasFeitas + tela.autoFeito);
  const ativo = tela.pendentes > 0 || tela.autoAtivo > 0;
  $("progresso").classList.toggle("ativo", ativo);
  $("barra").style.width = ativo ? `${(feito / total) * 100}%` : "0";
}

function resumir() {
  const rs = tela.ordem.map((u) => tela.res[u]).filter(Boolean);
  const ok = rs.filter(temCarta).length;
  const conferir = rs.filter((r) => ["blocked", "unknown", "error"].includes(r.status)).length;
  const linhas = [];
  // 1) o resultado
  let principal = `“${tela.carta}”: encontrada em ${ok} de ${plural(rs.length, "loja", "lojas")}`;
  principal += tela.exato && tela.nomes ? " (nome exato)." : ".";
  const seg = (Date.now() - tela.tempo) / 1000;
  if (seg >= 120) principal += ` 🕒 Resultados ${idade(seg)}.`;
  linhas.push({ texto: principal, tipo: "principal", liga: ok ? "" : tela.liga });
  if (tela.edicao && ok) {
    const comEdicao = rs.filter((r) => temCarta(r) && visiveis(r).some((it) => (it.ofertas || []).some((o) => daEdicao(o, tela.edicao)))).length;
    const semLer = rs.some((r) => temCarta(r) && visiveis(r).some((it) => !it.ofertas));
    linhas.push({ texto: comEdicao
      ? `✓ Edição ${tela.edicao.texto} em ${comEdicao} de ${plural(ok, "loja", "lojas")}: as ofertas dela vêm primeiro, marcadas com ✓.`
      : `Nenhuma loja tem a edição ${tela.edicao.texto}${semLer ? " entre as edições já carregadas" : ""}: as ofertas abaixo são de outras edições.`,
    tipo: comEdicao ? "dica" : "aviso" });
  }
  // 2) avisos, cada um na sua linha
  const espera = segundosDePausa();
  if (espera) {
    linhas.push({ texto: `⚠ ${tela.bloqueio || "Uma loja"} limitou as requisições e a leitura parou. Tente de novo em `,
      tipo: "aviso", contagem: espera });
  } else if (tela.bloqueio) {
    linhas.push({ texto: `⚠ ${tela.bloqueio} limitou as requisições e a leitura parou. Já pode tentar de novo: “Carregar todos os preços” na loja ou “Ver edições e preços” no item.`, tipo: "aviso" });
  }
  if (tela.aviso) linhas.push({ texto: tela.aviso, tipo: "aviso" });
  if (conferir) linhas.push({ texto: `⚠ ${plural(conferir, "loja não pôde ser lida", "lojas não puderam ser lidas")}: confira no navegador.`, tipo: "aviso" });
  if (rs.some((r) => r.status === "blocked" && r.msg === "verificacao")) {
    linhas.push({ texto: "A proteção do site (Cloudflare) pediu uma verificação que não foi concluída. Busque de novo e, se a janela da loja pedir, marque “Confirme que é humano”.", tipo: "dica" });
  }
  if (rs.some((r) => r.status === "blocked" && r.msg === "limite")) {
    linhas.push({ texto: "“Pediu um tempo” é o limite de pedidos do site, comum depois de muitas buscas seguidas. Não há verificação para clicar: é só esperar.", tipo: "dica" });
  }
  linhas.push(...linhaVerificacao());
  if (tela.exato && tela.nomes && !tela.nomesOk) linhas.push({ texto: "⚠ Scryfall indisponível: filtrando só pelo texto digitado.", tipo: "aviso" });
  // 3) como usar
  if (tela.autoAtivo > 0) {
    linhas.push({ texto: `Carregando edições e preços (${tela.autoFeito}/${tela.autoTotal})…`, tipo: "dica" });
  } else if (rs.some((r) => temCarta(r) && visiveis(r).some((i) => !i.ofertas))) {
    linhas.push({ texto: "Onde há muitos resultados, os preços não carregam sozinhos: use “Ver edições e preços” no item ou “Carregar todos os preços” na loja.", tipo: "dica" });
  }
  if (maisBaratas().size) {
    linhas.push({ texto: "★ mais barata: a loja com o menor preço da carta, entre os preços já carregados (sem pré-venda).", tipo: "dica" });
  }
  if (ok) {
    const ordem = ordemNormal() ? "Edições do menor para o maior preço; clique no título de uma coluna para mudar a ordem."
      : `Edições ordenadas ${textoOrdem()}.`;
    linhas.push({ texto: `Clique numa edição para abrir a página na loja. ${ordem}`, tipo: "dica" });
  }
  avisarLinhas(linhas.concat(linhaDuracao()));
  $("abrir-achadas").disabled = !(ok || conferir);
}

/* ---------------- cliques nos resultados ---------------- */
// abre a página uma vez só, mesmo com clique duplo (ou cliques seguidos) no mesmo link
let ultimaAberta = { url: "", quando: 0 };
function abrirUmaVez(url) {
  const agora = Date.now();
  if (url === ultimaAberta.url && agora - ultimaAberta.quando < 1500) return;
  ultimaAberta = { url, quando: agora };
  api().abrir(url);
}
$("resultados").addEventListener("click", (e) => {
  if (cliqueNaLista(e)) return;
  const col = e.target.closest("[data-ordenar]");
  if (col) { if (!tutorialAtivo) { ordenarPor(col.dataset.ordenar); } return; }
  const abrir = e.target.closest(".abrir, tr.oferta");
  if (abrir) { abrirUmaVez(abrir.dataset.abrir); return; }
  const mais = e.target.closest("[data-mais]");
  if (mais) {
    const url = mais.dataset.mais;
    tela.expandidas[url] = !tela.expandidas[url];
    desenhar();
    return;
  }
  const lote = e.target.closest("[data-lote]");
  if (lote) { carregarLoja(lote.dataset.lote); return; }
  const det = e.target.closest("[data-detalhes]");
  if (det) { carregarDetalhes(det.dataset.detalhes); return; }
  const alt = e.target.closest("[data-alternar]");
  if (alt) {
    const k = alt.dataset.alternar;
    tela.abertos[k] = !(tela.abertos[k] ?? !tela.recolhido);
    desenhar();
    return;
  }
  const loja = e.target.closest("[data-loja]");
  if (loja) {
    const url = loja.dataset.loja;
    tela.fechadas[url] = !(tela.fechadas[url] ?? tela.recolhido);
    desenhar();
  }
});

// pausa depois de uma loja limitar as requisições: o botão "Carregar todos os preços" mostra a contagem
let relogioPausa = null;
function segundosDePausa() {
  return Math.max(0, Math.ceil((tela.liberaEm - Date.now()) / 1000));
}
function pausar(segundos) {
  tela.liberaEm = Date.now() + segundos * 1000;
  clearInterval(relogioPausa);
  relogioPausa = setInterval(() => {
    const s = segundosDePausa();
    if (!s) { clearInterval(relogioPausa); relogioPausa = null; desenhar(); return; }
    document.querySelectorAll(".contagem").forEach((el) => { el.textContent = s; });  // só o número muda
  }, 250);
}

async function carregarLoja(lojaUrl) {
  const t = tela;
  const r = t.res[lojaUrl];
  if (!r || segundosDePausa()) return;
  const urls = visiveis(r).filter((it) => !it.ofertas && !t.carregando[it.url]).map((it) => it.url);
  urls.forEach((u) => {
    t.carregando[u] = true;  // mostra o "carregando" já, antes de o Python responder
    t.abertos[chave(lojaUrl, u)] = false;  // chegam fechados: só "N ofertas · a partir de R$"; um clique abre
  });
  desenhar();
  const resp = await api().carregar_loja(lojaUrl, urls);
  if (t !== tela) return;
  if (resp.erro || !resp.total) urls.forEach((u) => delete t.carregando[u]);
  if (resp.espera) { pausar(resp.espera); desenhar(); return; }
  if (resp.erro) { avisar(resp.erro); desenhar(); return; }
  if (resp.total) { t.aviso = ""; t.bloqueio = ""; }  // tentando de novo: tira o aviso do bloqueio
  if (resp.restantes) {
    t.aviso = `Carregando ${resp.total} itens de ${r.loja.nome} (o máximo por vez); os outros ${resp.restantes} ficam para um novo clique.`;
    const resto = new Set(urls.slice(resp.total));
    resto.forEach((u) => delete t.carregando[u]);
  }
  desenhar();
}

async function carregarDetalhes(k) {
  const t = tela;
  const sep = k.indexOf("|");  // a url da loja não tem "|"
  const lojaUrl = k.slice(0, sep), itemUrl = k.slice(sep + 1);
  if (segundosDePausa()) return;  // pausa depois de um bloqueio: o botão mostra a contagem
  if (t.carregando[itemUrl] || (t.detalhes[k] && t.detalhes[k].estado === "carregando")) return;
  t.detalhes[k] = { estado: "carregando" };
  desenhar();
  const r = await api().detalhes(lojaUrl, itemUrl);
  const it = t.res[lojaUrl] && t.res[lojaUrl].itens.find((i) => i.url === itemUrl);
  if (r.espera || r.pausa) pausar(r.espera || r.pausa);  // começa (ou segue) a contagem em todos os botões
  if (r.pausa && t.res[lojaUrl]) t.bloqueio = t.res[lojaUrl].loja.nome;
  if (r.status === "espera") {
    delete t.detalhes[k];
  } else if (r.status === "ok" || r.status === "empty") {
    delete t.detalhes[k];
    if (it) it.ofertas = r.ofertas;
    t.abertos[k] = true;
  } else {
    const msgs = {
      unreadable: "⚠ A loja não entregou estoque e preço como texto nesta página. Use “Abrir ↗”.",
      blocked: "⚠ A loja bloqueou a leitura. Use “Abrir ↗” ou aguarde a contagem e tente novamente.",
    };
    t.detalhes[k] = { estado: "erro", msg: msgs[r.status] || `⚠ Falha de conexão: ${r.msg || ""}` };
  }
  if (t === tela) desenhar();
}

function textoRecolher(recolhido) {
  $("recolher").textContent = recolhido ? "▼ Expandir tudo" : "▲ Recolher tudo";
}

// Recolher: fecha as lojas e os itens. Expandir: abre as lojas e os itens que já têm edições e preços
// (não carrega nada: os itens sem preço continuam com "Ver edições e preços").
function alternarRecolher() {
  tela.recolhido = !tela.recolhido;
  tela.abertos = {};
  tela.fechadas = {};
  textoRecolher(tela.recolhido);
  desenhar();
}

/* ---------------- histórico (Voltar / Avançar) ---------------- */
function atualizarNavegacao() {
  for (const [pilha, botao, vazio, rotulo, tecla] of [
    [historico, $("voltar"), "Não há busca anterior", "Voltar para", "Alt+←"],
    [avancar, $("avancar"), "Não há busca para avançar", "Avançar para", "Alt+→"]]) {
    botao.disabled = !pilha.length;
    if (!pilha.length) { botao.title = vazio; continue; }
    const s = pilha[pilha.length - 1];
    const seg = (Date.now() - s.tempo) / 1000;
    botao.title = `${rotulo} “${s.carta}” (${tecla})` +
      (seg > cfg.velho_depois ? `\nResultados ${idade(seg)}: a busca será refeita` : "");
  }
}

async function navegar(origem, destino) {
  if (!origem.length) return;
  const snap = origem.pop();
  if (telaCompleta()) {
    destino.push(clonar(tela));
    destino.splice(0, Math.max(0, destino.length - cfg.historico_max));
  }
  $("carta").value = snap.lista ? "" : snap.carta;
  $("exato").checked = snap.exato;
  if ((Date.now() - snap.tempo) / 1000 > cfg.velho_depois) {
    // resultados antigos (preço e estoque podem ter mudado): refaz a busca em vez de mostrá-los
    atualizarNavegacao();
    if (snap.lista) await buscarLista(snap.lista.cartas, true);
    else await buscar(true);
    return;
  }
  await api().cancelar();
  tela = snap;
  tela.sid = -1;  // nenhum acontecimento novo pertence a esta tela
  tela.carregando = {}; tela.autoAtivo = 0;
  for (const k of Object.keys(tela.detalhes)) if (tela.detalhes[k].estado === "carregando") delete tela.detalhes[k];
  textoRecolher(tela.recolhido);
  atualizarNavegacao();
  desenhar();
  $("carta").focus();
}
setInterval(atualizarNavegacao, 60000);  // as dicas dizem quando uma busca guardada ficou velha
// botões laterais do mouse (3 = voltar, 4 = avançar), como no navegador; o padrão da janela fica desligado
const botaoLateral = (e) => e.button === 3 || e.button === 4;
window.addEventListener("mousedown", (e) => { if (botaoLateral(e)) e.preventDefault(); });
window.addEventListener("mouseup", (e) => {
  if (!botaoLateral(e)) return;
  e.preventDefault();
  if (tutorialAtivo || !$("modal").hidden || !$("pergunta").hidden || !$("janela-lista").hidden) return;
  if (e.button === 3) navegar(historico, avancar); else navegar(avancar, historico);
});


/* ---------------- arte da carta ao passar o mouse ---------------- */
// Só com o mouse em cima do texto do nome (do item ou da edição). A imagem vem da própria página da loja
// (a carta naquela edição, data-imagem); sem ela, o Python consulta o Scryfall (uma vez por carta/edição).
// Para aparecer na hora, ao entrar num item as imagens dele já começam a carregar.
const artes = new Map();  // "nome|edição|código" -> Promise do endereço (Scryfall)
const preCarregadas = new Set();
let arteAlvo = null;

const ehImagem = (url) => /^https:\/\/[^\s"'<>]+$/.test(url || "");

function enderecoDaArte(el) {
  const d = el.dataset;
  if (ehImagem(d.imagem)) return Promise.resolve(d.imagem);
  const k = [d.arte, d.edicao || "", d.codigo || ""].join("|");
  if (!artes.has(k)) {
    const p = api().arte(d.arte, d.edicao || "", d.codigo || "").then((r) => r.url || "").catch(() => "");
    p.then((url) => { if (!url) artes.delete(k); });  // sem arte (ou falha): tenta de novo numa próxima vez
    artes.set(k, p);
  }
  return artes.get(k);
}
function preCarregar(url) {
  if (!ehImagem(url) || preCarregadas.has(url)) return;
  preCarregadas.add(url);
  new Image().src = url;  // fica no cache do navegador: ao passar o mouse, aparece na hora
}
// entrou num item: prepara a arte do nome e das edições dele
function prepararItem(item) {
  if (!item || item.dataset.arteOk) return;
  item.dataset.arteOk = "1";
  item.querySelectorAll(".nome-arte").forEach((el) => {
    if (ehImagem(el.dataset.imagem)) preCarregar(el.dataset.imagem);
    else if (el.classList.contains("item-nome")) enderecoDaArte(el).then(preCarregar);
  });
}
// A dica do Windows (o "title" da linha) aparece logo abaixo do mouse, em cima da arte (no tipo da
// carta). Enquanto a arte está aberta, a dica sai do elemento e aparece embaixo da arte (#arte-dica).
let dicaGuardada = null;  // [elemento, texto do title]
function tirarDica(alvo) {
  const el = alvo.closest("[title]");
  if (!el || !$("resultados").contains(el)) return;
  dicaGuardada = [el, el.getAttribute("title")];
  el.removeAttribute("title");
  $("arte-dica").textContent = dicaGuardada[1];
  $("arte-dica").hidden = false;
}
function devolverDica() {
  if (dicaGuardada && !dicaGuardada[0].hasAttribute("title")) dicaGuardada[0].setAttribute("title", dicaGuardada[1]);
  dicaGuardada = null;
  $("arte-dica").hidden = true;
}
function esconderArte() {
  arteAlvo = null;
  $("arte").hidden = true;
  devolverDica();
}
function posicionarArte(x, y) {
  const img = $("arte"), dica = $("arte-dica"), m = 16;
  const w = img.offsetWidth || 244, h = img.offsetHeight || 340;
  const hd = dica.hidden ? 0 : dica.offsetHeight + 6;  // a dica fica logo abaixo da arte
  let left = x + 24, top = y - (h + hd) / 2;
  if (left + w + m > innerWidth) left = x - w - 24;  // sem espaço à direita: aparece à esquerda do mouse
  top = Math.max(m, Math.min(top, innerHeight - h - hd - m));
  img.style.left = dica.style.left = `${Math.max(m, left)}px`;
  img.style.top = `${top}px`;
  dica.style.top = `${top + h + 6}px`;
}
let mouseX = 0, mouseY = 0;
$("resultados").addEventListener("mousemove", (e) => {
  mouseX = e.clientX; mouseY = e.clientY;
  if (!$("arte").hidden) posicionarArte(mouseX, mouseY);
});
$("resultados").addEventListener("mouseover", async (e) => {
  prepararItem(e.target.closest(".item"));
  const alvo = e.target.closest(".nome-arte");
  if (alvo === arteAlvo) return;
  esconderArte();
  if (!alvo) return;
  arteAlvo = alvo;
  const url = await enderecoDaArte(alvo);
  if (arteAlvo !== alvo || !ehImagem(url)) return;  // o mouse já saiu, ou não há arte
  const img = $("arte");
  const mostrar = () => { if (arteAlvo === alvo) { img.hidden = false; tirarDica(alvo); posicionarArte(mouseX, mouseY); } };
  if (img.getAttribute("src") === url && img.complete) { mostrar(); return; }
  img.onload = mostrar;
  img.onerror = () => {  // endereço guardado do Scryfall que não abre mais: esquece, para consultar de novo
    const d = alvo.dataset;
    if (ehImagem(d.imagem)) return;
    artes.delete([d.arte, d.edicao || "", d.codigo || ""].join("|"));
    api().arte_falhou(d.arte, d.edicao || "", d.codigo || "");
  };
  img.src = url;
});
$("resultados").addEventListener("mouseleave", esconderArte);
$("resultados").addEventListener("scroll", esconderArte, true);
document.addEventListener("mousedown", esconderArte, true);

/* ---------------- início ---------------- */
window.addEventListener("pywebviewready", async () => {
  cfg = await api().iniciar();
  lojas = cfg.lojas;
  $("versao").textContent = `versão ${cfg.versao} ↗`;
  $("versao").hidden = false;
  $("versao").onclick = () => api().abrir(cfg.pagina_versoes);
  $("auto").max = cfg.auto_max;
  $("auto").value = cfg.auto_limite;
  mostrarIdiomaNome(cfg.idioma_nome);
  desenharLojas();
  desenhar();
  if (!cfg.tem_bibliotecas) {
    avisar("Para ver os resultados aqui dentro, instale: pip install requests beautifulsoup4 (enquanto isso, o botão 🌐 abre as lojas no navegador).");
  }
  $("colar").focus();
  prepararTutorial(cfg.tutorial_visto);
  api().versao_nova().then(mostrarVersaoNova).catch(() => {});  // consulta o GitHub sem atrasar a tela
});

/* ---- aviso de versão nova (atualizacao.py): um recado no alto, com o botão para baixar ---- */
function mostrarVersaoNova(nova) {
  if (!nova || !nova.versao) return;
  const aviso = $("versao-nova");
  $("vn-numero").textContent = nova.versao;
  $("vn-baixar").textContent = `⬇ Baixar a versão ${nova.versao}`;
  $("vn-baixar").onclick = () => {
    api().abrir(nova.download || nova.pagina);
    $("vn-texto").textContent = nova.download
      ? "O download começou no navegador. Quando terminar, feche este programa e abra o novo BuscaCartas.exe."
      : "Na página que abriu, baixe o BuscaCartas.exe. Depois, feche este programa e abra o novo.";
  };
  $("vn-novidades").onclick = () => api().abrir(nova.pagina);
  $("vn-adiar").onclick = () => { aviso.hidden = true; api().adiar_versao(nova.versao); };
  aviso.hidden = false;
}

/* ---- "Nome das cartas": qual nome fica em destaque (resultados, sugestões e "Você quis dizer") ---- */
function mostrarIdiomaNome(idioma) {
  idiomaNome = idioma === "en" ? "en" : "pt";
  document.querySelectorAll(".idioma-btn").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.idioma === idiomaNome)));
}
document.querySelectorAll(".idioma-btn").forEach((b) => b.addEventListener("click", async () => {
  if (b.dataset.idioma === idiomaNome) return;
  mostrarIdiomaNome(b.dataset.idioma);
  desenhar();
  if (typeof mostrarParecidos === "function") mostrarParecidos();
  try { mostrarIdiomaNome(await api().salvar_idioma_nome(idiomaNome)); } catch { /* fica só nesta vez */ }
}));
