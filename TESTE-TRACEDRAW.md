# Usar o PathDraw com o TraceDraw (ENCAIXE, BASE, SVG, ADESIVO, ENVIAR AO CATÁLOGO e MATERIAL SUGERIDO)

O CorelDRAW continua sendo o padrão e nada muda nele. O TraceDraw é opcional.

## 1. Instalar o TraceDraw
1. Baixe o instalador do Windows (o arquivo que termina em `-setup.exe`) em
   https://github.com/tracedraw/tracedraw/releases e instale (ou use a versão portátil em zip).
2. Abra o TraceDraw uma vez.

## 2. Ligar a opção que deixa o PathDraw mexer no desenho aberto
1. No TraceDraw: **Options > Global > General**.
2. Marque **"Let AI agents on this computer edit the open drawing (MCP)"**.
3. A barra de status mostra a porta. A opção só aceita programas deste PC (127.0.0.1, com uma senha
   que o TraceDraw grava em `%APPDATA%\TraceDraw\mcp-window.json`). Desligue quando não for usar.

## 3. Conferir no launcher
Funciona com qualquer forma de instalação (instalador, portátil, **Microsoft Store**, winget, Chocolatey). O cartão
**TraceDraw (opcional)** mostra só uma frase:

| O cartão diz | O que fazer |
|---|---|
| Não encontrado neste PC. É opcional. | Se está instalado: **Indicar pasta...** |
| Instalado e fechado. | Nada (não é erro). **Abrir TraceDraw** abre |
| Abrindo o TraceDraw... | Esperar (até uns 30 s); **Abrir o app** continua livre |
| Aberto e conectado (versão X). | Tudo certo |
| Aberto, mas com a conexão desligada. | Ligar a opção do passo 2 e **Conferir de novo** |
| Aberto, mas não respondeu. | Fechar as caixas de diálogo do TraceDraw e **Conferir de novo** |
| Aberto, mas a versão X é antiga demais. | Atualizar o TraceDraw |
| Não deu para abrir o TraceDraw. | **Abrir TraceDraw** tenta de novo; o motivo está em **Ver detalhes** |

**Ver detalhes** abre o diagnóstico completo (instalações, pastas procuradas, o que conferir), com **Copiar**.
**Indicar pasta...** escolhe à mão a pasta de preferências do TraceDraw (a que tem o `mcp-window.json`, ou a pasta do
pacote da Store). Também dá para pôr o exe em `config.local.json`:
`"tracedraw_exe": "D:\\Programas\\TraceDraw\\tracedraw.exe"`.

### Testar a abertura automática
1. TraceDraw fechado, abra o launcher: o TraceDraw abre sozinho, sem documento, e o cartão chega a "Aberto e conectado".
   Confira se a janela dele não tomou a frente do launcher (depende do TraceDraw respeitar o pedido do Windows).
2. Feche o launcher: o TraceDraw continua aberto. Abra o launcher de novo: **não** pode abrir uma segunda janela.
3. Desligue a opção do passo 2 no TraceDraw, deixe-o aberto e abra o launcher: não abre outra janela e diz onde ligar.
4. Com o launcher aberto, feche o TraceDraw e clique **Conferir de novo**: "Instalado e fechado.", sem reabrir.
5. Desmarque **Abrir o TraceDraw junto**, feche os dois e abra o launcher: o TraceDraw não abre, e a caixinha continua
   desmarcada. Marque de novo.
6. O **CorelDRAW** não pode abrir em nenhum momento; o cartão dele diz "Instalado. Abra manualmente quando for usar.".
7. No PathDraw, com o TraceDraw fechado e escolhido: a seção mostra uma frase curta e o resto em **Ver detalhes**.

**Se ainda falhar**, mande o texto de **Ver detalhes** (botão **Copiar**) do cartão do TraceDraw e o arquivo mais novo
de `logs/` do PathDraw (`erro-*.log`/`tempo-*.log`).

## 4. Testar o encaixe
1. No TraceDraw: abra ou desenhe algumas peças e **selecione** as que vão ser encaixadas.
2. No PathDraw, seção do programa de desenho (a última da barra): **Programa de desenho = TraceDraw**
   (fica salvo; para voltar, escolha CorelDRAW).
