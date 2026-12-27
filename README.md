# BuscaCartas do Boteco

Busca cartas de **Magic: The Gathering** em várias lojas de uma vez só.
Você digita o nome da carta e vê em quais lojas tem estoque, com edição, idioma, qualidade e preço.

![Tela inicial do BuscaCartas do Boteco](docs/imagens/tela-inicial.png)

## Baixar

1. Baixe o **`BuscaCartas.exe`** na página de [versões](https://github.com/vitor-botechi/buscacartas-do-boteco/releases/latest).
2. Abra. Não precisa instalar nada.

Na primeira vez, o Windows pode mostrar "O Windows protegeu o computador". Clique em **Mais informações** e depois em
**Executar assim mesmo**. O aviso aparece porque o programa não tem assinatura digital, que é paga.
Quando sai uma versão nova, o próprio programa avisa no alto da tela, com um botão para baixar. Baixe o `.exe` novo e use
no lugar do antigo. Suas lojas e preferências continuam. Para ver o que mudou em cada versão, clique no
número da versão, embaixo da lista de lojas.

## Como usar

![Como usar: lojas, busca, resultado e preço](docs/imagens/como-usar.png)

1. **Marque as lojas** em que quer procurar. Para mudar a ordem, arraste pela alça ⠿.
2. **Digite o nome da carta**, em português ou inglês, e clique em **Buscar**.
3. **Veja em quais lojas tem a carta.** As lojas sem a carta ficam mais claras.
4. **Escolha a edição.** Cada linha mostra idioma, qualidade, estoque e preço, do mais barato para o mais caro.
   Clique na linha para abrir a página na loja e comprar por lá.

Na primeira vez, o botão **❓ Como funciona?**, no alto à direita, chama você para um passeio rápido pela tela.
Dá para rever quando quiser.

![Tutorial mostrando as edições e preços](docs/imagens/tutorial.png)

## O que mais ele faz

- **Sugestões enquanto você digita:** a partir da segunda letra, aparecem as cartas com aquele nome, em português e inglês, com a imagem. Escolha com as setas e Enter, ou com o mouse. Escreveu o nome errado? O programa pergunta **Você quis dizer…?** com o nome certo.
- **Nome em português e em inglês:** as lojas escrevem o nome em português; o programa mostra o nome em inglês ao lado (Tenente de Thalia *Thalia's Lieutenant*). Prefere o inglês em destaque? Em **Nome das cartas**, escolha **Inglês** (vale para os resultados e as sugestões, e fica guardado).
- **Arte da carta:** pare o mouse no nome para ver a carta daquela edição.
- **Buscar uma lista:** clique em **📝 Lista** e cole um deck inteiro (do Moxfield, do Arena ou escrito à mão: `4 Lightning Bolt`, `4x Counterspell`...). Se uma carta tiver o nome errado, a janela pergunta **Você quis dizer…?** e troca com um clique. O programa procura carta por carta, com calma, e mostra **por carta** (o preço em cada loja, com o nome das lojas preso no alto ao rolar, avisando quando a loja não tem a quantidade toda; um clique no preço abre a carta na loja, já durante a busca) e **por loja** (o que comprar em cada uma, com o total). Depois de comprar, marque com **✓** as cartas que já comprou e use **📋 Copiar o que falta** para ficar com a lista do resto (marcou com a busca ainda rodando? essas ficam para o fim). O **🛒 Carrinho mais barato** escolhe de que loja comprar cada carta para gastar menos (dá para tirar uma loja com ✕ e, para lojas que você adicionou, contar o frete). Uma lista de 60 cartas leva uns 8 minutos: as lojas barram quem pede páginas rápido demais, então o programa vai com calma (uma carta a cada 6 a 9 s em cada loja, todas ao mesmo tempo) e avisa na tela quando uma loja pede um tempo.
- **Ordenar as edições:** clique no título de uma coluna (Estado, Unid., Extras, Preço...) para ordenar; outro clique inverte, e o terceiro volta ao normal (do menor para o maior preço).
- **Etiquetas:** Foil, promoção, pré-venda com data de envio, observação da loja e fotos do item.
- **Colar nome:** copiou o nome em outro lugar? Volte para a janela e aperte **Enter** duas vezes: o primeiro cola, o segundo busca. O botão direito nos campos também tem **Colar** (e Recortar, Copiar, Selecionar tudo).
- **★ mais barata:** na busca de uma carta, a loja com o menor preço daquela carta ganha a etiqueta **★ mais barata** (no item e no cabeçalho da loja). Só compara os preços já carregados, sem pré-venda nem Art Card; com a edição pedida, compara o preço dela.
- **Edição específica:** escreva o código da edição no fim, entre parênteses: `Sol Ring (CMM)` (ou o nome em inglês: `Sol Ring (Commander Masters)`). As ofertas dessa edição vêm primeiro, marcadas com ✓, e cada item diz se tem ou não a edição. Na lista colada, a edição que vem na linha (`1 Sol Ring (CMM) 410`, como o Moxfield e o Arena exportam) vale do mesmo jeito: a conta e o carrinho usam a edição pedida e, se uma loja não tem, mostram o preço de outra edição, com o aviso **outra edição**. O número de coleção e a arte (borda estendida, showcase) não contam: as lojas não mostram o número.
- **LigaMagic:** o botão **LigaMagic ↗** abre a carta na LigaMagic, no seu navegador, para comparar os preços. Se nenhuma loja tem a carta, ele aparece no rodapé, ao lado do resultado.
- **Apenas nome exato:** mostra só a carta com aquele nome, em português ou inglês, sem as parecidas.
- **Carregar todos os preços:** quando a loja tem muitos resultados, mostra o menor preço de cada um.
- **Adicionar loja:** cole o link de outra loja que use o mesmo sistema (o da LigaMagic).
- **Voltar e Avançar** entre as buscas, e **Recolher tudo** para ver só o resumo.
- **Verificação de segurança:** dependendo da sua conexão, o site de uma loja pode pedir uma verificação (Cloudflare). Uma janela da loja aparece sozinha e quase sempre some em poucos segundos; se ela pedir, marque **Confirme que é humano**. Essa loja aparece com 🛡 e demora um pouco mais. Sem a confirmação, ela fica de fora da busca. Numa lista de 6 cartas ou mais, o programa já começa lendo as lojas por essa janela: se a verificação vier, ela aparece logo no começo, e não no meio da busca.
- **"A loja pediu um tempo":** depois de muitas buscas seguidas, o site da loja pode parar de responder por alguns segundos. Não há nada para clicar: espere uns 30 segundos e busque de novo.

![Sugestões enquanto digita: nome em português e em inglês, com a imagem da carta](docs/imagens/sugestoes.png)

![Arte da carta ao parar o mouse no nome da edição](docs/imagens/arte-da-carta.png)

![Busca de uma lista: o preço de cada carta em cada loja, com o total de cada loja e as cartas já compradas marcadas](docs/imagens/lista.png)

### Atalhos

| Atalho | O que faz |
| --- | --- |
| Enter, Enter | Cola o nome copiado e busca |
| Alt+← / Alt+→ ou os botões laterais do mouse | Volta / avança entre as buscas |
| Clique numa edição | Abre a página do produto na loja |

## Respeito às lojas

O programa lê as mesmas páginas que você veria no navegador, com calma: uma busca por loja, e a página de
cada produto só quando você pede (ou sozinho, quando a loja tem poucos itens). Na busca de uma lista, vai
carta por carta, ainda mais devagar. Se uma loja pedir para ir devagar, ele pausa. Não faz varreduras em massa e não compra nada por você. Fora as lojas, ele só consulta o Scryfall
(nomes e arte das cartas) e, uma vez por dia, a página de versões do GitHub, para saber se saiu versão nova.

## Para quem desenvolve

<details>
<summary>Rodar pelo código-fonte, testes e gerar o .exe</summary>

Precisa do [Python 3.10 ou mais novo](https://www.python.org/downloads/). Na pasta do projeto:

```
pip install -r requirements.txt
python buscador_mtg.py
```

Testes (não fazem requisições; usam páginas reais das lojas, sanitizadas, em `tests/fixtures/`):

```
pip install -r requirements-dev.txt
py -m pytest
```

Gerar o `.exe` (sai em `dist/BuscaCartas.exe`):

```
py -m pip install -r instalador/requirements.txt
py instalador/gerar_exe.py
```

- **Código:** pacote `buscador/`. A tela é uma página HTML numa janela do [pywebview](https://pywebview.flowrl.com/) (`buscador/web/`).
  Detalhes em [`CLAUDE.md`](CLAUDE.md) e o roteiro de melhorias em [`docs/ROTEIRO.md`](docs/ROTEIRO.md).
- **Linux e macOS:** pelo código-fonte deve rodar (use `python3`), mas ainda não foi testado. No Linux, o pywebview
  precisa de GTK ou Qt com WebKit.
- **Onde ficam os dados:** `lojas.json`, `config.json`, `scryfall.json` (respostas do Scryfall guardadas por algumas semanas) e a pasta `debug/` (a última página de cada loja e os registros `navegador.txt` e `lista.txt`, para diagnosticar; mande junto se algo der errado). No `.exe`, em `%APPDATA%\BuscaCartas`.
  Pelo código-fonte, na pasta do projeto. Nenhum deles vai para o repositório.

</details>

## Aviso

Projeto independente, sem vínculo com as lojas, com a LigaMagic ou com a Wizards of the Coast.
*Magic: The Gathering* é marca da Wizards of the Coast LLC. Os dados mostrados pertencem às respectivas lojas.
Até a versão 1.0.0, o programa se chamava "Buscador de Cartas MTG". O nome atual vem do "Boteco de Pedidos",
o aviso de pedidos da comunidade.

## Licença

[MIT](LICENSE). A letra de giz é a [Caveat](https://github.com/googlefonts/caveat), sob a licença SIL Open Font License
(`buscador/web/pagina/fontes/OFL.txt`).
