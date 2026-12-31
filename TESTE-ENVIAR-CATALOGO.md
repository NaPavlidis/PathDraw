# Teste: Enviar ao catálogo

Onde fica cada coisa: **Conferir**, **Limpar**, os materiais, **Criar base agora** e **Ignorar seleção** no grupo
**Corrigir à mão**; **Adesivo sempre em bitmap**, altura, largura, opções de SVG do Corel e **Pasta CATALOGO…** em
**Ajustes automáticos**; o resto da base em **Predefinições de base**. Clique no nome do grupo para abrir.

**Fazer tudo** só funciona com o TraceDraw (roteiro no `TESTE-TRACEDRAW.md`). Com o CorelDRAW escolhido, confira que ele
aparece desligado, com a frase dizendo isso. O roteiro abaixo é o das partes, no CorelDRAW.

Use uma **cópia** de um troféu (ex.: uma pasta `CATALOGO/TESTE/TES00001/TES00001.cdr`).

1. Atualize o PathDraw pelo launcher e abra o app. Abra o `.cdr` de teste no CorelDRAW.
2. Na barra lateral, abra **Enviar ao catálogo** e clique em **Ler documento**.
   - Confira: código `TES00001`, modalidade `TESTE`, altura e largura (corrija se preciso).
3. Desenhe de propósito: uma linha solta, um retângulo sem contorno e sem preenchimento e um retângulo com contorno branco puro (`#FFFFFF`). Clique em **Conferir**.
   - Esperado: semáforo vermelho e um aviso para cada um. Clique em cada aviso: a peça certa fica selecionada.
4. Clique em **Limpar**. Veja o log: cada coisa apagada ou juntada aparece. Aperte **Ctrl+Z uma vez**: tudo volta.
   - Confira se as peças juntadas (preenchimento + contorno) ficaram com a mesma aparência.
5. Salve o `.cdr`. Clique em **Exportar para o catálogo**.
   - Vermelho: ele pergunta antes. Escolha cancelar uma vez (nada é gravado) e depois aceite.
6. Abra a pasta `TES00001/SVG`: devem estar o `TES00001.svg` e, se houver imagem, `TES00001_Images`.
7. Abra o SVG num editor de texto:
   - `width`/`height` em `mm`, `viewBox`, cores em `fill=`/`stroke=` (não em `<style>`);
   - logo no começo, `<metadata id="pathdraw-ficha">`.
8. Compare com um SVG antigo seu (feito à mão pelo Corel): mesmo tamanho, imagens aparecendo.
   - Se for diferente, marque **Mostrar as opções de SVG do Corel**, exporte de novo e anote as opções que você escolhe.
9. Exporte outra vez: ele deve perguntar se pode sobrescrever.
10. Clique em **Ver o que falta** (se precisar, **Pasta CATALOGO…**). Troféus sem SVG ou com SVG antigo aparecem; clicar abre o `.cdr`.
11. Teste o botão **SVG** antigo e o **ENCAIXAR**: devem funcionar como antes.

Se algo falhar, mande uma foto da mensagem e a pasta Logs.

## Material sugerido

Num documento de teste, desenhe: um retângulo grande atrás de tudo (preto, sem contorno), outro com lado
maior que 320 mm para repetir depois, um PowerClip, um objeto com transparência, um dourado, um com
gradiente metálico, um com contorno verde `#00A859` e um grupo com duas peças.

1. Em **Enviar ao catálogo**, clique em **Sugerir materiais**.
   - Esperado: uma linha por peça com o motivo. Grande atrás = MDF 3 mm (6 mm se passar de 320 mm);
     PowerClip = adesivo; transparência, dourado e gradiente = acrílico (veja **Gradientes**); o verde
     fica como está.
2. No Corel, veja a prévia: cópias com contorno grosso na cor sugerida, **no mesmo lugar** das peças
   (o branco do MDF quase não aparece em fundo branco). Aperte **Ctrl+Z uma vez**: as cópias somem.
3. Clique em **Sugerir materiais** de novo e depois em **Descartar prévia**: as cópias somem e as peças
   estão como antes (contorno e preenchimento).
4. Sugira de novo e, sem aplicar, clique em **Exportar para o catálogo**: deve recusar e falar da prévia.
5. Dê o nome `tampa teste` a um objeto (Gerenciador de objetos), sugira, troque o material dele na lista,
   troque também o de uma peça **sem nome** com cor de preenchimento única e clique em **Aplicar**.
   - Esperado: as cópias somem, só o contorno das peças muda, o log mostra as regras aprendidas.
   - Um Ctrl+Z volta à prévia; outro tira a prévia.
