# Usar o PathDraw com o TraceDraw (só o ENCAIXE, por enquanto)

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
Abra o launcher do PathDraw: o cartão **TraceDraw (opcional)** diz se ele foi encontrado, se a opção está ligada e
se a janela respondeu. "Conferir de novo" refaz a conferência. Se o TraceDraw estiver numa pasta diferente, ponha
o caminho em `config.local.json`: `"tracedraw_exe": "D:\\Programas\\TraceDraw\\tracedraw.exe"`.

## 4. Testar o encaixe
1. No TraceDraw: abra ou desenhe algumas peças e **selecione** as que vão ser encaixadas.
2. No PathDraw, seção do programa de desenho (a última da barra): **Programa de desenho = TraceDraw**
   (fica salvo; para voltar, escolha CorelDRAW).
3. Clique em **Atualizar**: deve aparecer "Conectado · TraceDraw <versão>" e o número de peças selecionadas.
4. **Simular** (só mostra a prévia) e depois **ENCAIXAR**. Um **Ctrl+Z** no TraceDraw desfaz o encaixe inteiro.
5. A aba LOG mostra o tempo (`MCP ler a seleção`, `MCP aplicar o encaixe`) como no Corel.

## O que ainda não existe no TraceDraw
- ADESIVOS, SVG, base, enviar ao catálogo e material sugerido: aparecem desligados com **"em breve no TraceDraw"**.
- Mais de uma chapa: as chapas extras ficam **lado a lado na mesma página** (o TraceDraw ainda não move objetos
  entre páginas por script); o relatório avisa.

## Se der erro
- "O TraceDraw não está aberto, ou a opção ... está desligada": abra o TraceDraw e ligue a opção (passo 2).
- "recusou a conexão (token trocado)": desligue e ligue a opção, ou reabra o TraceDraw.
- "não respondeu a tempo": feche as caixas de diálogo abertas no TraceDraw e tente de novo.
