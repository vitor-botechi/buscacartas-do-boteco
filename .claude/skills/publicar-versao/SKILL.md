---
name: publicar-versao
description: Publica uma versão nova do BuscaCartas do Boteco no GitHub (junta o PR pendente, refaz a base de nomes, sobe o número, gera e confere o .exe, cria a tag e a página da versão com as notas). Usar só quando a pessoa pedir para gerar, publicar ou lançar uma versão ("pode gerar a versão", "publica a 2.11.0"). Não usar para juntar um PR sem versão, nem para só gerar o .exe para teste.
---

# Publicar uma versão

O número pode vir no pedido (`/publicar-versao 2.10.2`). Publicar é público: quem usa o programa recebe o aviso de versão nova. Só comece com o pedido da pessoa, e pare e conte o que houve se algum passo falhar.

Os comandos são do Git Bash, na pasta do projeto. O `gh` fica em `"/c/Program Files/GitHub CLI/gh.exe"` se não estiver no PATH.

## 1. Antes de começar

- `git status -sb` e `gh pr list`. Mudança sem commit que não é sua: pergunte antes de mexer.
- Se a ramificação do trabalho tem um PR aberto e o pedido inclui juntar, junte (`gh pr merge N --merge`), volte para a `main`, `git pull` e apague a ramificação no computador e no GitHub. PR que a pessoa não mandou juntar fica de fora.
- Número, se não veio no pedido: o último (`Z`) sobe quando só há correções; o do meio (`Y`), quando há função nova. Diga qual escolheu.
- Veja o que entra: `git log --oneline vANTERIOR..main`.

## 2. Ramificação e base de nomes

```bash
git switch -c versao-X.Y.Z
py instalador/gerar_nomes.py
```

A base leva uns 5 minutos: rode em segundo plano e adiante o passo 3 e as notas (passo 6). Não mude o ritmo das consultas ao Scryfall para ir mais rápido.

Quando terminar, compare com a anterior:

```bash
py .claude/skills/publicar-versao/scripts/comparar_nomes.py
```

O normal são poucas cartas entrando, quase nenhuma saindo, nenhum nome em português perdido, e algumas centenas de imagens trocadas. O script avisa quando foge disso; nesse caso, não siga: refaça a base ou conte à pessoa.

## 3. Número e roteiro

- `buscador/__init__.py`: `__version__`.
- `docs/ROTEIRO.md`: no item "Versionamento no GitHub", acrescente a versão no fim da lista de tags, com um resumo curto e os PRs. Na entrada do que foi feito, escreva "na X.Y.Z" se ela ainda só cita a ramificação.
- `README.md`: confira se as funções novas já estão lá e se as imagens ainda batem com a tela.

## 4. Testes e `.exe`

O Python comum não tem o PyInstaller. O ambiente que gera o `.exe` fica em `.venv-exe/` (não versionado). Se a pasta não existir:

```bash
py -m venv .venv-exe && .venv-exe/Scripts/python.exe -m pip install -q -r instalador/requirements.txt
```

Só depois de a base de nomes e o número estarem prontos, porque os dois vão dentro do `.exe`:

```bash
py -m pytest -q
.venv-exe/Scripts/python.exe instalador/gerar_exe.py
```

Se o `dist/BuscaCartas.exe` estiver aberto, a geração falha: peça para a pessoa fechar, não encerre o programa dela.

## 5. Conferir o `.exe`

```bash
powershell -NoProfile -ExecutionPolicy Bypass -File .claude/skills/publicar-versao/scripts/conferir_exe.ps1 -Versao X.Y.Z -Imagem "PASTA_TEMPORARIA/exe.png"
```

O script abre o `.exe` com uma pasta de dados temporária (não toca nas lojas nem nas preferências da pessoa), confere o número na janela e no arquivo, guarda uma imagem da janela e fecha só o que abriu. **Olhe a imagem**: a tela inicial precisa estar desenhada, com as lojas e "versão X.Y.Z" embaixo. Não faça buscas nas lojas para conferir a versão.

## 6. Notas da versão

Escreva num arquivo temporário, fora do repositório. São para quem usa o programa, não para quem programa: o que mudou na tela, sem nome de função, arquivo ou código de erro. Modelo:

```markdown
## Novidades

- **Nome da função**: o que dá para fazer agora, com um exemplo.

## Correções

- **O problema, como a pessoa via**: o que acontecia e como é agora.

## Como atualizar

Baixe o `BuscaCartas.exe` abaixo e troque pelo antigo. Suas lojas e preferências continuam onde estavam.
```

Tire a seção que não tiver nada. Só diga o que foi feito de verdade; se o ritmo das buscas não mudou e isso puder gerar dúvida, diga também.

## 7. Juntar e publicar

Commit "Versão X.Y.Z" só com `buscador/__init__.py`, `buscador/dados/nomes.jsonl` e a documentação, com o total de cartas na mensagem. Depois:

```bash
git push -u origin versao-X.Y.Z
gh pr create --base main --head versao-X.Y.Z --title "Versão X.Y.Z" --body-file CORPO.md
gh pr merge versao-X.Y.Z --merge
git switch main && git pull
git diff --quiet versao-X.Y.Z main && echo "main igual ao que gerou o .exe"
```

Se a `main` for diferente, algo entrou no meio: gere e confira o `.exe` de novo a partir da `main` antes de criar a tag.

```bash
git branch -d versao-X.Y.Z && git push origin --delete versao-X.Y.Z
git tag vX.Y.Z && git push origin vX.Y.Z
gh release create vX.Y.Z dist/BuscaCartas.exe --verify-tag --title "BuscaCartas do Boteco X.Y.Z" --notes-file NOTAS.md
```

Tag ou versão que já existe no GitHub não se troca nem se apaga: suba o número.

## 8. Conferir a publicação

```bash
gh release view vX.Y.Z --json isDraft,url,assets --jq '.isDraft,.url,(.assets[]|.name,.digest)'
gh api repos/{owner}/{repo}/releases/latest --jq .tag_name
sha256sum dist/BuscaCartas.exe
```

O `digest` precisa ser igual ao `sha256sum`, e a última versão precisa ser a nova: é ela que o aviso do programa consulta.

No fim, conte à pessoa: o endereço da versão, o que entrou, o que foi conferido e o que **não** foi (por exemplo, buscas nas lojas de verdade).
