/* Autocompletar do campo da carta e "Você quis dizer".
   As sugestões vêm da base de nomes do programa (Ponte.sugestoes, sem consulta a ninguém); a imagem
   pequena de cada carta vem do Scryfall. Enter sem escolher uma sugestão busca o que está digitado,
   como sempre (quem cola o nome e aperta Enter não é atrapalhado). */

const sug = { itens: [], ativo: -1, timer: 0, pedido: 0, aberta: false };
const SUG_ESPERA = 120;  // ms depois da última tecla

function listaSugestoes() { return $("sugestoes"); }

function fecharSugestoes() {
  sug.aberta = false; sug.itens = []; sug.ativo = -1; sug.pedido += 1;
  clearTimeout(sug.timer);
  listaSugestoes().hidden = true;
  $("carta").setAttribute("aria-expanded", "false");
}

// "Omnath, Locus de Mana" com "omnath" -> <b>Omnath</b>, Locus de Mana (sem contar acento e maiúscula)
function marcarTrecho(texto, digitado) {
  const alvo = norm(digitado);
  if (!alvo) return esc(texto);
  // texto normalizado letra por letra, para achar a posição no texto original
  const letras = [...texto];
  const normal = letras.map((c) => c.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase());
  const junto = normal.join("");
  const marcas = new Array(letras.length).fill(false);
  const marcar = (trecho) => {
    let pos = junto.indexOf(trecho);
    if (pos < 0 || !trecho) return false;
    // posição em "junto" -> índice da letra (as letras normalizadas quase sempre têm 1 caractere)
    let soma = 0;
    for (let i = 0; i < letras.length && soma < pos + trecho.length; i++) {
      if (soma >= pos) marcas[i] = true;
      soma += normal[i].length;
    }
    return true;
  };
  if (!marcar(alvo)) alvo.split(" ").forEach(marcar);
  let html = "", aberto = false;
  letras.forEach((c, i) => {
    if (marcas[i] && !aberto) { html += "<b>"; aberto = true; }
    if (!marcas[i] && aberto) { html += "</b>"; aberto = false; }
    html += esc(c);
  });
  return html + (aberto ? "</b>" : "");
}

function desenharSugestoes(digitado) {
  const ul = listaSugestoes();
  if (!sug.itens.length) { fecharSugestoes(); return; }
  ul.innerHTML = sug.itens.map((s, i) => {
    // o nome em destaque segue o botão "Nome das cartas" (app.js); o outro vem embaixo, se for diferente
    const [principal, outro] = idiomaNome === "en" ? [s.en, s.pt] : [s.pt || s.en, s.en];
    const segunda = outro && norm(outro) !== norm(principal) ? `<span class="sug-en">${marcarTrecho(outro, digitado)}</span>` : "";
    const img = s.img ? `<img src="${esc(s.img)}" alt="" loading="lazy" onerror="this.style.visibility='hidden'">` : "<span class=\"sug-sem-img\"></span>";
    return `<li role="option" data-i="${i}" class="${i === sug.ativo ? "ativo" : ""}" aria-selected="${i === sug.ativo}">
      ${img}<span class="sug-nomes"><span class="sug-pt">${marcarTrecho(principal, digitado)}</span>${segunda}</span></li>`;
  }).join("");
  ul.hidden = false;
  sug.aberta = true;
  $("carta").setAttribute("aria-expanded", "true");
}

async function pedirSugestoes() {
  const texto = $("carta").value;
  const pedido = ++sug.pedido;
  if (norm(texto).length < 2) { fecharSugestoes(); return; }
  let itens = [];
  try { itens = await api().sugestoes(texto); } catch { itens = []; }
  if (pedido !== sug.pedido || document.activeElement !== $("carta")) return;  // já digitou mais (ou saiu do campo)
  sug.itens = itens || [];
  sug.ativo = -1;
  desenharSugestoes(texto);
}

