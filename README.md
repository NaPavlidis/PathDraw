# PathDraw

Automação para o **CorelDRAW**: pega as peças selecionadas e as **encaixa no
menor espaço possível** (nesting), na página ou numa chapa do tamanho que você
escolher. Serve para economizar material em impressão, corte a laser e CNC.

O PathDraw é um programa em Python com **janela própria** que controla o
CorelDRAW já aberto (via COM). Nenhum plugin é instalado no Corel e você não
precisa usar o terminal.

> **Novo nome:** o programa se chamava *Trace-Draw* e agora se chama
> **PathDraw** (o repositório também: `NaPavlidis/PathDraw`; o endereço antigo
> continua levando para o novo). Quem já instalou não precisa fazer nada: a
> pasta antiga (`%LOCALAPPDATA%\Trace-Draw`) e o atalho antigo continuam
> funcionando. Rodar o `instalar.bat` de novo troca o atalho pelo **PathDraw**.

> **Versão 2:** o encaixe usa o **contorno real** de cada peça. Peças
> pequenas entram nos **furos** e nos **vãos** das grandes (um disco dentro
> de um anel, peças dentro de uma moldura, um L encaixado no outro), e
> triângulos e formas tortas ficam mais juntos. Sobra menos material do que
> na versão 1, que encaixava pela "caixa" (o retângulo envolvente) de cada
> peça. O encaixe por retângulo continua disponível como opção rápida.

## Instalação (Windows)

O repositório é **privado**: para baixar, você precisa estar logado no GitHub
com a conta que tem acesso ao PathDraw.

