# Trace-Draw

Automação para o **CorelDRAW**: pega as peças selecionadas e as **encaixa no
menor espaço possível** (nesting), na página ou numa chapa do tamanho que você
escolher. Serve para economizar material em impressão, corte a laser e CNC.

O Trace-Draw é um programa em Python com **janela própria** que controla o
CorelDRAW já aberto (via COM). Nenhum plugin é instalado no Corel e você não
precisa usar o terminal.

> **Versão 1:** o encaixe usa o **retângulo envolvente** de cada peça (a
> "caixa" em volta dela). O encaixe pelo contorno real, com peças entrando
> nas reentrâncias de outras, fica para a versão 2.

## Instalação (Windows)

O repositório é **privado**: para baixar, você precisa estar logado no GitHub
com a conta que tem acesso ao Trace-Draw.

1. **Baixe o instalador.** Logado no GitHub, abra a página do arquivo
   [`instalar.bat`](https://github.com/NaPavlidis/Trace-Draw/blob/main/instalar.bat)
   e clique no botão **Download raw file** (o ícone de seta para baixo, no
   canto direito, em cima do código). Salve onde quiser (por exemplo, em
   *Downloads*).
   - Se preferir: clique em **Raw** e aperte **Ctrl+S** para salvar. Confira
     que o nome ficou `instalar.bat` (e não `instalar.bat.txt`).
2. **Dê dois cliques no `instalar.bat`.** Se o Windows mostrar "O Windows
   protegeu o computador", clique em **Mais informações** e depois em
   **Executar assim mesmo**.
3. **Responda o que ele perguntar:** a pasta de instalação (aperte **Enter**
   para usar a padrão, `%LOCALAPPDATA%\Trace-Draw`).
4. **Faça o login do GitHub quando a janela aparecer.** Na primeira vez, o
   Git abre a janela de login do GitHub (*Git Credential Manager*): escolha
   **Sign in with your browser** e entre com a sua conta. O Windows guarda o
   login; depois disso as atualizações acontecem sozinhas.
5. Espere o resumo no fim. Ele pergunta se você quer abrir o Trace-Draw agora.

O que o instalador faz sozinho:

- confere o **Git** e o **Python 3**; se faltar algum, instala com o `winget`
  (`Git.Git` e `Python.Python.3.13`). O Windows pode pedir permissão: clique em
  **Sim**;
- baixa o programa com `git clone` (não existe download por zip: o repositório
  é privado). Se o programa já estiver na pasta, só atualiza; os seus tamanhos
  salvos e opções (`config.local.json`) nunca são apagados;
- instala as dependências em duas etapas: primeiro as essenciais
  (`requirements-base.txt`: o **pywin32**, que conversa com o CorelDRAW) e
  depois o `requirements.txt` (o **pywebview**, da janela nova). Se só o
  pywebview falhar, ele avisa e segue: o Trace-Draw abre na janela clássica,
  com as mesmas funções;
- cria o atalho **Trace-Draw** (com o ícone do programa) na **Área de
  Trabalho** e no **Menu Iniciar**. O atalho abre a janela sem a tela preta do
  console;
- mostra um resumo do que fez e dos avisos.

Para reinstalar ou consertar, rode o `instalar.bat` de novo (o que você
baixou ou o que está dentro da pasta do programa).

## Como usar

1. Abra o CorelDRAW com o seu desenho e **selecione as peças** que quer
   encaixar (um grupo conta como uma peça só: agrupe o que tiver que ficar
   junto).
2. Abra o **Trace-Draw** pelo atalho da Área de Trabalho.
3. Confira o cartão **CorelDRAW**: ele mostra se o Corel está aberto, o
   documento, o tamanho da página e **quantas peças estão selecionadas**. Se
   mudar a seleção no Corel, clique em **Atualizar**.
4. Escolha o **tamanho da chapa** (veja abaixo) e as **opções**.
5. Clique em **Simular** para ver o resultado sem mexer no desenho, ou em
   **ENCAIXAR** para mover as peças.
6. Não gostou? Aperte **Ctrl+Z uma vez** no CorelDRAW: tudo volta como
   estava (inclusive páginas criadas e o tamanho da página).

### Tamanho da chapa

- **Escolha rápida:** clique num dos tamanhos da lista: **Página atual** (o
  tamanho da página do Corel), **A4** (210 × 297), **A3** (297 × 420), **A2**
  (420 × 594), **A1** (594 × 841), **A0** (841 × 1189), **600 × 400**,
  **1000 × 600**, **1200 × 900** e **1300 × 900** (mm).
- **Outro tamanho:** digite a **largura** e a **altura** em mm nos campos
  (aceita vírgula: `1220,5`). O Trace-Draw avisa na hora se o valor não
  servir.
- **Salvar um tamanho seu:** digite as medidas, dê um nome (opcional, ex.:
  *Chapa MDF*) e clique em **Salvar na lista**. Ele aparece na lista com uma
  ★. Para tirar da lista, clique no **×** do tamanho (só os seus podem ser
  removidos).
- Os tamanhos salvos ficam no arquivo `config.local.json`, na pasta do
  programa (só no seu PC; ele não vai para o GitHub e não muda nas
  atualizações).

### Opções

| Opção | O que faz | Padrão |
|---|---|---|
| Espaço entre peças | Distância mínima entre as peças (mm). | 3 |
| Margem da chapa | Faixa livre na borda da chapa (mm). | 5 |
| Pode girar as peças 90° | Gira peças quando isso encaixa melhor. | ligado |
| Só a seleção / Página inteira | Encaixa só as peças selecionadas ou todas as formas da página. | só a seleção |
| Criar páginas novas / Lado a lado na mesma página | O que fazer quando as peças não cabem numa chapa: páginas novas do mesmo tamanho, ou chapas lado a lado na mesma página (separadas por 20 mm). | páginas novas |
| Mudar a página para o tamanho da chapa | A página atual passa a ter o tamanho da chapa (não vale para "Página atual"). | ligado |

O Trace-Draw **lembra** o tamanho e as opções da última vez.

### O resultado

- **Simular:** calcula e mostra, sem mexer no Corel, o número de chapas, o
  **aproveitamento** de cada chapa (área das peças ÷ área da chapa) e uma
  **pré-visualização** de cada chapa com as peças desenhadas.
- **ENCAIXAR:** faz o mesmo e move as peças no Corel, com uma barra de
  progresso. Tudo vira **um único passo de desfazer** (Ctrl+Z).
- Peças maiores que a chapa ficam onde estavam e aparecem num aviso.
- Enquanto o Trace-Draw mexe no Corel, a janela não fecha (para o passo de
  desfazer não ficar pela metade).

## Atualização

Ao abrir, o Trace-Draw procura atualização no GitHub (pelo `git`, com o login
guardado na instalação) e confere as dependências (`pip`), sem abrir janelas
de console. Os cartões **Versão** e **Dependências** ficam embaixo:

- **Atualizar agora:** aparece quando há uma versão nova. O Trace-Draw
  atualiza (`git pull`), instala o que faltar e, se o programa mudou, mostra
  **Atualizado, reiniciando…** e se abre de novo sozinho (no máximo 1 vez
  por atualização). Os seus tamanhos e opções não mudam.
- **Instalar de novo:** roda o `pip` outra vez (por exemplo, se o pywin32 não
  tinha instalado).
- Se a atualização disser que não tem acesso, o login do GitHub pode ter
  expirado: rode o `instalar.bat` de novo e faça o login.
- A atualização automática só funciona na branch `main`.

## Erros

Se algo der errado, o Trace-Draw grava um arquivo `logs/erro-*.log` na pasta
do programa (botão **Logs** abre a pasta). Os logs são **higienizados**: não
têm caminhos do seu PC, nome de usuário, e-mail, senhas nem os nomes dos seus
tamanhos salvos. Eles ficam só no seu PC.

## Janela nova e janela clássica

A janela normal usa o **pywebview** (com o WebView2, que já vem no Windows 10
e 11). Se o pywebview não estiver instalado (na primeira vez, antes de o
próprio Trace-Draw instalá-lo) ou a janela nova não abrir, ele abre a
**janela clássica** (Tkinter), com as mesmas funções. Para abrir direto a
clássica: `launcher.bat --tk`.

## Linha de comando (opcional)

Quem preferir o terminal ainda pode usar o `trace_draw.py` (ou dar dois
cliques no `trace_draw.bat`, que pergunta as opções):

```
py trace_draw.py --chapa 600x400 --espaco 3 --margem 5
py trace_draw.py --chapa 1220x2440 --rotacao 0 --pagina-inteira
py trace_draw.py --simular
```

Opções: `--chapa LxA`, `--espaco MM`, `--margem MM`, `--rotacao 0|90`,
`--pagina-inteira`, `--mesma-pagina`, `--manter-pagina`, `--simular` e
`--perguntar` (veja `py trace_draw.py --help`).

## Limitações da v1

- O encaixe é pelo **retângulo envolvente**: peças redondas, em L ou com
  recortes ocupam a caixa inteira, e nenhuma peça entra no vão de outra.
- Giro só de **0° ou 90°** (para o retângulo envolvente, 180°/270° não mudam
  nada). Peças já inclinadas são tratadas pela caixa delas como estão.
- O tamanho de cada peça é o do Corel **sem a espessura do contorno**
  (outline). Com contornos grossos, aumente o espaço entre peças.
- Formas **travadas** e as das camadas mestra/guias são ignoradas.
- Um grupo é uma peça só; para encaixar as peças de um grupo separadamente,
  desagrupe antes.
- Só funciona no **Windows**, com o CorelDRAW (X7 ou mais novo) aberto.

## Estrutura do código

```
instalar.bat       instalador (o que você baixa): Git, clone do repositório privado e instalar.ps1
instalar.ps1       instalador completo: Python, Git, programa, pip em 2 etapas, atalhos e resumo
launcher.pyw       abre a janela sem console (é o que o atalho usa)
launcher.bat       abre a janela com console (para ver erros); aceita --tk
launcher.py        a janela: atualização (git), dependências (pip), reinício depois de atualizar,
                   o Controlador (lógica comum às duas janelas) e a janela clássica (Tkinter)
launcher_web.py    a janela nova (pywebview): a Api que a tela chama
ui_web/            a tela da janela nova: launcher.html, launcher.js, launcher.css e tema.css
configuracao.py    tamanhos predefinidos e personalizados, validação e o config.local.json
servico.py         simular/encaixar a partir da janela: resumo e dados da pré-visualização
registro_erros.py  logs/erro-*.log higienizados; git e subprocessos sem janela de cmd
tema_janela.py     cores do tema, ícone e barra de título do Windows nas cores da janela
assets/icones/     ícone do Trace-Draw (.svg, .png e .ico; provisório)
trace_draw.py      linha de comando (opcional)
corel.py           ponte com o CorelDRAW (COM): lê a seleção, move, gira, cria páginas
nesting/           núcleo de encaixe em Python puro (MaxRects próprio), sem COM
  modelos.py       Peca, Colocacao, Resultado (relatório e aproveitamento)
  maxrects.py      algoritmo MaxRects para uma chapa
  encaixe.py       várias chapas, espaçamento, margem, rotação, escolha do melhor
```

O núcleo tenta várias ordens de peças e várias regras de escolha do MaxRects
e fica com o melhor resultado: menos chapas e, empatando, a última chapa mais
compacta.
