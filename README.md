# Trace-Draw

Automação para o **CorelDRAW**: pega as peças selecionadas e as **encaixa no
menor espaço possível** (nesting), na página ou numa chapa do tamanho que você
escolher. Serve para economizar material em impressão, corte a laser e CNC.

O Trace-Draw é um script Python que controla o CorelDRAW já aberto (via COM).
Nenhum plugin é instalado no Corel.

> **Versão 1:** o encaixe usa o **retângulo envolvente** de cada peça (a
> "caixa" em volta dela). O encaixe pelo contorno real, com peças entrando
> nas reentrâncias de outras, fica para a versão 2.

## Instalação (Windows)

1. Instale o **Python 3.8 ou mais novo** em <https://www.python.org/downloads/>
   (na instalação, marque *Add python.exe to PATH*).
2. Baixe esta pasta do projeto.
3. Abra um terminal (ou o terminal do VS Code) **dentro da pasta** e rode:

   ```
   py -m pip install -r requirements.txt
   ```

   Isso instala o `pywin32`, que é o que deixa o Python conversar com o Corel.

Feito para o CorelDRAW X7 ou mais novo (o Corel precisa ter o suporte a
VBA/automação instalado, que vem marcado por padrão).

## Como usar

1. Abra o CorelDRAW com o seu desenho.
2. **Selecione as peças** que quer encaixar (um grupo conta como uma peça só,
   então agrupe o que tiver que ficar junto).
3. Rode o Trace-Draw de um dos jeitos abaixo.
4. Se não gostar do resultado, aperte **Ctrl+Z uma vez** no Corel: tudo volta
   como estava (inclusive páginas criadas e o tamanho da página).

### Pelo .bat (duplo clique)

Dê duplo clique em `trace_draw.bat`. Ele pergunta as opções uma a uma; basta
apertar Enter para aceitar o valor sugerido. No fim, mostra o relatório e
espera você apertar uma tecla.

Para usar sempre as mesmas opções, crie um atalho do `.bat` e, nas
propriedades do atalho, acrescente as opções no campo *Destino*, por exemplo:
`...\trace_draw.bat --chapa 600x400 --espaco 3 --margem 5`.

### Pelo VS Code

Abra a pasta do projeto no VS Code e, no terminal integrado:

```
py trace_draw.py                                   (pergunta as opções)
py trace_draw.py --chapa 600x400 --espaco 3 --margem 5
py trace_draw.py --chapa 1220x2440 --rotacao 0 --pagina-inteira
py trace_draw.py --simular                         (só mostra o relatório)
```

Também dá para abrir `trace_draw.py` e usar *Run Python File* (▷): sem
argumentos, ele entra no modo de perguntas no terminal.

## Opções

| Opção | O que faz | Padrão |
|---|---|---|
| `--chapa LxA` | Tamanho da chapa em mm, ex. `600x400` (aceita `,` decimal). A página atual passa a ter esse tamanho. | tamanho da página atual |
| `--espaco MM` | Espaço mínimo entre as peças. | 3 |
| `--margem MM` | Faixa livre na borda da chapa. | 5 |
| `--rotacao 0\|90` | `90`: pode girar peças 90° para encaixar melhor. `0`: nunca gira. | 90 |
| `--pagina-inteira` | Encaixa todas as formas da página, não só a seleção. | desligado |
| `--mesma-pagina` | Se precisar de mais de uma chapa, põe as chapas lado a lado na mesma página (separadas por 20 mm), em vez de criar páginas novas. | desligado |
| `--manter-pagina` | Não muda o tamanho da página para o da chapa (a chapa começa no canto superior esquerdo da página). | desligado |
| `--simular` | Só calcula e mostra o relatório, sem mexer no desenho. | desligado |
| `--perguntar` | Pergunta as opções (é o que acontece sem argumentos). | — |

### O relatório

Depois de cada encaixe aparece, por chapa, quantas peças entraram, o
**aproveitamento** (área das peças ÷ área da chapa, em %) e o tamanho da área
realmente ocupada. Quando as peças não cabem numa chapa, o Trace-Draw cria
**páginas novas** do mesmo tamanho (ou chapas lado a lado, com
`--mesma-pagina`). Peças maiores que a chapa ficam onde estavam e aparecem
num aviso.

## Limitações da v1

- O encaixe é pelo **retângulo envolvente**: peças redondas, em L ou com
  recortes ocupam a caixa inteira, e nenhuma peça entra no vão de outra.
- Giro só de **0° ou 90°** (para o retângulo envolvente, 180°/270° não mudam
  nada). Peças já inclinadas são tratadas pela caixa delas como estão.
- O tamanho de cada peça é o do Corel **sem a espessura do contorno**
  (outline). Com contornos grossos, aumente o `--espaco`.
- Formas **travadas** e as das camadas mestra/guias são ignoradas.
- Um grupo é uma peça só; para encaixar as peças de um grupo separadamente,
  desagrupe antes.
- Só funciona no **Windows**, com o CorelDRAW aberto.

## Estrutura do código

```
trace_draw.py    entrada: opções da linha de comando e modo de perguntas
trace_draw.bat   atalho para rodar com duplo clique
corel.py         ponte com o CorelDRAW (COM): lê a seleção, move, gira, cria páginas
nesting/         núcleo de encaixe em Python puro (MaxRects próprio), sem COM
  modelos.py     Peca, Colocacao, Resultado (relatório e aproveitamento)
  maxrects.py    algoritmo MaxRects para uma chapa
  encaixe.py     várias chapas, espaçamento, margem, rotação, escolha do melhor
```

O núcleo tenta várias ordens de peças e várias regras de escolha do MaxRects
e fica com o melhor resultado: menos chapas e, empatando, a última chapa mais
compacta.
