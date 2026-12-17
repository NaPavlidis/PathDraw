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
Abra o launcher do PathDraw (com o TraceDraw ABERTO e a opção ligada): o cartão **TraceDraw (opcional)** diz qual
instalação achou (instalador, portátil, **Microsoft Store**, winget, Chocolatey) e a versão, em que pasta achou o
arquivo de conexão (`mcp-window.json`), e se a janela respondeu e tem a ferramenta `run_script`. Funciona com
qualquer forma de instalação; na Store o arquivo fica em
`%LOCALAPPDATA%\Packages\<pacote>\LocalCache\Roaming\TraceDraw` (o PathDraw procura sozinho).
"Conferir de novo" refaz a conferência. Se não achar nada, o cartão lista cada pasta onde procurou e o que falta;
use **Indicar pasta...** para escolher à mão a pasta de preferências do TraceDraw (a que tem o `mcp-window.json`,
ou a pasta do pacote da Store). Também dá para pôr o exe em `config.local.json`:
`"tracedraw_exe": "D:\\Programas\\TraceDraw\\tracedraw.exe"`.
Versão antiga (sem `run_script`): o cartão avisa para atualizar o TraceDraw.

**Se ainda falhar**, mande o texto inteiro do cartão do TraceDraw (ele lista instalação e pastas procuradas) e o
arquivo mais novo de `logs/` do PathDraw (`erro-*.log`/`tempo-*.log`).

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
