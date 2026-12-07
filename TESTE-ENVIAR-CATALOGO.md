# Teste: Enviar ao catálogo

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
     PowerClip = adesivo; transparência, dourado e gradiente = acrílico; o verde fica como está.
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

## Ainda a confirmar no seu Corel
- Se a exportação sai com as mesmas opções dos seus SVGs atuais (passos 6 a 8).
- Se a conferência lê as cores certas (peça com cor correta não pode aparecer como "quase certa").
- Se a seleção pelo aviso funciona em peças dentro de grupos.
- Altura/largura sugeridas: são as da maior peça de MDF/acrílico, não do conjunto montado.