function escolherSugestao(i) {
  const s = sug.itens[i];
  if (!s) return;
  $("carta").value = s.en;  // o nome em inglês é único (em português, cartas diferentes podem ter o mesmo nome)
  fecharSugestoes();
  buscar();
}

// chamada pelo Enter do campo (app.js): true se escolheu uma sugestão (e já buscou)
function sugestaoEnter() {
  if (sug.aberta && sug.ativo >= 0) { escolherSugestao(sug.ativo); return true; }
  fecharSugestoes();
  return false;
}

$("carta").addEventListener("input", () => {
  clearTimeout(sug.timer);
  sug.pedido += 1;
  sug.timer = setTimeout(pedirSugestoes, SUG_ESPERA);
});
$("carta").addEventListener("keydown", (e) => {
  if (!sug.aberta) {
    if (e.key === "ArrowDown" && norm($("carta").value).length >= 2) { e.preventDefault(); pedirSugestoes(); }
    return;
  }
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    const n = sug.itens.length;
    sug.ativo = e.key === "ArrowDown" ? (sug.ativo + 1) % n : (sug.ativo <= 0 ? n - 1 : sug.ativo - 1);
    desenharSugestoes($("carta").value);
    const li = listaSugestoes().querySelector("li.ativo");
    if (li) li.scrollIntoView({ block: "nearest" });
  } else if (e.key === "Escape") {
    e.preventDefault();
    e.stopPropagation();  // não fecha outras janelas
    fecharSugestoes();
  } else if (e.key === "Tab") {
    fecharSugestoes();
  }
});
$("carta").addEventListener("blur", () => setTimeout(() => { if (document.activeElement !== $("carta")) fecharSugestoes(); }, 150));
// mousedown (e não click): escolhe antes de o campo perder o foco
listaSugestoes().addEventListener("mousedown", (e) => {
  const li = e.target.closest("li[data-i]");
  if (!li) return;
  e.preventDefault();
  escolherSugestao(+li.dataset.i);
});
listaSugestoes().addEventListener("mousemove", (e) => {
  const li = e.target.closest("li[data-i]");
  if (!li || +li.dataset.i === sug.ativo) return;
  sug.ativo = +li.dataset.i;
  listaSugestoes().querySelectorAll("li").forEach((el) => el.classList.toggle("ativo", +el.dataset.i === sug.ativo));
});

/* ---- Você quis dizer ---- */
// depois da busca: se o nome digitado não está em nenhuma carta, sugere os mais parecidos
async function procurarParecidos(sid, carta) {
  let p = [];
  try { p = await api().parecidos(carta); } catch { p = []; }
  if (tela.sid !== sid || tela.lista) return;
  tela.parecidos = p || [];
  mostrarParecidos();
}

// "Você quis dizer": [nome em destaque, " (outro nome)" em html, ou ""], conforme o botão "Nome das cartas"
function nomeSugerido(s) {
  const [principal, outro] = idiomaNome === "pt" && s.pt ? [s.pt, s.en] : [s.en, s.pt];
  return [principal, outro && norm(outro) !== norm(principal) ? ` <span class="sug-en">(${esc(outro)})</span>` : ""];
}

function mostrarParecidos() {
  const caixa = $("quis-dizer");
  const p = !tela.lista && tela.parecidos ? tela.parecidos : [];
  caixa.hidden = !p.length;
  if (!p.length) { caixa.innerHTML = ""; return; }
  const nomes = p.map((s, i) => {
    const [principal, segundo] = nomeSugerido(s);
    return `<button class="link" data-parecido="${i}">${esc(principal)}</button>${segundo}`;
  });
  const lista = juntarNomes(nomes, "ou");
  caixa.innerHTML = `Não achei uma carta chamada “${esc(tela.carta)}”. Você quis dizer ${lista}?`;
}
$("quis-dizer").addEventListener("click", (e) => {
  const b = e.target.closest("[data-parecido]");
  if (!b) return;
  const s = (tela.parecidos || [])[+b.dataset.parecido];
  if (!s) return;
  $("carta").value = s.en;
  buscar();
});