1. **Baixe o instalador.** Logado no GitHub, abra a página do arquivo
   [`instalar.bat`](https://github.com/NaPavlidis/PathDraw/blob/main/instalar.bat)
   e clique no botão **Download raw file** (o ícone de seta para baixo, no
   canto direito, em cima do código). Salve onde quiser (por exemplo, em
   *Downloads*).
   - Se preferir: clique em **Raw** e aperte **Ctrl+S** para salvar. Confira
     que o nome ficou `instalar.bat` (e não `instalar.bat.txt`).
2. **Dê dois cliques no `instalar.bat`.** Se o Windows mostrar "O Windows
   protegeu o computador", clique em **Mais informações** e depois em
   **Executar assim mesmo**.
3. **Responda o que ele perguntar:** a pasta de instalação (aperte **Enter**
   para usar a padrão, `%LOCALAPPDATA%\PathDraw`; se o programa já estava
   instalado na pasta antiga, `%LOCALAPPDATA%\Trace-Draw`, a padrão é ela).
4. **Faça o login do GitHub quando a janela aparecer.** Na primeira vez, o
   Git abre a janela de login do GitHub (*Git Credential Manager*): escolha
   **Sign in with your browser** e entre com a sua conta. O Windows guarda o
   login; depois disso as atualizações acontecem sozinhas.
5. Espere o resumo no fim. Ele pergunta se você quer abrir o PathDraw agora.

O que o instalador faz sozinho:

- confere o **Git** e o **Python 3**; se faltar algum, instala com o `winget`
  (`Git.Git` e `Python.Python.3.13`). O Windows pode pedir permissão: clique em
  **Sim**;
- baixa o programa com `git clone` (não existe download por zip: o repositório
  é privado). Se o programa já estiver na pasta, só atualiza; os seus tamanhos
  salvos e opções (`config.local.json`) nunca são apagados;
- instala as dependências em duas etapas: primeiro as essenciais
  (`requirements-base.txt`: o **pywin32**, que conversa com o CorelDRAW) e
  depois o `requirements.txt` (os extras: o **pywebview**, da janela nova, e
  o **shapely**, do encaixe pelo contorno). Se só um extra falhar, ele avisa
  e segue: sem o pywebview, o PathDraw abre na janela clássica, com as
  mesmas funções; sem o shapely, encaixa por retângulo (com um aviso);
- cria o atalho **PathDraw** (com o ícone do programa) na **Área de
  Trabalho** e no **Menu Iniciar** (e apaga o atalho antigo *Trace-Draw* da
  mesma pasta, se houver). O atalho abre a janela sem a tela preta do console;
- mostra um resumo do que fez e dos avisos.

Para reinstalar ou consertar, rode o `instalar.bat` de novo (o que você
baixou ou o que está dentro da pasta do programa).

## Como usar

1. Abra o CorelDRAW com o seu desenho e **selecione as peças** que quer
   encaixar (um grupo conta como uma peça só: agrupe o que tiver que ficar
   junto).
2. Abra o **PathDraw** pelo atalho da Área de Trabalho.
3. Confira o cartão **CorelDRAW**: ele mostra se o Corel está aberto, o
   documento, o tamanho da página e **quantas peças estão selecionadas**. Se
   mudar a seleção no Corel, clique em **Atualizar**.
4. Siga os passos numerados da barra lateral (os padrões já servem para a
   maioria dos casos): **1 Peças e quantidades** (opcional: **Ler peças** e
   diga **quantas de cada peça** você quer; sem isso, cada peça entra uma vez),
   **2 Tamanho da página** (e a margem), **3 Como encaixar**, **4 Páginas e
   posição** e **5 Adesivo e SVG** (só para os botões ADESIVOS e SVG).
5. Enquanto não há resultado, a área **Resultado** mostra esse passo a passo.
6. Clique em **Simular** para ver o resultado sem mexer no desenho, ou em
   **ENCAIXAR** para mover as peças (e criar as cópias).
7. Não gostou? Aperte **Ctrl+Z uma vez** no CorelDRAW: tudo volta como
   estava (inclusive as cópias, as páginas criadas e o tamanho da página).

### Predefinições

No topo da barra lateral fica a seção recolhível **Predefinições** (a única que
abre já aberta) com o seletor **Predefinição**. Cada predefinição é um
conjunto completo de opções: chapa, espaçamento e margem (inclusive 0), rotação, modo, precisão, sobra,
páginas e as opções do ADESIVOS e do SVG. Escolher uma aplica tudo na hora.

Acima dessa seção, no alto da barra, há o **acesso rápido**: um botão por predefinição salva. Clicar
aplica na hora; fica destacada a que bate com as opções da tela (nomes longos terminam em reticências,
o nome inteiro aparece na dica). Passando de duas linhas, a faixa rola; sem predefinições, ela some.

- Vêm duas: **Adesivo** (margem 0 no encaixe) e **MDF** (os padrões do programa). Ajuste e salve.
- **Salvar** grava as opções atuais na predefinição escolhida (sobrescreve). **Salvar como…** pede só
  um nome e cria outra. **Renomear** e **Excluir** (com confirmação) mexem na escolhida.
- Mexeu em qualquer opção depois de escolher: aparece **(alterada)** (e um • no nome da lista) até você
  salvar ou escolher de novo. A predefinição nunca é mudada sozinha: só o botão Salvar a sobrescreve.
- Ficam no `predefinicoes.local.json` (ao lado do `config.local.json`, fora do git: sobrevivem às
  atualizações). O programa lembra a última usada. Quem não usa predefinições segue como antes
  ("Nenhuma (opções atuais)").
- **Exportar** abre o diálogo de salvar do Windows e grava um arquivo `.json` legível
  (`PathDraw-predefinicoes.json`) com todas as predefinições, ou só a selecionada (o programa pergunta na
  hora). **Importar** abre o diálogo de abrir e confere o arquivo: se não for um arquivo de predefinições do
  PathDraw, mostra uma mensagem clara e não muda nada. Se já existir uma predefinição com o mesmo nome,
  pergunta: **Substituir**, **Manter as duas** (a nova vira "Nome (2)") ou **Pular**. Serve para levar as
  predefinições de um PC para outro, mesmo com versões diferentes do PathDraw: campo que a sua versão não
  conhece é ignorado e campo que falta usa o padrão. O arquivo só tem opções, nunca caminhos do PC.
- Só na janela nova (web); a janela clássica (Tk) não tem o seletor.

### Peças e quantidades

- **Ler peças** lê a seleção (ou a página inteira) e mostra uma linha por
  peça: a **miniatura** do contorno, o **nome** (o do Gerenciador de objetos
  do Corel; sem nome, *Peça 1*, *Peça 2*...), o **tamanho** em mm e o campo
  **Quantidade** (padrão 1).
- A **peça original conta como uma**: quantidade 10 = a original mais 9
  cópias. **0** = a peça fica de fora (onde está).
- **Encher**: o máximo que couber daquela peça. Ela entra depois das outras
  e ocupa as sobras das chapas (inclusive furos e vãos); sozinha, enche uma
  chapa.
- **Quantidade para todas:** depois de **Ler peças**, digite um número (1 ou
  mais) em *Quantidade para todas* e clique em **Aplicar a todas** (ou aperte
  Enter): todas as peças da lista ficam com essa quantidade de uma vez (ex.: 50
  peças diferentes sem digitar uma a uma). Depois você ainda ajusta qualquer
  peça. As peças que estão em **Encher** *continuam* em Encher (a mensagem diz
  quantas; tire o Encher da peça se quiser dar um número a ela). Com as iguais
  **agrupadas**, cada linha (grupo) recebe o número. 0, negativo, decimal,
  texto e vazio são recusados com um aviso, e nada muda.
- As cópias são criadas no CorelDRAW só no **ENCAIXAR** (com *Duplicar* da
  original), já no lugar e no giro calculados. Tudo, cópias incluídas, vira
  **um único Ctrl+Z**.
- Se não couber tudo (peça maior que a chapa ou **Máximo de chapas**
  atingido), o resultado diz **quantas faltaram** de cada peça: a original
  que não coube fica onde está e as cópias que não couberam não são criadas.
- **Peças iguais:** se a seleção tiver cópias iguais da mesma peça (mesmo
  contorno, na mesma posição de giro, com tolerância de 0,3 mm), o cartão
  oferece **Agrupar as iguais**: cada grupo vira uma linha só, com a
  quantidade começando pelas que já existem (ex.: 4). Aumentando, as que
  faltam são criadas; diminuindo, as que sobram ficam onde estão (com um
  aviso). **Separar de novo** volta para uma linha por forma.
- O PathDraw **lê o contorno de cada peça uma vez só** (e guarda enquanto a
  janela estiver aberta): Simular, Encaixar e mudar as quantidades não leem o
  Corel de novo, e 100 cópias não custam 100 leituras. Se você mudar o
  tamanho ou girar uma peça no Corel, ela é lida de novo sozinha; se mexeu
  nos nós de uma peça sem mudar o tamanho, clique em **Ler peças** (o botão
  sempre relê tudo).

### Tamanho da página

São só 3 opções:

- **A4 (210×297)**, em pé.
- **Página atual do Corel:** a chapa é a **página inteira** do documento
  ativo (a largura e a altura reais da página). O tamanho é lido **na hora de
  simular e de encaixar**, então vale mesmo se você mudou a página depois de
  abrir o PathDraw; o tamanho lido aparece ao lado da opção. A **margem da
  chapa** (logo abaixo, no mesmo passo) também vale aqui. Nesta opção o
  "Mudar a página do Corel para este tamanho" fica desligado (não se aplica).
- **Personalizado:** digite a **largura** e a **altura** em mm (aceita
  vírgula: `1220,5`). O PathDraw avisa na hora se o valor não servir.
  Dentro de Personalizado ficam os **seus tamanhos salvos**: dê um nome
  (opcional, ex.: *Chapa MDF*) e clique em **Salvar**; clique num salvo para
  usar as medidas dele e no **×** para tirá-lo da lista.
- Os tamanhos salvos ficam no arquivo `config.local.json`, na pasta do
  programa (só no seu PC; ele não vai para o GitHub e não muda nas
  atualizações).
- Os tamanhos fixos das versões antigas (A3 a A0, 600 × 400, 1000 × 600,
  1200 × 900 e 1300 × 900) saíram da tela. Se um deles era o seu padrão, o
  PathDraw abre em **Personalizado** com as mesmas medidas (salve-o, se
  quiser tê-lo na lista).

### A janela

- As opções ficam na **barra lateral**, que acompanha o tamanho da janela. O
  botão no canto do cabeçalho **recolhe a barra** e a pré-visualização
  ganha a largura toda (clique de novo para mostrar). Só em janela muito
  estreita (menos de 700 px na escala do Windows; a 100%, 125% e 150% a janela
  padrão mostra a barra e o resultado lado a lado) a barra vira um painel que
  abre por cima da pré-visualização (Esc ou um clique fora fecha).
- A barra segue a ordem de uso: **Predefinições** (opcional) e os passos **1 Peças e quantidades** (inclui *Separar as
  partes dos grupos*), **2 Tamanho da página** (inclui a *Margem da chapa* e
  *Mudar a página do Corel*), **3 Como encaixar** (tipo, espaço, girar; em
  **Avançado**: precisão, limite de tempo, sobra, lado e marcar a sobra),
  **4 Páginas e posição** (várias chapas, máximo de chapas, páginas próprias,
  centralizar) e **5 Adesivo e SVG** (dpi e cor; em **Avançado**: regras
  antigas do SVG e o limite do MDF 6 mm, que só vale com elas ligadas).
  No pé da barra fica o **CorelDRAW** (estado da conexão e *Atualizar*).
  Clique no título para recolher ou abrir cada uma; fechada, ela mostra um
  resumo das opções ao lado do título. Passe o mouse sobre qualquer controle
  para ver a dica. Ao abrir o programa todas vêm fechadas, menos
  **Predefinições**. O PathDraw lembra só se a barra estava recolhida.
- A janela clássica (Tk, de reserva) continua com o layout antigo.

### Opções

| Opção | O que faz | Padrão |
|---|---|---|
| Encaixe | **Pelo contorno (economiza mais):** usa o desenho real de cada peça; peças entram nos furos e vãos das outras. **Por retângulo (rápido):** usa a caixa de cada peça (a versão 1). | pelo contorno |
| Precisão (só pelo contorno) | **Rápido:** curvas mais simplificadas, giros de 90° e uma tentativa. **Equilibrado:** bom resultado em pouco tempo (giros de 90°, algumas tentativas). **Máximo:** curvas mais fiéis, giros de 45° em 45° e várias tentativas até o limite de tempo. | equilibrado |
| Limite de tempo (só pelo contorno) | Quanto tempo (segundos) o PathDraw pode gastar procurando um encaixe melhor. A primeira tentativa sempre termina; se o tempo acabar no meio dela, as últimas peças vão no modo rápido (aparece um aviso). | 60 |
| Espaço entre peças | Distância mínima entre as peças (mm), medida entre os contornos (pelo contorno) ou entre as caixas (por retângulo). **Aceita 0**: as peças ficam encostadas, borda com borda, sem sobreposição nem fresta (adesivos cortados na guilhotina). Com 0 a espessura do contorno não conta (o tamanho é o da forma, `SizeWidth`/`SizeHeight`); com valor maior que 0, continua contando como antes. | 3 |
| Margem da chapa | Faixa livre na borda da chapa (mm). **Aceita 0** (peças encostam na borda da chapa). | 5 |
| Pode girar as peças | Pelo contorno: gira 0°, 90°, 180° e 270° (no Máximo, de 45° em 45°). Por retângulo: 0° ou 90°. Desligado: nenhuma peça gira (útil para veio da madeira ou estampa). | ligado |
| Separar as partes dos grupos | Desligado: um grupo é uma peça só (as partes ficam juntas). Ligado: cada parte de um grupo vira uma peça. | desligado |
| Separar cada peça em páginas próprias | Cada peça distinta, com as cópias dela, vai para as **suas próprias páginas novas**, com o nome da peça (*Suporte*; se precisar de mais de uma, *Suporte (1/2)*, *Suporte (2/2)*). A página atual não muda. Desligado: as peças se misturam nas chapas, o que economiza mais. | desligado |
| Máximo de chapas | Quantas chapas o PathDraw pode usar (vazio = sem limite). O que não couber é avisado. Com "Separar cada peça", vale para cada peça. | sem limite |
| Só a seleção / Página inteira | Encaixa só as peças selecionadas ou todas as formas da página. | só a seleção |
| Criar páginas novas / Lado a lado na mesma página | O que fazer quando as peças não cabem numa chapa: páginas novas do mesmo tamanho, ou chapas lado a lado na mesma página (separadas por 20 mm). | páginas novas |
| Mudar a página para o tamanho escolhido | A página atual passa a ter o tamanho escolhido (não vale para "Página atual do Corel"). | ligado |
| Centralizar na horizontal / na vertical | Depois do encaixe, move o conjunto encaixado inteiro (sem mudar a distância entre as peças) para o centro da página, em cada página. Com chapas lado a lado, o conjunto todo é um bloco só. A pré-visualização não mostra esse deslocamento, e a sobra não é marcada no Corel. | desligado |

O PathDraw **lembra** o tamanho e as opções da última vez.

### Como funciona o encaixe pelo contorno

1. O PathDraw **lê o contorno** de cada peça no CorelDRAW (só lê, nada no
   desenho muda): as curvas viram polilinhas com erro máximo de 0,5 mm
   (Rápido), 0,2 mm (Equilibrado) ou 0,1 mm (Máximo). Os furos (o miolo de
   um "O", de um anel, de uma moldura) são achados sozinhos. Um grupo vira a
   união das partes. A **espessura do contorno** (outline) conta como parte
   da peça.
2. As peças são encaixadas da **maior para a menor**. Cada uma vai para a
   posição mais "puxada" para um canto da chapa (ao longo do lado comprido),
   testando os giros permitidos, e só onde não encosta em nenhuma outra
   (respeitando o espaço). Os furos e vãos das peças já postas contam como
   espaço livre: é assim que uma peça pequena vai parar dentro de um anel.
3. Dentro do limite de tempo, o PathDraw tenta outras ordens de peças e
   outras direções e fica com o melhor resultado (menos chapas e, empatando,
   a última chapa mais compacta).
4. Antes de mexer no Corel, o resultado é **conferido com o desenho real**
   (sem simplificar): se houver qualquer sobreposição ou peça fora da chapa,
   nada é movido.
5. Cada peça é **girada em torno do mesmo ponto** usado no cálculo (o centro
   do contorno dela) e movida para o lugar. Tudo vira um único Ctrl+Z.

### O resultado

- **Simular:** calcula e mostra, sem mexer no Corel, o número de chapas, o
  **aproveitamento** de cada chapa e uma **pré-visualização** de cada chapa
  com as peças desenhadas (pelo contorno, a prévia mostra o **desenho real**
  das peças, com os furos vazados).
- **Aproveitamento:** pelo contorno, é a **área real** das peças (contorno
  menos furos) ÷ área da chapa. Por retângulo, é a área das **caixas** ÷ área
  da chapa, que parece maior do que o material realmente usado. Para
  comparar os dois, olhe o **número de chapas** (ou o espaço que sobra).
- **Sobra retangular (recomendado):** o PathDraw procura deixar o conjunto
  encaixado o mais retangular possível, com a frente reta, para a **sobra** da
  chapa ser um retângulo limpo, fácil de reaproveitar e de calcular de novo.
  Em **Sobra** escolha *retangular* ou *máximo aproveitamento* (que só
  procura encaixar mais apertado) e, em **Lado da sobra**, *direita*,
  *embaixo*, *esquerda* ou *em cima*. As escolhas são lembradas. A
  pré-visualização destaca o retângulo de sobra com as medidas em mm, e o
  resultado mostra o tamanho da sobra (L × A) e o aproveitamento. Marcando
  **Marcar a sobra no Corel**, o ENCAIXAR cria um retângulo de contorno fino na
  camada **Sobra** (que não imprime), desligado por padrão. Mais precisão e
  mais tempo dão uma frente ainda mais reta.
- **ENCAIXAR:** faz o mesmo e move as peças no Corel, com uma barra de
  progresso. Tudo vira **um único passo de desfazer** (Ctrl+Z).
- **Cancelar:** enquanto o PathDraw lê os contornos ou calcula, aparece o
  botão **Cancelar**: nada é movido. Depois que as peças começam a ser
  movidas no Corel, não dá mais para cancelar (use o Ctrl+Z no fim).
- Peças maiores que a chapa ficam onde estavam e aparecem num aviso. Com
  quantidades, o resultado mostra, por peça, quantas foram colocadas
  (*Suporte: 10 de 10*) e quantas faltaram.
- Na prévia, as cópias têm a mesma cor da original; com "Separar cada peça",
  cada chapa mostra o nome da página que vai ser criada.
- Enquanto o PathDraw mexe no Corel, a janela não fecha (para o passo de
  desfazer não ficar pela metade).

### Adesivo e SVG do PathToMesh

Os botões **ADESIVOS** e **SVG** ficam **na mesma barra do ENCAIXAR** (ao lado
dele, na área *Resultado* da janela web e na barra de Simular/ENCAIXAR da janela
Tkinter), com o mesmo tamanho e estilo; o relatório aparece na área Resultado,
como o do Encaixar. **ADESIVOS** roda só *Organizar adesivo/gravação* e **SVG**
roda só *Pronto para SVG (PathToMesh)*. As opções finas (dpi e cor do bitmap;
padrão 300 dpi, automática; e, desligadas por padrão, as regras antigas do SVG com o
limite do MDF 6 mm, 320 mm) ficam no cartão **Avançado:
adesivo e SVG**, na barra lateral. Quem abrir o PathDraw e não vir os botões está
numa versão antiga: clique em **Atualizar agora** no launcher e abra o programa de
novo. A linha de comando `--adesivo` e
`--pronto-svg` faz o mesmo. As duas funções trabalham na seleção do CorelDRAW (ou na
página inteira, se estiver marcada) e **não mudam o encaixe**. Cada uma é um único
Ctrl+Z.

**Organizar adesivo/gravação** (para as várias plaquinhas parecidas que depois
você arranja na página). O ADESIVOS **não procura contorno magenta nem cria
silhueta**. Nos objetos selecionados (ou na página, se nada estiver selecionado
e a opção da página inteira estiver marcada, como no Encaixar):

1. agrupa os objetos em **pilhas**: objetos que estão **um em cima/dentro do
   outro** (as **caixas** retangulares se sobrepõem; a forma/contorno nunca é
   lida). Objetos separados formam pilhas separadas (duas plaquinhas
   afastadas, cada uma com textos em cima, são duas pilhas). Só encostar na
   borda não junta;
2. em cada pilha, pega o objeto de **baixo** (o último na ordem de empilhamento:
   a peça **base**) e faz uma **cópia** dele (só a forma, no mesmo lugar). Se a
   base for um grupo, a cópia vira uma forma só (partes soldadas) e o relatório
   avisa;
3. converte **todos os objetos da pilha** (a base original também) em **um
   só bitmap**: 300 dpi (configurável), **fundo opaco, sem transparência** (o PowerClip já
   recorta pelo contorno da base; sem alfa o arquivo fica mais leve), anti-aliasing, em
   CMYK ou RGB (*Automática* usa o modo do documento; se o PathDraw não
   conseguir ler o modo, usa CMYK e avisa);
4. põe esse bitmap em **PowerClip** dentro da cópia da base, **sem deslocar
   nada**, **mantendo o contorno original** da base (o ADESIVOS não aplica
   mais o magenta; ele só entra ao clicar em **SVG**). Resultado: **um objeto
   por pilha** (nome "PathDraw adesivo"), que fica selecionado.

O bitmap tem **exatamente** a posição e o tamanho da base (até 0,2 mm): o que
passa das bordas é recortado e o contorno da base não entra na imagem. A pilha
**inteira** entra, mesmo que a base já seja um **PowerClip**: o conteúdo antigo
do PowerClip, os textos, as curvas e os objetos por cima viram **um bitmap só**.

O PathDraw confere que o resultado ficou no mesmo lugar e no mesmo tamanho da
base (até 0,3 mm) **antes** de apagar os originais. Se algo der errado numa
pilha, os **originais ficam intactos**, o que foi criado é apagado, a linha
`pilha X: ERRO, o original foi mantido (...)` aparece no relatório e vai para o
log; as outras pilhas seguem normalmente.

**Base que já tem PowerClip.** Só a **cópia** da base é esvaziada: o conteúdo
antigo do PowerClip é tirado e apagado da cópia (inclusive PowerClip aninhado
e conteúdo travado, que é destravado), para ela receber **só o bitmap novo**.
O bitmap continua sendo feito a partir dos originais, então a arte antiga
(que está dentro do PowerClip da base) entra nele. O original nunca é mexido.
Se algum conteúdo antigo não puder ser apagado, essa pilha falha (originais
intactos) e o caso vai para o relatório e o log.

**Muitas plaquinhas (lote, centenas).** O PathDraw lê a seleção, as caixas e
as pilhas **uma vez** no início e trabalha com referências aos objetos (não com
posições na lista do Corel); cada pilha é feita **isolada**, sem depender da
seleção do momento. Uma pilha com erro não para as outras. Durante o lote
`Optimization` fica ligada e `EventsEnabled`/`ScreenUpdating` desligados, e
tudo volta ao estado de antes no fim, mesmo com erro. No fim a seleção é
restaurada (os resultados novos + os originais das pilhas que falharam) e o
relatório termina com o resumo, por exemplo `120 pilha(s): 118 ok, 2 erro (com
erro: ...)`. Tudo é **um único Ctrl+Z**; num lote enorme esse desfazer pode
demorar um pouco. Duas plaquinhas só se juntam numa pilha quando se
**sobrepõem de verdade** (mais que 0,01 mm; só encostar não junta; o valor é
o parâmetro `tol_sobreposicao` de `organizar_adesivo`). O agrupamento usa
varredura pela borda esquerda, então 500 objetos não ficam lentos.

#### Como o ADESIVOS lê os objetos

0. **Símbolos primeiro:** se algum objeto da seleção for uma **instância de símbolo** do CorelDRAW (tipo
   "símbolo", descoberto só pelo tipo, uma leitura por objeto), ela é **revertida para objetos comuns** antes
   de tudo (`Shape.Symbol.RevertToShapes()`). Vale também para símbolo **dentro de grupo** (o PathDraw desce
   no grupo só para achar símbolos) e símbolo **dentro de símbolo** (repete até não sobrar nenhum). Só as
   instâncias da seleção são revertidas: a definição na biblioteca de símbolos e as outras instâncias do
   desenho não mudam. Os objetos resultantes ficam no lugar da instância (mesma posição e ordem de
   empilhamento) e seguem o fluxo normal abaixo; se a instância era a base, a base passa a ser o objeto de
   baixo da reversão. Se a reversão falhar, a pilha daquele símbolo é **pulada** (o original fica como
   estava) e aparece no resumo ("N pilhas: X ok, Y erro"). Tudo no mesmo desfazer (um Ctrl+Z).
   *(No Windows: confirmar o número do tipo "símbolo" e o nome `Symbol.RevertToShapes`.)*
1. **O que lê de cada objeto:** só a **caixa** (o retângulo que o envolve: esquerda, topo, direita, base),
   o tipo (para saber se é grupo) e a posição na ordem de empilhamento. **Não lê** contorno, curva, nós nem
   letras do texto: a forma do objeto não importa.
2. **Como forma as pilhas:** dois objetos ficam na mesma pilha se as suas caixas se sobrepõem de verdade
   (mais que 0,01 mm nos dois sentidos; só encostar não conta). Se A toca B e B toca C, os três formam uma
   pilha só. Objetos afastados formam pilhas separadas.
3. **Qual vira a base:** o objeto que está **embaixo** de todos na ordem de empilhamento da pilha.
4. **O que vira bitmap:** **todos** os objetos da pilha (a base também), juntos, num só bitmap
   (300 dpi, CMYK ou RGB). Os originais só saem depois de conferir que o resultado ficou no lugar certo.
5. **O que vai no PowerClip:** esse bitmap, dentro de uma **cópia** da base (só a forma, no mesmo lugar).
   Resultado: um objeto "PathDraw adesivo" por pilha.

**Pronto para SVG (PathToMesh)** deixa a peça com as cores que o PathToMesh
entende (o PathToMesh lê o **contorno** e exige a cor exata da tabela dele):

| Objeto | O que o PathDraw faz | Cor |
| --- | --- | --- |
| **PowerClip** (o resultado do ADESIVOS) | só o **contorno** vira magenta; preenchimento e conteúdo ficam como estão | `#ec268f` (Adesivo) |
| os demais, **sem contorno** | ganham contorno **branco** | `#fefefe` |
| os demais, **sem preenchimento** | ganham preenchimento **preto** | `#000000` |
| os demais, com contorno e/ou preenchimento | **mantêm as cores atuais** | (não muda) |

- Grupos: as partes de dentro são tratadas uma a uma (uma parte que seja
  PowerClip recebe o contorno magenta).
- O relatório diz o que foi feito em cada peça; "caso não tratado" só aparece
  se alguma peça der erro (ela fica como estava).
- **Regras antigas (desligadas por padrão)**: no cartão *Avançado* há a opção
  "SVG: usar também as regras antigas" (CLI: `--regras-antigas`). Ligada, antes
  da regra nova: cor única com **maior lado ≤ limite** (320 mm, campo
  *MDF 6 mm acima de* ou `--limite-mdf6`) fica branca `#fefefe` (MDF 3 mm); **maior
  que o limite** fica **10% preto** `#e6e7e8` (MDF 6 mm), preenchimento e
  contorno iguais. PowerClip continua só com o contorno magenta.
- **Gradiente** (sempre, também no *Limpar*, no *Exportar* e no *Sugerir
  materiais*): vira cor **chapada** (a **média** das cores) com contorno de acrílico,
  `#d2ae6d` (dourado) se a média for amarelada (matiz 35 a 65 graus, saturação ≥ 25%,
  brilho ≥ 35%), senão `#ed3237`. Contorno que já é de acrílico, resina ou base fica;
  adesivo (PowerClip ou contorno magenta) não muda. Um Ctrl+Z desfaz.
- Ordem sugerida: **ADESIVOS**, depois **SVG**.
- O PathDraw **não exporta SVG**. Ao exportar no CorelDRAW (Arquivo > Exportar
  > SVG), em **Estilos** escolha **Atributos de apresentação** (sem CSS
  interno), que é o que o PathToMesh lê.

#### Passo a passo de teste no CorelDRAW (ADESIVOS e SVG)

1. Num documento novo, desenhe **duas plaquinhas afastadas** (retângulos) e ponha
   **um ou dois textos em cima** de cada uma (um objeto sobre o outro).
   Dê cores diferentes a algumas peças e deixe uma sem contorno.
2. Selecione tudo (Ctrl+A) e clique **ADESIVOS**. Esperado: o relatório diz
   "N objeto(s) em 2 pilha(s)"; sobram **2 objetos**, cada um no mesmo lugar da
   plaquinha original (compare a posição X/Y e o tamanho), com um bitmap dentro
   (Objeto > PowerClip > Editar PowerClip mostra **um** bitmap com a base e os textos).
   O contorno de cada um **continua o original** (sem magenta). Teste também uma
   pilha cuja base **já é um PowerClip**, com 2 textos e outro objeto por cima: os
   4 viram **um** bitmap em PowerClip na base, sem nada solto.
   Ctrl+Z volta tudo num passo.
3. **Confira a ordem de empilhamento**: a cópia que recebe o PowerClip deve ter a
   forma da peça de **baixo**. Se for a de cima, avise: há uma chave
   (`PRIMEIRO_ITEM_E_O_TOPO`, em `corel_acabamento.py`) para trocar.
4. Com os resultados ainda selecionados, clique **SVG**. Esperado: o contorno dos
   PowerClip fica **magenta** (`#ec268f`) sem mudar o preenchimento nem o
   conteúdo. Em outros objetos (desenhe um retângulo sem contorno e outro sem
   preenchimento): o sem contorno ganha contorno **branco** e o sem preenchimento
   ganha preenchimento **preto**; quem já tem cores fica igual.
5. Um objeto grande (> 320 mm) de cor única **não** deve mudar de cor (a regra
   antiga só vale ligando a opção no cartão *Avançado*). Um objeto com gradiente
   fica chapado, com contorno de acrílico.
6. **Criar a base ao converter para SVG**: na aba **SVG**, logo abaixo dos botões
   ADESIVOS e SVG (em *Resultado*), está a opção "Criar a base ao converter para
   SVG (vale só para o botão SVG)". Ligue-a, ponha a predefinição de base escolhida
   (em *Enviar ao catálogo > Predefinições de base*) e clique **SVG**: a base é criada antes das
   cores, na página nova (veja abaixo). Se algum objeto copiado já tiver contorno de
   cor de base, não cria e avisa. (A janela Tk reserva também tem a opção.)
6b. **Transformar em adesivo** (na aba **SVG**, ao lado de "Criar a base ao converter para
   SVG"; também na janela Tk). Marcado, o botão **SVG** (que trabalha na cópia "PathDraw SVG")
   aplica a regra do **ADESIVO a TODOS os PowerClips da cópia**: os objetos que estão **por
   cima** do PowerClip e **totalmente dentro do contorno dele** entram junto, viram **1 bitmap
   em PowerClip** no recipiente e ele recebe o contorno **magenta** do SVG. **Exceção:** objeto
   que passa para **fora** do contorno do adesivo (o recipiente), **mesmo que só uma parte**,
   **não entra** e continua como peça à parte, convertida pelo SVG como sempre. Um objeto que
   está **por baixo** do PowerClip também fica à parte. Vale a **forma** do recipiente (não só
   o retângulo): as bordas do objeto (vértices e pontos a cada 1 mm) têm de cair dentro do
   contorno, com **folga de 0,2 mm** (a mesma do achatamento das curvas); os furos do
   recipiente contam como fora. Se a forma não puder ser lida, vale só a caixa (retângulo) e o
   relatório avisa. Um PowerClip sem nada por cima também vira bitmap (como no ADESIVOS).
   Desmarcado, o SVG é o de sempre. O botão **ADESIVOS** sozinho não muda. O relatório diz
   quantos objetos entraram e quantos ficaram à parte, com o motivo (passa para fora do
   contorno, por baixo, símbolo, travado, falha na montagem). Antes de criar a base, no mesmo
   clique; um Ctrl+Z desfaz a transformação.
   **Teste no PC:** faça um PowerClip (um retângulo ou forma com algo dentro); ponha por cima
   dele (a) um texto/objeto totalmente dentro, (b) um objeto que atravessa a borda, (c) um objeto
   bem longe e (d) um objeto por baixo. Selecione tudo, marque "Transformar em adesivo" e clique
   **SVG**. Na página nova "PathDraw SVG" deve haver: o PowerClip com **1 bitmap** e contorno
   magenta (o objeto (a) entrou), e os objetos (b), (c) e (d) soltos, convertidos como sempre.
   O relatório diz "1 objeto(s) entraram ... 2 ficaram à parte". Repita com a opção desmarcada:
   tudo igual ao SVG de antes. Com uma forma não retangular (círculo/triângulo), um objeto
   dentro da caixa mas fora da forma deve ficar à parte. Confira também o ADESIVOS sozinho.
7. **O SVG trabalha numa cópia, em página nova.** Ao clicar **SVG**, os objetos
   selecionados (ou os da página, se for o caso) são **copiados para uma página nova**
   do documento ("PathDraw SVG", mesmo tamanho, mesmo lugar). **Tudo** (base, magenta,
   cores, conversão) acontece só nessa cópia; os **originais ficam intactos** na página
   de origem. No fim a **página nova fica ativa** e o relatório avisa. Para descartar, apague
   a página nova; o Ctrl+Z desfaz uma etapa por vez (conversão, base, cópia). O botão
   **ADESIVOS** sozinho continua como era (trabalha nos próprios objetos).
8. **Cor da base criada**: o retângulo da base tem **o contorno de base** da predefinição e
   o **preenchimento na cor do fundo do troféu**, não mais preto. Regra: o fundo é o
   **maior objeto** (pela caixa) entre os copiados; se um **PowerClip** tem pelo menos 98%
   dessa área, ele ganha o empate. A cor é a do preenchimento dele: **sólido** = a cor;
   **gradiente** = a cor **média**; **PowerClip** = o preenchimento do recipiente (nos
   adesivos é a cópia da base, que guarda a cor original), ou, se o recipiente não tem
   cor, o maior objeto de dentro com cor. Se o maior não tem cor legível (bitmap,
   sem preenchimento), vale o **próximo maior** com cor; se nenhum tem, a base fica
   **preta** e o relatório diz isso ("base preta"). O PathDraw **não** calcula a cor
   predominante dos pixels de um bitmap. O relatório traz a linha "Base: preenchimento = cor do
   fundo #rrggbb (de onde veio)". Teste no PC: faça um troféu com fundo colorido
   (sólido, gradiente e um adesivo em PowerClip) e confira a cor da base na página nova.

## Enviar ao catálogo

Seção da barra lateral (janela nova). Para troféus guardados em
`CATALOGO/<MODALIDADE>/<CÓDIGO>/<CÓDIGO>.cdr`, um documento por vez.

**Fazer tudo** (só com o TraceDraw) é o botão principal: um clique para o troféu aberto. Lê o documento, tira a base em
perspectiva e põe a de verdade, aplica materiais e adesivo, confere, grava o SVG no catálogo e um CDR 25 novo
(`<nome>-pronto.cdr`). Vale o que estiver em **Ajustes automáticos** e **Salvar em**. O CDR original não é alterado e a
prévia da base não aparece: o clique já é a confirmação. A barra mostra a etapa e tem **Cancelar**, até começar a gravar.

- Já tem base de verdade: segue sem trocar.
- Não tem base: **cria** a Automática 3+6 mm no pé do troféu, sem apagar nada. Medalha sai sem base. Se o desenho
  pode já trazer uma base numa imagem, a conferência fica amarela: confira se não ficou com duas.
- Só para e pergunta se: há troféus lado a lado; não sabe o código ou a modalidade; o SVG ou o CDR já existe; a
  conferência deu vermelha.
- Uma etapa falhou ou você cancelou: ele diz o que houve e o desenho volta ao original.
- No fim, um resumo: o que foi feito, onde gravou, cores da base, medidas da ficha e o que conferir.

**Fazer tudo no servidor** (Linux, sem janela, um arquivo por vez; é o que o serviço do catálogo chama):

```sh
python3 fazer_tudo_servidor.py --tracedraw <binário> --cdr <original.cdr> --catalogo <raiz> --saida <pasta> \
    [--sem-base] [--previa <arquivo.png>]
```

Faz o mesmo que o botão numa cópia: o original e o catálogo não são escritos. O que ficou pronto vai para `--saida`
(`SVG/<código>.svg`, `SVG/<código>_Images/`, `<nome>-pronto.cdr`). Nenhuma pergunta é respondida sozinha; a última linha
da saída é um JSON com o resultado (`pronto`, `precisa_de_voce` ou `erro`).

PowerClip sem tamanho (uma medida abaixo de 0,5 mm) é ignorado no adesivo, com aviso: não vai para o SVG e o desenho
original não muda.

Ou vá por partes, de cima para baixo:

1. **Troféu**: **Ler documento** traz o código e a modalidade pelo caminho do `.cdr` (dá para corrigir).
2. **Preparar**: **Tirar base em perspectiva** (só com o TraceDraw: tira a base desenhada, põe a de verdade e já gera
   SVG, adesivo e CDR 25) e **Salvar em**. Depois de **Ler documento**, a etapa diz se há base em perspectiva, se já
   tem base de verdade ou se não achou. Embaixo aparece o que está no automático; se você mudar algum ajuste, aparece
   também "Mudado por você: ...". No CorelDRAW, a etapa explica o motivo e leva ao botão **Criar base agora**.
3. **Enviar**: **Exportar para o catálogo** e **Ver o que falta**, com os avisos e o resultado logo abaixo. No
   TraceDraw, se houver base em perspectiva, o exportar mostra a prévia e pergunta: **Tirar a base e exportar**,
   **Exportar como está** ou **Cancelar**. Nada sai sem você confirmar, e o CDR original não é alterado.

Embaixo ficam três grupos recolhidos. Cada um volta como você deixou e abre sozinho quando um resultado ou um
erro depende dele:

- **Ajustes automáticos**: forma e tamanho da base, página 3d, deixar pronto para o PathToMesh, procurar base em
  perspectiva ao exportar (ligado), adesivo em bitmap, altura e largura do troféu, opções de SVG do Corel e **Pasta CATALOGO**.
- **Corrigir à mão**: Conferir, Limpar, os materiais, Criar base agora e Ignorar seleção.
- **Predefinições de base**: escolher, marcar como padrão, salvar a base selecionada e editar as bases.

O que cada um faz:

- **Conferir**: semáforo e avisos com as cores do PathToMesh; clicar no aviso seleciona a peça.
- **Limpar** (opcional): junta preenchimento e contorno, apaga linhas soltas e invisíveis, texto em
  curvas. Tudo no relatório; um Ctrl+Z desfaz.
- **Sugerir materiais**: lista peça e material com o motivo e mostra a prévia no Corel (cópias por cima,
  as peças não mudam). Corrija na lista e clique em **Aplicar** (ou **Descartar prévia**). Ordem: regras
  aprendidas; gradiente = acrílico (e vira cor chapada ao Aplicar); contorno já da tabela fica; PowerClip =
  adesivo; transparência = acrílico transparente; dourado = acrílico dourado; a maior peça por trás = MDF 3 mm
  (6 mm se o maior lado passar de 320 mm).
- **Peça transparente** (Sugerir materiais, botão SVG, Exportar, Limpar e Trocar base): sem contorno, com contorno
  que não é material, com o preto padrão ou com o branco de MDF 3 mm, ganha o contorno de **acrílico transparente
  `#fff212`** (também dentro de grupo transparente). A transparência do objeto continua no desenho e no SVG.
  Outro material que você escolheu fica; se for MDF ou base, o relatório avisa. PowerClip continua adesivo.
- **Regras aprendidas**: as correções viram regras no seu PC (`materiais.local.json`); clique para apagar.
- **Adesivo sempre em bitmap** (ligado): ao Limpar e ao Exportar, o conteúdo de cada PowerClip vira um
  bitmap só, no mesmo formato e lugar (DPI e cor do passo Adesivo e SVG).
- **Base**: se a página não tiver peça de base, ela é criada ao exportar (Dupla 3+6 mm, Simples 6 mm,
  Simples 3 mm ou a sua) e mostrada antes de gravar; **Criar base agora** cria já (Ctrl+Z desfaz);
  **Salvar base selecionada** mede uma base desenhada por você. Em **Editar as bases**:
  duplicar, renomear, excluir; **Padrão** é a que vem escolhida ao abrir.
- **Ignorar seleção**: tira do SVG a base desenhada em perspectiva (camada oculta).
- **Exportar para o catálogo**: grava `<CÓDIGO>/SVG/<CÓDIGO>.svg` (página atual) com a ficha dentro.
- **Ver o que falta**: troféus sem SVG ou com SVG mais antigo que o `.cdr`.

Nada é enviado pela rede: a pasta CATALOGO sincronizada leva o arquivo ao servidor.
Roteiro de teste: `TESTE-ENVIAR-CATALOGO.md`.

## Quando o CorelDRAW não conecta

O PathDraw procura o CorelDRAW de qualquer versão (do X7 ao **CorelDRAW 2025**,
versão 27, e as que vierem depois): primeiro o nome genérico
`CorelDRAW.Application`, depois todos os `CorelDRAW.Application.<versão>` que
estão no registro do Windows, do mais novo para o mais velho. Quando conecta, o
cartão **CorelDRAW** mostra a versão (por exemplo, *CorelDRAW 2025 (27.1.0.128)*).

Se não conectar, o cartão mostra o botão **Copiar diagnóstico** (e **Ver
detalhes**): o texto diz o que existe no registro, o erro de cada tentativa
(com o código HRESULT), se o Python é 64 bits e se o PathDraw está como
administrador. Cole esse texto para quem está ajudando. As causas mais comuns:

- o CorelDRAW não está aberto (abra-o, de preferência com o desenho, e clique
  em **Atualizar**);
- falta o componente **Visual Basic for Applications** (VBA) no CorelDRAW:
  Painel de Controle > Programas > CorelDRAW > **Modificar** > **Utilitários**
  > marque *Visual Basic for Applications*; depois abra o Corel de novo;
- o CorelDRAW e o PathDraw abertos com privilégios diferentes (um "como
  administrador" e o outro não): abra os dois do jeito normal.

## Launcher e atualização

O atalho abre o **launcher**: um painel pequeno, com o mesmo visual do programa
e **igual ao do PathToMesh**. Ele **não abre o programa sozinho**: mostra os
cartões abaixo e o programa só abre quando você clica no botão grande
**▶ Abrir o app** (o launcher se fecha em seguida). Ao abrir, ele confere tudo
em segundo plano, sem janelas de console:

- **Versão** (botões *Atualizar agora* e *Procurar de novo*): procura atualização
  no GitHub. Numa pasta instalada pelo `instalar.bat` (clone `git`, com o login
  guardado na instalação) usa o `git`; "Atualizar agora" pergunta (**Sim / Não**)
  e faz o `git pull --ff-only`, protegendo antes o `config.json` antigo (se
  existir) para nada se perder; o `config.local.json`, com os seus tamanhos e
  opções, nunca é mudado. Se a atualização mudou o próprio launcher, ele mostra
  **Atualizado, reiniciando…** e se abre de novo (no máximo 1 vez por
  atualização). Depois da atualização ele confere as dependências de novo.
  **Atualização automática:** ao abrir, se há versão nova e você ainda **não**
  clicou em *Abrir o app*, o launcher baixa e aplica sozinho, mostrando o
  progresso na própria tela, e volta ao estado pronto (se o próprio launcher
  mudou, ele reinicia sozinho). Se você já clicou em *Abrir o app*, a
  atualização fica para a próxima abertura; se clicar *durante* a atualização,
  ele espera terminar e então abre (e, se a atualização mudou o próprio
  launcher, ele não reinicia: abre o app e avisa para reabrir o launcher
  depois). Se falhar (sem rede etc.), mostra um aviso
  curto e deixa abrir a versão atual. Ele nunca abre o app sozinho.
  Numa pasta que não é um clone git, o launcher tentaria a API do GitHub e o
  download em zip, mas isso só funciona com repositório **público**: o PathDraw
  é privado, então ele avisa para rodar o `instalar.bat` (no PathToMesh, que é
  público, o zip funciona);
- **Dependências** (*Instalar de novo*): roda o `pip` (primeiro o
  `requirements-base.txt`, com o pywin32; depois o `requirements.txt`, com o
  pywebview e o shapely). Se só os extras falharem, avisa e o programa abre
  mesmo assim (janela clássica e/ou encaixe por retângulo). O `pip` roda a cada
  abertura do launcher e no botão (não há mais o selo `dependencias.ok`);
- **CorelDRAW** (*Conferir de novo*): confere se o CorelDRAW está instalado
  (só lê o registro do Windows) e se o pywin32 (a ponte com ele) carrega. O
  launcher **nunca abre o CorelDRAW**: abra à mão quando for usar;
- **TraceDraw (opcional)** (*Conferir de novo*, *Indicar pasta...*): se ele
  estiver instalado e fechado, o launcher **abre o TraceDraw junto**, uma vez a
  cada abertura do launcher (se você fechar depois, ele não reabre; se já estava
  aberto, não abre outra janela). Fechar o launcher não fecha o TraceDraw. Para
  não abrir, desmarque **Abrir o TraceDraw junto** no cartão (fica lembrado).
  Com ele fechado, ou se a abertura falhar, aparece o botão *Abrir TraceDraw*;
- **Logs de erro** (*Abrir pasta de logs* e *Enviar agora*): envia os logs novos,
  já higienizados, para a branch `logs` do GitHub (se houver login); senão, ficam
  só no PC.

Enquanto trabalha, aparece um bloco de **detalhes** (com *Ocultar*) que some sozinho
se não houver mensagem. Se o programa não abrir, o launcher fica aberto, mostra o
erro numa caixa e grava o log. Os cartões e os avisos mostram só uma frase curta; o
texto completo fica em **Ver detalhes**, recolhido, com o botão *Copiar*.

- Se a atualização disser que não tem acesso, o login do GitHub pode ter
  expirado: rode o `instalar.bat` de novo e faça o login.
- A atualização automática só funciona na branch `main`.
- Os atalhos antigos (`launcher.pyw`, `pathdraw.bat`, `trace_draw.bat`) continuam
  funcionando. O instalador (`instalar.ps1`) segue os mesmos 6 passos do
  PathToMesh (Python, Git, pasta, dependências, configuração e CorelDRAW, atalhos).

## Erros

Se algo der errado, o PathDraw grava um arquivo `logs/erro-*.log` na pasta
do programa (botão **Logs** abre a pasta). Os logs são **higienizados**: não
têm caminhos do seu PC, nome de usuário, e-mail, senhas nem os nomes dos seus
tamanhos salvos.

**Erros dentro do programa.** Toda vez que ENCAIXAR, Simular, ADESIVOS ou SVG
terminam com **ERRO, aviso ou exceção** (por exemplo `pilha 3: ERRO ... com_error`),
o programa grava sozinho um `logs/erro-AAAAMMDD-HHMMSS.log` com: a ação, o
relatório completo que apareceu na tela, o traceback (se houve exceção), a versão
do PathDraw (sha) e a versão do CorelDRAW. Caminhos e usuário viram
`<CAMINHO>`/`<USUARIO>`, como nos logs do launcher. Execuções **sem** erro não
gravam nada; para gravar também essas, crie um arquivo vazio chamado
`registrar-tudo` dentro da pasta `logs` (ou use a variável de ambiente
`PATHDRAW_REGISTRAR_TUDO=1`). Apague o arquivo para desligar.
Depois de gravar, o programa envia os logs novos para a branch `logs` do GitHub
**em silêncio**, em segundo plano (a mesma função do launcher, sem travar a tela
e sem pedir login): se não houver login, o log fica na pasta e vai no próximo
envio (ao abrir o launcher ou em *Enviar agora*). Você não precisa mais copiar
e colar o erro.

## Janela nova e janela clássica

As janelas normais (launcher e programa) usam o **pywebview** (com o WebView2,
que já vem no Windows 10 e 11). Se o pywebview não estiver instalado (na
primeira vez, o launcher abre antes de instalá-lo) ou a janela nova não abrir,
elas abrem na **janela clássica** (Tkinter), com as mesmas funções. Para abrir
direto a clássica: `launcher.bat --tk` (o programa também abre na clássica).

## Linha de comando (opcional)

Quem preferir o terminal ainda pode usar o `pathdraw.py` (ou dar dois
cliques no `pathdraw.bat`, que pergunta as opções). Os nomes antigos
(`trace_draw.py` e `trace_draw.bat`) continuam funcionando: só chamam os novos.

```
py pathdraw.py --chapa 600x400 --espaco 3 --margem 5
py pathdraw.py --chapa 1220x2440 --rotacao 0 --pagina-inteira
py pathdraw.py --precisao maximo --limite-tempo 120
py pathdraw.py --modo retangulo --simular
py pathdraw.py --quantidade 1=50 --quantidade 2=10 --encher 3
py pathdraw.py --quantidade 20 --separar-paginas
py pathdraw.py --quantidade-todas 50 --quantidade 2=10 --encher 3
py pathdraw.py --adesivo --dpi 300 --modo-cor auto
py pathdraw.py --pronto-svg --limite-mdf6 320
```

`--adesivo` (com `--dpi N`, padrão 300, e `--modo-cor auto|cmyk|rgb`) e
`--pronto-svg` (com `--regras-antigas` e, nelas, `--limite-mdf6 MM`, padrão 320)
rodam no lugar do encaixe e imprimem uma linha por pilha/peça; use um de cada vez (veja *Adesivo e SVG do
PathToMesh*).

Opções: `--chapa LxA`, `--espaco MM`, `--margem MM`, `--rotacao 0|90`,
`--modo contorno|retangulo`, `--precisao rapido|equilibrado|maximo`,
`--limite-tempo S`, `--sobra retangular|maximo`,
`--lado-sobra direita|embaixo|esquerda|cima`, `--marcar-sobra`, `--separar-grupos`, `--pagina-inteira`, `--mesma-pagina`,
`--manter-pagina`, `--simular`, `--perguntar` e, para as quantidades,
`--quantidade-todas N` (a mesma quantidade, 1 ou mais, em todas as peças; as
opções individuais abaixo valem mais que ela), `--quantidade N` (todas as peças) ou `--quantidade P=N` (a peça P, na ordem da
seleção, a partir de 1), `--encher P`, `--agrupar-iguais`, `--separar-paginas`
e `--max-chapas N` (veja `py pathdraw.py --help`). Com `--agrupar-iguais`, o
número P é o da primeira forma de cada grupo.

## Limitações

Do encaixe pelo contorno (v2):

- É uma **heurística** (encosta cada peça o mais perto possível de um canto,
  da maior para a menor), não a solução perfeita. Em geral economiza bem
  mais que o retângulo, mas um encaixe feito à mão com muito cuidado ainda
  pode ganhar em casos especiais.
- As curvas viram polilinhas (erro de até 0,1 a 0,5 mm, conforme a
  precisão). Para não haver risco de encostar, o cálculo arredonda **para
  fora**: o espaço real entre as peças sai igual ou um pouco maior (até uns
  0,5 mm) que o pedido.
- Uma peça grande **não "abraça"** uma pequena já posta: as peças vão da
  maior para a menor, então são as pequenas que entram nos furos das
  grandes.
- Ler o contorno custa uma chamada ao Corel por nó: desenhos com milhares de
  nós (textos longos, traçados de imagem) demoram mais para ler. Com muitas
  peças, prefira **Rápido** ou aumente o limite de tempo.
- Giros de 45° (Máximo) deixam peças inclinadas; desligue "Pode girar" se a
  peça tem sentido (veio, estampa, texto).
- Imagens (bitmaps) e objetos sem curva legível entram pelo retângulo (com
  um aviso).
- Precisa do **shapely** (instalado junto). Sem ele, o encaixe é por
  retângulo.

Das quantidades:

- Tempo de referência (medido aqui, num computador lento, com um CorelDRAW de
  mentira; no Windows tende a ser mais rápido): **1 peça × 100 cópias** pelo
  contorno leva cerca de 1 s no Rápido e 2 a 6 s no Equilibrado (calcular e
  criar as cópias); por retângulo, menos de 0,1 s. Criar as cópias no
  CorelDRAW de verdade ainda não foi cronometrado.
- "Encher" pode ir até 2000 cópias por peça.
- "Peças iguais" compara o contorno na **mesma posição de giro**: uma cópia
  girada 90° no Corel é tratada como outra peça.
- As cópias são criadas na mesma camada da original (e levadas para a página
  da chapa, quando há várias).

Gerais:

- Formas **travadas** e as das camadas mestra/guias são ignoradas.
- Por retângulo, o tamanho de cada peça é o do Corel **sem a espessura do
  contorno** (outline). Com contornos grossos, aumente o espaço entre peças.
- Separar as partes dos grupos mexe nas partes **dentro** do grupo (o grupo
  continua existindo). Se precisar de mais de uma chapa, prefira **Lado a
  lado na mesma página** ou desagrupe antes: levar uma parte de grupo para
  uma página nova depende do CorelDRAW aceitar tirá-la do grupo.
- Só funciona no **Windows**, com o CorelDRAW (X7 ou mais novo, inclusive o
  2025) aberto.

## Estrutura do código

```
instalar.bat       instalador (o que você baixa): Git, clone do repositório privado e instalar.ps1
instalar.ps1       instalador completo: Python, Git, programa, pip em 2 etapas, atalhos e resumo
launcher.pyw       abre o launcher sem console (é o que o atalho usa)
launcher.bat       abre o launcher com console (para ver erros); aceita --tk
launcher.py        o launcher (igual ao do PathToMesh): atualização (git ou zip), dependências (pip),
                   CorelDRAW, logs, reinício depois de atualizar, abrir_app (só no clique) e a
                   janela Tkinter de reserva
launcher_web.py    a janela nova do launcher (pywebview): a ApiLauncher que a tela chama
tracedraw_abrir.py o cartão do TraceDraw no launcher: conferir e abrir junto (a mesma lógica nas duas janelas)
pathdraw_app.py    o programa: Controlador (Corel, tamanhos, simular, encaixar) e a janela Tkinter
app_web.py         a janela nova do programa (pywebview): a Api que a tela chama
ui_web/            as telas: launcher.html/.js/.css (launcher), app.html/.js (programa); o mesmo
                   visual (tema.css e estilo.css)
configuracao.py    tamanhos (A4, página atual, personalizado e os salvos), validação e o config.local.json
predefinicoes.py   predefinições (Adesivo, MDF e as suas): aplicar, salvar, renomear, excluir, exportar/importar (.json), predefinicoes.local.json
servico.py         ler a lista de peças, simular e encaixar a partir da janela: quantidades,
                   peças iguais, resumo e dados da pré-visualização
nesting/acabamento.py     regras puras do adesivo e do SVG do PathToMesh (pilhas, regra de cores, regras antigas, posição)
corel_acabamento.py       a ponte COM fina dessas duas funções (cópia da base, bitmap único, PowerClip, cores)
registro_erros.py  logs/erro-*.log higienizados; git e subprocessos sem janela de cmd
tema_janela.py     cores do tema, ícone e barra de título do Windows nas cores da janela
assets/icones/     ícone do PathDraw (.svg, .png e .ico; provisório)
pathdraw.py        linha de comando (opcional); pathdraw.bat pergunta as opções
trace_draw*.py/.bat os nomes antigos (Trace-Draw): só chamam os novos, para atalhos antigos
corel.py           ponte com o CorelDRAW (COM): acha o Corel (registro + diagnóstico), lê a
                   seleção e os contornos (DisplayCurve, Béziers, furos, grupos) com cache por
                   forma (StaticID), move, gira (RotateEx em torno do ponto de referência),
                   cria as cópias (Duplicate) e páginas (com nome)
nesting/           núcleo de encaixe, sem COM
  modelos.py       Peca, Colocacao, Resultado (relatório e aproveitamento)
  sobra.py         sobra retangular: referencial girado para os 4 lados, retângulo da sobra
  maxrects.py      v1: algoritmo MaxRects para uma chapa (Python puro)
  encaixe.py       v1: várias chapas, espaçamento, margem, rotação, escolha do melhor
  geometria.py     v2: achatamento de Bézier e montagem de contornos com furos (Python puro)
  contorno.py      v2: encaixe pelo contorno (shapely): posições candidatas, teste de colisão,
                   peça dentro de peça, giros, várias chapas, precisão, tempo e cancelar
  quantidades.py   quantidades e "encher a chapa", peças iguais, uma peça por página (Python puro)
```

As cópias de uma peça usam a **mesma preparação** (contorno, espaço em volta e
giros calculados uma vez só), e ordens de peças que dão a mesma sequência (por
exemplo, só cópias de uma peça) não são tentadas duas vezes. Pedaços do espaço
livre pequenos demais para a peça (vãos já fechados entre as cópias) não geram
posições candidatas.

Por retângulo, o núcleo tenta várias ordens de peças e várias regras de
escolha do MaxRects e fica com o melhor resultado: menos chapas e, empatando,
a última chapa mais compacta. Pelo contorno, faz o mesmo com ordens de peças
e direções de "gravidade", dentro do limite de tempo.