3. Clique em **Atualizar**: deve aparecer "Conectado · TraceDraw <versão>" e o número de peças selecionadas.
4. **Simular** (só mostra a prévia) e depois **ENCAIXAR**. Um **Ctrl+Z** no TraceDraw desfaz o encaixe inteiro.
5. A aba LOG mostra o tempo (`MCP ler a seleção`, `MCP aplicar o encaixe`) como no Corel.

## 5. Testar a BASE (aba SVG, seção "Enviar ao catálogo")
Os botões daqui ficam nos grupos recolhidos **Corrigir à mão** e **Predefinições de base**.
1. No TraceDraw: um troféu com peças de material (contorno #fefefe, #e6e7e8, #ed3237...). Selecione as peças
   (sem seleção vale a página toda) e escolha a predefinição de base.
2. **Criar base agora**: aparecem 1 ou 2 retângulos atrás de tudo, na largura da seleção, preenchimento preto
   e contorno da cor da base. Um **Ctrl+Z** apaga a base. Clicar de novo com a base lá = recusa ("já tem base").
3. Selecione só a base e clique **Salvar base selecionada**: grava a predefinição medida.

### Fazer tudo (só no TraceDraw)
Use uma cópia da pasta de um troféu, dentro de uma pasta `CATALOGO/<modalidade>/<código>`.
1. Abra o KAR25001 no TraceDraw e, no PathDraw, clique em **Fazer tudo** (nem precisa de **Ler documento**). A barra,
   embaixo do botão, mostra cada etapa. No fim, confira o resumo: SVG, CDR 25, cores da base, medidas e o que conferir.
2. Abra a pasta: um SVG em `SVG` e o `KAR25001-pronto.cdr`. O `KAR25001.cdr` continua com a data antiga.
3. Abra o original e clique de novo: ele pergunta do SVG e depois do CDR que já existem. Escolha **Cancelar**: nada muda.
4. Clique outra vez e, no meio, em **Cancelar**: o desenho volta ao que era e nada é gravado.
5. Abra o `KAR25001-pronto.cdr` e clique em **Fazer tudo**: não troca a base nem cria outra; sai um CDR com outro nome.
6. CAM25004: ele pergunta, porque a base faz parte do desenho. **Exportar sem trocar a base** envia como está.
7. Um arquivo fora da pasta CATALOGO: ele pergunta o código e a modalidade antes de tudo.
8. Repita com o KAR25024 (tem adesivo dentro de grupo): tem de terminar sem o erro "objeto sumiu", com os adesivos no lugar.
   Se um adesivo não converter, aparece qual é e a medida dele, o desenho volta como estava e nada é gravado.

### Exportar com a base em perspectiva (só no TraceDraw)
1. Abra uma cópia do KAR25001 no TraceDraw e, no PathDraw, clique em **Ler documento**. Na etapa **Preparar** aparece
   **Base em perspectiva encontrada**. Num `-pronto.cdr` aparece **Já tem base de verdade**; no CAM25004, **Não achei
   base separada**.
2. Clique direto em **Exportar para o catálogo**: abre a prévia (o que sai, forma, tamanho e cores), com três escolhas:
   - **Cancelar**: nada muda, e a sua seleção volta;
   - **Exportar como está**: exporta com a base desenhada, como antes;
   - **Tirar a base e exportar**: tira a base, grava **um** SVG em `CATALOGO/modalidade/código/SVG` e o `-pronto.cdr`
     (em **Salvar em**; vazio = ao lado do original ou, se o PathDraw não souber onde ele está, na pasta do troféu).
   Se o SVG já existe, ele pergunta antes de substituir. O CDR original não muda.
3. Exporte de novo: não pergunta mais da base e não cria outra.
4. Em **Ajustes automáticos**, desmarque **Ao exportar, procurar base em perspectiva**: exporta direto. Feche e abra o
   PathDraw: a caixinha continua desmarcada. Marque de novo.
5. Com o CorelDRAW escolhido: a etapa Preparar diz que isso só existe no TraceDraw, e exportar não faz pergunta nova.

### Tirar base em perspectiva (só no TraceDraw)
Tira da primeira página (LAYOUT) a base desenhada em 3D, põe a base de verdade e já deixa o troféu pronto para o
PathToMesh. O arquivo original nunca é alterado: sai um CDR novo.
1. Abra um troféu com base desenhada (KAR25001, AUT26001, AUT26002, HIP26001 ou KAR25003), sem nada selecionado, e clique
   **Tirar base em perspectiva**.
2. Aparece a prévia: o que sai (fica **selecionado no TraceDraw**), a **forma** achada, o tamanho das duas chapas, o que
   vai junto (plaquinha) e **onde vai gravar**. Nada mudou ainda. Se a forma estiver errada, clique **Usar redonda** ou
   **Usar retangular**. **Cancelar** deixa tudo como está.
   A prévia diz também a **cor das duas chapas e de onde veio** cada uma: a **interna** (encostada no fundo) tem a cor da
   peça de fundo do troféu, e a **externa** tem a segunda cor que mais aparece nele. Para trocar uma delas à mão, clique no
   quadradinho de cor na própria janela: a prévia é refeita. **Automática** volta à cor calculada. As duas chapas não
   podem ficar com a mesma cor (ele recusa e explica).
3. **Tirar a base**: a barra anda pelas etapas e no fim há:
   - na página do layout, só a base trocada (com as duas cores da prévia, centrada no pé do troféu);
   - uma página nova **PathDraw SVG** com os materiais e o adesivo prontos;
   - `<nome>-pronto.cdr` (CorelDRAW 25) ao lado do original e `SVG/<nome>.svg` com a pasta `<nome>_Images`.
4. KAR25003: a base tem de sair **redonda** (118 e 108 mm). KAR25001: 197 x 97 mm (medida da página 3d). AUT26001: saem
   as **4** chapas da base antiga; ficam a pista, o adesivo triangular e a plaquinha.
   Cores esperadas (interna / externa): KAR25001 preta / dourada; KAR25003 preta / cinza; KAR25010 preta / dourada; AUT26001,
   AUT26002 e AUT26004 preta / cinza; HIP26001 preta / dourada **com aviso** (as peças dele são todas pretas e o maior
   adesivo é uma imagem, então vale o dourado padrão). As cores são as mesmas no layout e na página PathDraw SVG, onde
   um tom de gradiente ou escolhido à mão pode mudar um pouco, porque ali as cores viram CMYK, como nas peças.
5. Leia a lista no fim:
   - **MDF 3 mm**: toda peça cujo contorno não é de um material conhecido (preto, cinza, branco, sem contorno...) vai como
     MDF 3 mm (`#fefefe`) e aparece na lista. Peça que já tem cor de material (acrílico, resina...) e adesivo não mudam;
     peça com gradiente continua virando acrílico.
   - **Fundo em MDF 6 mm**: a lista diz a **altura do troféu sem a base** (o corpo, sem contar a plaquinha ou a miniatura
     que ficam na frente da base). Se passar de **300 mm**, a peça de trás do corpo vai em MDF 6 mm (`#e6e7e8`) e a lista
     diz qual foi; com 300 mm ou menos nada vai para 6 mm. Se o fundo já é de outro material (acrílico), ele fica e
     aparece um aviso.
   - **Plaquinha na base** (o adesivo deitado): na página PathDraw SVG ela fica centralizada na parte livre da frente da
     base, sem entrar no troféu no 3D. A lista diz a distância até o troféu e até a borda. Se não couber, é reduzida por
     igual e a lista avisa (AUT26002: 14,5% menor); passou de 25%, ela para aí e a lista pede para conferir. Confira no
     3D: KAR25010, AUT26001, AUT26002 e HIP26001. O recado do KAR25001 faz parte do corpo e não muda.
   - Imagem solta sem contorno (o kart do KAR25003) não tem material: é listada para você conferir.
   Para mudar algum: na página PathDraw SVG, **Sugerir materiais**, **Aplicar** e **Exportar**, ou mude o contorno à mão.
   Confira: AUT26002, AUT26004 e HIP26001 com o fundo em 6 mm; AUT26001, KAR25010, KAR25003 e KAR25001 (299,99 mm) sem.
6. Clique de novo com os arquivos já gravados: tem de perguntar **Gravar com outro nome** ou **Substituir**.
7. **Salvar em**: escolha outra pasta. Se o PathDraw não descobrir onde está o original, ele pede a pasta aqui.
8. Em **Ajustes automáticos**, desmarque **Deixar pronto para o PathToMesh**: só tira a base desenhada e põe a de verdade, não salva nada, e um **Ctrl+Z** desfaz.
9. Em **Ajustes automáticos**, **Tamanho = Predefinição de base**: usa a predefinição escolhida em vez do tamanho automático.
10. Pegou a coisa errada ou não achou? Cancele, selecione no TraceDraw só a base antiga e clique de novo.
11. CAM25004 e FES25005 (base integrada ao desenho): tem de avisar que não achou e não mudar nada. Com a base de
    material já na página: tem de avisar que já tem base. Com o CorelDRAW escolhido: o botão fica desligado,
    aparece o motivo e o atalho **Ir para Criar base agora**.
12. Abra o `-pronto.cdr` no CorelDRAW e o SVG no PathToMesh: confira a base, os adesivos e as peças.

## 6. Testar o SVG (aba SVG, botão SVG)
1. Selecione o troféu (com um PowerClip, um gradiente, uma peça sem contorno e uma sem preenchimento) e
   marque **Criar a base ao converter para SVG**. Deixe "Transformar em adesivo" desmarcado (ele é testado no
   passo 8).
2. Clique **SVG**: a barra de progresso anda até 100%; aparece a página nova **PathDraw SVG** (já ativa) com
   a cópia; a página original continua igual.
3. Na cópia: PowerClip com contorno magenta; peça sem contorno ganhou contorno branco; sem preenchimento ganhou
   preto; gradiente virou cor chapada com contorno de acrílico; a base atrás, com a cor do fundo.
4. O relatório mostra onde o SVG foi gravado (pasta `svg_tracedraw` ao lado do PathDraw) e a linha
   "cores de material exatas". Abra esse SVG no PathToMesh e confira os materiais e o magenta.
5. Ctrl+Z desfaz uma etapa por vez (cores, base, cópia). Mande o arquivo `logs/tempo-...-svg.log`.

## 7. Testar o ADESIVOS (aba SVG, botão ADESIVOS)
1. No TraceDraw: um adesivo com a base (forma com contorno colorido, ex.: elipse com contorno vermelho), letras
   e desenhos POR CIMA; outro com a base já em PowerClip (quadro de recorte) e algo por cima; e um terceiro
   sozinho, sem preenchimento. Selecione tudo. Escolha o dpi (ex.: 300) no passo "5 Adesivo e SVG".
2. Clique **ADESIVOS**: a barra mostra "Gerando o bitmap", "Conferindo o bitmap (1/3)..." e vai a 100%. Cada
   pilha vira UM bitmap dentro da base (a base vira PowerClip, no mesmo lugar e na mesma ordem), com o nome
   "PathDraw adesivo".
3. Confira: a base continua com o contorno ORIGINAL (o magenta só entra no SVG); o bitmap cobre exatamente a
   base (o relatório diz "alinhado a 0.000 mm"); a imagem tem as letras e desenhos nítidos no dpi escolhido;
   a base sem preenchimento ficou com fundo branco. Nenhum objeto "PathDraw molde (temporário)" sobra.
4. **Um Ctrl+Z** volta tudo como era. Mande o `logs/tempo-...-adesivo.log`.
5. Observação: no TraceDraw o bitmap sai em RGB (o modo CMYK do bitmap é só do CorelDRAW; o relatório avisa).
6. A página grande (correção de 17/12/2026: antes os adesivos saíam como retângulos BRANCOS): primeiro numa
   CÓPIA do arquivo, selecione só UMA pilha, clique ADESIVOS e dê zoom: as letras e os desenhos têm de aparecer
   no bitmap. Depois, a página inteira (as 237 pilhas). Se algo der errado, o PathDraw agora NÃO deixa o
   resultado errado: aparece "ADESIVOS NÃO APLICADO", o desenho fica (ou volta) como era, e o relatório diz em
   que pilha e por quê ("o PNG saiu só com a cor da base", "o PowerClip não tem só o bitmap"...). Nesse caso,
   mande o `logs/tempo-...-adesivo.log`, o relatório e, se puder, o arquivo .tdraw/.cdr de UMA pilha.
7. **Adesivo com SÍMBOLOS** (correção de 17/12/2026: placas repetidas em grade viravam quadradinhos brancos soltos e
   não faziam PowerClip, e a conferência dizia "OK"). Causa: a instância de símbolo diz ao script que tem 10 x 10 mm,
   mas é desenhada do tamanho do símbolo. Agora o PathDraw MEDE o desenho de cada instância (cópias temporárias que
   somem sozinhas; o relatório traz "Aviso: Symbol: a caixa lida era 10.0x10.0 mm ...; o desenho tem 60.4x30.3 mm") e
   monta o PowerClip com um quadro retangular novo nessa caixa (o contorno exato do símbolo não é legível; o quadro
   é sem contorno nem preenchimento). Teste: numa CÓPIA, selecione UMA placa (instância) com o texto por cima e
   clique ADESIVOS: vira 1 PowerClip do tamanho da placa, com o bitmap dentro; confira o zoom. Depois, a grade toda
   (cada PowerClip no lugar da placa dele; nenhum quadradinho). Se o símbolo não desenhar nada ou o desenho passar
   de 600 mm, a pilha NÃO é montada e o original fica. A conferência agora também desfaz tudo se sobrar objeto
   solto na página ou sumir um original ("ADESIVOS NÃO APLICADO" com o motivo). Mande o log se algo ficar estranho.

## 8. Testar "Transformar em adesivo" (aba SVG, botão SVG)
1. Monte: um PowerClip (pode ser um triângulo ou círculo) com um objeto TODO dentro dele por cima, um objeto que
   passa um pouco para FORA do contorno, um objeto por BAIXO do PowerClip e um longe. Selecione tudo.
2. Marque **Transformar em adesivo** e clique **SVG**.
3. Na página nova: o PowerClip tem UM bitmap com o objeto de dentro (e o conteúdo antigo) e contorno magenta; o
   que passa para fora, o de baixo e o longe continuam peças à parte, convertidas pelo SVG como sempre. Num
   triângulo, um objeto dentro da caixa mas fora da forma também fica à parte. O relatório diz quantos entraram,
   quantos ficaram à parte e por quê.
4. Ctrl+Z desfaz uma etapa por vez (cores, adesivo, cópia). Mande o `logs/tempo-...-svg.log`.
5. **Cancelar** (novo): num documento com várias pilhas/PowerClips, clique ADESIVOS (ou SVG) e aperte **Cancelar** no
   meio. O PathDraw termina a etapa/pilha em andamento (nunca para no meio de uma chamada), desfaz sozinho o que já
   tinha feito nessa execução e mostra "Cancelado: ..." na mensagem; o log de tempo ganha a linha "CANCELADO pelo
   usuário". Confira: o desenho voltou ao que era (e no SVG a página nova some) e o Ctrl+Z seguinte desfaz a ação
   ANTERIOR sua, não essa. Se o desfazer automático falhar, a mensagem diz quantos Ctrl+Z dar. No SVG com a opção "Criar a
   base" do CorelDRAW, depois da base não dá mais para cancelar. Sem apertar Cancelar nada muda.
6. Leitura de curvas (tempo): o log de tempo do SVG com "Transformar em adesivo" traz a linha `leitura de curvas/nós de N
   forma(s) em X s: ...`; se passar de 5 s o relatório ganha "Aviso: leitura longa de curvas/nós". Mande o log nesse caso.

## 9. Testar "Enviar ao catálogo" (aba SVG)
0. A tela tem três etapas (**Troféu**, **Preparar**, **Enviar**) e três grupos recolhidos. Confira:
   - em **Preparar**, a frase "Automático: forma, tamanho, cores, materiais, adesivo, SVG e CDR 25"; mude a **Forma** em
     **Ajustes automáticos**: aparece "Mudado por você: forma redonda"; volte para **Automática** e o aviso some;
   - abra um grupo, feche o PathDraw e abra de novo: o grupo continua aberto;
   - com os grupos fechados, provoque um erro (ex.: Exportar com uma prévia de materiais na página): o grupo com o
     botão que resolve abre sozinho.
   **Conferir**, **Limpar**, **Ignorar seleção** e os materiais (passo 10) ficam em **Corrigir à mão**.
1. Abra no TraceDraw um .cdr salvo em `CATALOGO\<modalidade>\<troféu>\` e clique **Ler documento**: código,
   modalidade e medidas aparecem. **Conferir**: o semáforo; clique numa peça da lista = ela fica selecionada.
2. **Limpar**: texto vira curva, objeto invisível e linha solta saem, gradiente vira cor chapada, adesivo vira bitmap.
   No TraceDraw cada etapa é um Ctrl+Z (no Corel é um só).
3. **Exportar**: o SVG com a ficha vai para `<troféu>\SVG\<código>.svg` (mesmas confirmações: sobrescrever, base,
   vermelho). A opção "Mostrar as opções de SVG do Corel" fica apagada no TraceDraw (passe o mouse: o motivo
   aparece); volte ao CorelDRAW e ela liga de novo.
   Em Ler documento, Conferir, Limpar e Exportar a barra de progresso mostra a etapa ("Lendo o documento...",
   "Achatando os gradientes...", "Gerando o bitmap...", "Exportando o SVG...") e chega a 100% quando dá certo; não
   aparece o botão Cancelar (essas ações não param no meio). A aba LOG mostra o tempo de cada etapa.
4. **Ignorar seleção**: selecione a base em perspectiva (curvas) e clique: ela vai para a camada oculta
   'PathDraw (fora do SVG)'. Texto, bitmap, grupo ou PowerClip são recusados com o motivo (desagrupe/converta antes).

## 10. Testar "Material sugerido"
1. **Sugerir materiais**: a lista aparece e, no desenho, cópias coloridas por cima (a prévia); as peças não mudam.
2. **Descartar prévia** tira as cópias. **Aplicar** pinta os contornos escolhidos: um Ctrl+Z volta à prévia, outro
   tira a prévia. Com prévia na página, Limpar/Exportar/Criar base recusam com aviso.
3. Sugerir, Aplicar e Descartar também mostram a barra ("Lendo as peças (3/12)", "Desenhando a prévia...").
4. Em nenhum lugar deve aparecer "em breve no TraceDraw": todos os botões funcionam com o TraceDraw.
5. Se algo der erro, a mensagem diz o que foi (com o tipo do erro) e lembra que no TraceDraw o Ctrl+Z desfaz uma
   etapa por vez; nunca deve travar sem mensagem. Mande o `logs/tempo-...-catálogo-...log` e o `erro-*.log`.

## O que é diferente no TraceDraw
- No TraceDraw as cores de MATERIAL ficam em RGB exato (o SVG do TraceDraw sai em RGB e o CMYK não volta exato);
  as demais viram CMYK (sem perfil de cor); o magenta é CMYK 0,100,0,0.
- Mais de uma chapa: **cada chapa na sua página**, como no Corel: a chapa 1 na página ativa e as outras em
  páginas novas logo depois dela, do tamanho da chapa (com "Separar cada peça em páginas próprias", todas as
  chapas vão para páginas novas com o nome da chapa). Só com "Na mesma página" ficam lado a lado. Tudo num
  único Ctrl+Z. Se a criação das páginas falhar, o PathDraw desfaz a tentativa, deixa as chapas lado a lado na
  página ativa e avisa o motivo (nenhuma peça se perde). Conferir no TraceDraw real: 3 chapas viram 3 páginas,
  nomes/cores/grupos/PowerClips iguais, um Ctrl+Z volta ao começo. O log (`logs/tempo-*.log`) traz o tempo por
  etapa ("mover/girar ... páginas novas ... limpar a origem"). Teste: `teste_tracedraw_paginas.py`.
- Limpar/Exportar do catálogo: um Ctrl+Z por ETAPA (limpeza, gradientes, adesivo, base); no Corel é um só.
- "Ignorar seleção": o objeto é redesenhado pelo contorno na camada oculta (o TraceDraw não move entre camadas por
  script); texto, bitmap, grupo e PowerClip são recusados com o motivo.
- "Mostrar as opções de SVG do Corel": apagada (o TraceDraw exporta sem janela).
- Limpeza: peças com preenchimento e contorno em objetos separados não são juntadas (ficam como estão e saem no log).

## Se der erro
- "O TraceDraw está fechado": abra o TraceDraw e clique em Atualizar.
- "a conexão está desligada": ligue a opção em Options > Global > General (passo 2) e clique em Atualizar.
- "recusou a conexão (token trocado)": desligue e ligue a opção, ou reabra o TraceDraw.
- "não respondeu a tempo": feche as caixas de diálogo abertas no TraceDraw e tente de novo.