6. Ctrl+Z até o começo e clique em **Sugerir materiais**: as duas correções vêm como "regra aprendida".
7. Clique em **Regras aprendidas**, apague uma e sugira de novo: ela não vale mais.
8. Clique numa linha da lista: a peça certa (não a cópia) fica selecionada, inclusive dentro do grupo.

Confirmar no Windows: a cópia de peça dentro de grupo e de PowerClip fica no lugar; a transparência é
detectada; "por trás" está certo (se a base sair na peça da frente, avise); o gradiente é lido.

## Gradientes

Num documento de teste, faça (com o contorno preto fino padrão, salvo onde disser outra coisa):
(a) gradiente azul → preto de duas cores; (b) gradiente dourado com 3 cores ou mais, **dentro de um grupo**;
(c) um radial ou cônico, sem contorno; (d) um PowerClip e um objeto de contorno magenta `#EC268F` com
gradiente; (e) o mesmo gradiente que falhou no último teste.

1. Clique em **Sugerir materiais**. O log, abaixo, tem uma linha por peça: `preenchimento lido: Fill.Type=...,
   gradiente (por ...), N parada(s) [cores], média #......`.
   - Esperado: (a) e (c) = `acrilico_padrão`; (b) = `Acrilico_Dourado`; (d) continua como está.
   - Confira se o número de paradas e as cores batem com o gradiente. As peças ainda não mudaram.
2. Clique em **Aplicar**: (a), (b), (c) ficam com **cor chapada** (a média) e contorno de acrílico.
   Um **Ctrl+Z** volta à prévia (gradientes intactos).
3. Ctrl+Z até o começo e clique em **Limpar** (sem Sugerir): mesmo resultado, e um Ctrl+Z desfaz tudo.
4. Ctrl+Z e clique em **Exportar para o catálogo**: os gradientes são convertidos antes de gravar o SVG.
5. Ctrl+Z, selecione as peças e clique no botão **SVG**: mesmo resultado, sem ligar as regras antigas.

Se alguma peça com gradiente **não** mudar, mande a pasta Logs (as linhas `preenchimento lido` dizem o que o
Corel respondeu).

Dourado = cor média com matiz de 35 a 65 graus, saturação de 25% ou mais e brilho de 35% ou mais.
Contorno que já é de acrílico, resina ou base fica como está (o preenchimento vira chapado mesmo assim);
MDF, plotter e preto padrão são trocados por acrílico.

## Adesivo sempre em bitmap

Num documento de teste, faça dois PowerClips com contorno magenta `#EC268F`: um com vários objetos dentro
(texto, curva, imagem) e uma peça de acrílico por cima dele; outro com um objeto só e nada por cima. Ponha
um deles dentro de um grupo e dê um nome a um deles.

1. Com **Adesivo sempre em bitmap** marcado, clique em **Limpar**.
   - Esperado: cada PowerClip passa a ter **um bitmap só** dentro, no mesmo lugar e formato, com o mesmo
     nome, ainda **atrás** da peça de acrílico; o log lista cada um. Não aparece risco magenta dentro da imagem.
2. Aperte **Ctrl+Z uma vez**: tudo volta como era.
3. Mude o DPI no passo **Adesivo e SVG** e limpe de novo: o bitmap sai no DPI escolhido.
4. Limpe outra vez: os que já são bitmap não são convertidos de novo.
5. Desmarque a opção e limpe: os PowerClips não mudam.

## A. Bitmap com o formato exato do adesivo

1. Num documento de teste, faça um PowerClip com contorno magenta e uma imagem **bem maior** que ele, fora
   de centro. Anote X, Y, largura e altura do recipiente.
2. Clique em **Limpar** (ou selecione-o e clique em **ADESIVOS**).
3. **Objeto > PowerClip > Editar**: há um bitmap só, com a **mesma** posição e tamanho do recipiente
   (até 0,2 mm), nada sobrando por fora. Por fora, a aparência é a mesma e o contorno é o **original** (o
   adesivo não aplica mais o magenta; ele só entra no botão **SVG**).
4. Repita com um recipiente redondo e um sem preenchimento (o fundo vira branco). Com uma peça por cima:
   no **Limpar** do catálogo ela continua separada (material próprio); no botão **ADESIVOS**, selecionando a
   base e as peças de cima juntas, tudo vira **um** bitmap em PowerClip na base.
