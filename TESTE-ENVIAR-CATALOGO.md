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

## Ainda a confirmar no seu Corel
- Se a exportação sai com as mesmas opções dos seus SVGs atuais (passos 6 a 8).
- Se a conferência lê as cores certas (peça com cor correta não pode aparecer como "quase certa").
- Se a seleção pelo aviso funciona em peças dentro de grupos.
- Altura/largura sugeridas: são as da maior peça de MDF/acrílico, não do conjunto montado.
