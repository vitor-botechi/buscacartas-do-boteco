/* Menu do botão direito: nos campos de texto (Recortar, Copiar, Colar, Selecionar tudo) e no texto
   selecionado da página (Copiar). A janela do programa não tem o menu do navegador (o pywebview o
   desliga fora do modo de depuração): sem este, só dava para colar com Ctrl+V. */
(() => {
  const menu = document.createElement("div");
  menu.className = "menu-texto";
  menu.hidden = true;
  menu.setAttribute("role", "menu");
  document.body.append(menu);

  const TIPOS = ["text", "search", "url", "email", "tel"];
  const ehCampo = (el) => el && (el.tagName === "TEXTAREA" || (el.tagName === "INPUT" && TIPOS.includes(el.type)));
  const fechar = () => { menu.hidden = true; };

  function item(rotulo, atalho, ativo, acao) {
    const b = document.createElement("button");
    b.type = "button";
    b.setAttribute("role", "menuitem");
    b.disabled = !ativo;
    const r = document.createElement("span");
    r.textContent = rotulo;
    const k = document.createElement("kbd");
    k.textContent = atalho;
    b.append(r, k);
    b.addEventListener("mousedown", (e) => e.preventDefault());  // o foco e a seleção ficam no campo
    b.addEventListener("click", () => { fechar(); acao(); });
    return b;
  }

  // todo o texto copiado: pelo Python no Windows (a página não lê a área de transferência sem pedir)
  async function textoCopiado() {
    let texto = null;
    try { texto = await api().texto_copiado(); } catch { texto = null; }
    if (texto === null) { try { texto = await navigator.clipboard.readText(); } catch { texto = ""; } }
    return texto || "";
  }

  async function colarNo(campo) {
    let texto = await textoCopiado();
    // num campo de uma linha, as linhas viram uma só (como no Ctrl+V); na lista, ficam como vieram
    if (campo.tagName === "INPUT") texto = texto.split(/\r?\n/).map((l) => l.trim()).filter(Boolean).join(" ");
    campo.focus();
    if (!texto) return;
    // insertText: entra no Ctrl+Z e avisa a página (input), como se a pessoa tivesse colado
    if (!document.execCommand("insertText", false, texto)) {
      campo.setRangeText(texto, campo.selectionStart, campo.selectionEnd, "end");
      campo.dispatchEvent(new Event("input", { bubbles: true }));
    }
  }

  document.addEventListener("contextmenu", (e) => {
    let itens;
    if (ehCampo(e.target)) {
      const campo = e.target;
      if (document.activeElement !== campo) campo.focus();
      const marcado = campo.selectionStart !== campo.selectionEnd;
      const edita = !campo.readOnly && !campo.disabled;
      itens = [
        item("Recortar", "Ctrl+X", marcado && edita, () => document.execCommand("cut")),
        item("Copiar", "Ctrl+C", marcado, () => document.execCommand("copy")),
        item("Colar", "Ctrl+V", edita, () => colarNo(campo)),
        item("Selecionar tudo", "Ctrl+A", Boolean(campo.value), () => campo.select()),
      ];
    } else {
      const marcado = String(window.getSelection() || "");
      if (!marcado.trim()) { fechar(); return; }
      itens = [item("Copiar", "Ctrl+C", true, () => copiarTexto(marcado))];
    }
    e.preventDefault();
    menu.replaceChildren(...itens);
    menu.hidden = false;
    const r = menu.getBoundingClientRect();
    menu.style.left = `${Math.max(4, Math.min(e.clientX, innerWidth - r.width - 4))}px`;
    menu.style.top = `${Math.max(4, Math.min(e.clientY, innerHeight - r.height - 4))}px`;
  });

  document.addEventListener("mousedown", (e) => { if (!menu.hidden && !menu.contains(e.target)) fechar(); }, true);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !menu.hidden) { e.stopPropagation(); fechar(); }  // não fecha a janela aberta
  }, true);
  document.addEventListener("scroll", fechar, true);
  window.addEventListener("blur", fechar);
  window.addEventListener("resize", fechar);
})();