5. Se o log disser "recortando", "ajustado" ou "ERRO", mande a pasta Logs.

## B. Criar base

1. Num layout sem base, em **Enviar ao catálogo**, abra **Corrigir à mão** e clique em **Conferir**:
   aparece "sem base: será criada Dupla 3+6 mm".
2. Clique em **Criar base agora**: os retângulos aparecem no Corel. **Ctrl+Z** os remove.
3. Clique de novo duas vezes: na segunda ele avisa que a página já tem base.

## C. Predefinições de base

1. Junto do troféu, desenhe a sua base: 1 ou 2 retângulos com contorno de cor de base, **no lugar** (o pé
   do troféu tem que passar por dentro dela; a de cima dentro da de baixo).
2. Selecione **só** a base, digite um nome em **Nome da base medida** e clique em
   **Salvar base selecionada**.
3. Apague a base, clique em **Criar base agora**: ela sai igual à desenhada (centrada no troféu).
4. Marque **Padrão**, feche e abra o app: ela vem escolhida.
5. Em **Editar as bases**, teste **Duplicar**, **Renomear**, **Salvar** e **Excluir**.

## Base automática

Com o **TraceDraw**, a base em perspectiva é achada sozinha: **Exportar para o catálogo** mostra a prévia e pergunta antes
de tirar (roteiro em `TESTE-TRACEDRAW.md`, "Exportar com a base em perspectiva"). No **CorelDRAW** isso não existe, e o
exportar continua como está abaixo.

Use um layout seu **sem** peça de base nas cores da tabela e com a base desenhada em perspectiva.

1. Selecione o desenho em perspectiva e clique em **Ignorar seleção**.
   - Esperado: ele some da tela (camada oculta "PathDraw (fora do SVG)"); um Ctrl+Z traz de volta.
2. Em **Predefinições de base**, deixe **Dupla 3+6 mm** e clique em **Exportar para o catálogo**.
   - Esperado: antes de gravar, aparecem dois retângulos pretos atrás de tudo (contorno laranja `#F58634` fora,
     azul `#3E4095` dentro) e uma pergunta. Com o troféu de 200 mm de largura: base de 216 x 108 mm, com o
     pé do troféu a 43 mm do topo da base.
3. Clique em **Cancelar** e aperte **Ctrl+Z uma vez**: a base some (e os bitmaps voltam).
4. Exporte de novo e clique em **Exportar com a base**. A conferência mostra "base criada automaticamente".
5. Abra o SVG: o desenho em perspectiva **não** pode estar nele; a base tem que estar.
6. Mande o SVG para o 3D: o troféu em pé, apoiado na base, com a frente (placa) mais larga que o fundo.
7. Repita com **Simples 6 mm**, **Simples 3 mm** e **Não criar base**.
8. Em **Editar as bases**, crie uma com outro nome e valores, feche o app e abra: ela continua escolhida.
9. Num layout que **já tem** base na cor da tabela, exporte: nenhuma base nova é criada.

Confirmar no Windows: os retângulos nascem no lugar certo e atrás de tudo (se houver várias camadas); a ordem
do PowerClip é mantida (também dentro de grupo); a camada oculta fica mesmo fora do SVG.

## Adesivo que não pode sumir (confirmar no Corel e no TraceDraw)

1. Num layout com 3 adesivos (um deles a plaquinha sobre a base), em SVG use **Só a seleção** e deixe a plaquinha
   fora. Esperado: aviso "Falta o adesivo de ... está na página ... e não na 'PathDraw SVG'".
2. Na página 'PathDraw SVG', **Conferir**: vermelho com o mesmo aviso; **Exportar** pergunta antes de gravar.
3. Copie a plaquinha para lá e mande para trás da base: "está atrás da base".
4. No Corel, com **Exportar** em tudo certo, a pasta `<código>_Images` tem só as imagens do SVG novo.

## Ainda a confirmar no seu Corel
- Se a exportação sai com as mesmas opções dos seus SVGs atuais (passos 6 a 8).
- Se a conferência lê as cores certas (peça com cor correta não pode aparecer como "quase certa").
- Se a seleção pelo aviso funciona em peças dentro de grupos.
- Altura/largura sugeridas: são as da maior peça de MDF/acrílico, não do conjunto montado.
