# MAPA do PathDraw

- Motor (programa de desenho): `motor.py` = interface `Motor` (na_thread, conectar → ponte, estado, suporta) e
  `MotorCorel` (embrulha o corel.py; NADA muda no Corel); `motor.obter(nome)`, chave `motor` no config.local.json
  ('corel' padrão | 'tracedraw'; fora de PADROES/ESCOLHAS, preservada pelo normalizar). `servico.rodar/ler_lista`
  recebem `motor=` (sem ele: Corel); mensagens/etapas trocam "CorelDRAW" pelo nome do motor (`trocar_nome`).
  `motor_tracedraw.py` (Python puro): cliente MCP da JANELA aberta (lê `mcp-window.json` da pasta de preferências:
  `%APPDATA%\TraceDraw` ou `tracedraw-settings` ao lado do exe; POST 127.0.0.1:<porta>/mcp com Bearer, sem
  proxy/Origin, timeout; `TransporteStdio` = `tracedraw --mcp` só nos testes), `PonteTraceDraw` (mesmas operações
  do encaixe; 1 run_script `JS_LER` com caixa/PathData/id/nome/cor, 1 `JS_APLICAR` com cópias, giros, movimentos
  e sobra = 1 Ctrl+Z; caminho SVG achatado em `subcaminhos_svg`; formas `FormaTD` imitam LeftX/TopY/StaticID),
  `verificar()` (launcher) e `estado()`. DETECÇÃO em qualquer instalação: `tracedraw_deteccao.py` (Python puro; E/S na
  classe `Sistema`, trocada por falso nos testes): `achar_instalacoes` (setup, portátil, Store via
  `Get-AppxPackage *TraceDraw*` sem listar WindowsApps + alias `tracedraw-cli.exe`, winget, choco, registro
  Uninstall), `pastas_de_conexao` (TRACEDRAW_CONFIG_DIR, `tracedraw_pasta` do config.local.json = pasta indicada,
  %APPDATA%\TraceDraw, `%LOCALAPPDATA%\Packages\*TraceDraw*\LocalCache\Roaming\TraceDraw`, `tracedraw-settings` ao
  lado de cada exe), `detectar` (entre vários `mcp-window.json`: pid não morto + porta responde, o mais recente).
  `motor_tracedraw.cliente_detectado/verificar_detectando/mensagem_falha` usam isso (pasta fixa = legado de
  testes); `ClienteMcp.conferir_ferramentas` (tools/list: exige `run_script`, senão `MSG_ANTIGA`).
  CARTÃO e ABERTURA no launcher (regras em `tracedraw_abrir.Cartao`, a mesma classe na web e na Tk; ligação em
  `launcher.cartao_tracedraw`): UMA frase por situação (`motor_tracedraw.FRASES_CARTAO`; na janela do programa,
  `FRASES_APP`), sem caminhos; o diagnóstico (`texto_detalhes`) só em 'Ver detalhes' recolhido e no log. Quem decide a
  situação é `motor_tracedraw.avaliar` (só lê; `ok` None = neutro: fechado NÃO é erro) com `det.esta_aberto` (lista do
  `tasklist` E pid do arquivo de conexão; pid reaproveitado só conta se a porta responder). `conferir(ao_abrir_launcher=
  True)`: instalado e fechado = abre 1 vez (`tracedraw_abrir_junto` no config.local.json, padrão ligado), confere de novo
  logo antes (`_iniciar`), espera até 30 s noutra thread. Sem saber se está aberto = não abre sozinho. `det.abrir`: exe
  (`exe_para_abrir`; nunca o ícone do desinstalador) ou, na Store, `explorer.exe shell:AppsFolder\<AUMID>` com o AUMID que o
  Windows informou. `--tracedraw-ja-tratado` no ARGV: o launcher reiniciado por atualização não reabre. O CorelDRAW nunca é
  aberto pelo launcher (`verificar_corel` só lê o registro). Texto longo em cartão, mensagem ou aviso: `launcher.resumir`
  corta e manda o resto para os detalhes (web `porDetalhes` em launcher.js; Tk `DetalhesTk`). Testes:
  `teste_launcher_abrir_tracedraw.py` (PC falso em `launcher_falso.py`); imagens: `capturar_tela_launcher.py antes|depois`
  → `tela-launcher/`. Botão "Indicar pasta..." (web
  `ApiLauncher.indicar_pasta_tracedraw`, Tk `_indicar_pasta_tracedraw`, `launcher.guardar_pasta_tracedraw`).
  Teste: `teste_tracedraw_deteccao.py`. Encaixe por página: `PonteTraceDraw.aplicar` põe as chapas lado a lado (rascunho) e, no mesmo
  `run_script` (`JS_APLICAR`, 1 undo), faz `Page.Duplicate` da página ativa de trás para a frente (cada cópia
  nasce logo depois da origem), deixa em cada cópia só as formas da chapa (deslocadas de volta, caixas
  conferidas), `SetSize` = chapa, nome da chapa (`separar_paginas`: todas em páginas novas) e apaga as da
  origem; contagem de formas/páginas conferida. Falha ("PAGINAS: ...") => `undo` + refaz lado a lado com
  `AVISO_LADO_A_LADO`. `mesma_pagina` segue lado a lado. Teste: `teste_tracedraw_paginas.py`.
  TUDO liberado (`MotorTraceDraw.suporta`: encaixe/svg/base/adesivo/catalogo/materiais); o mecanismo
  `Controlador._em_breve` / `aplicarMotor` (app.js) / `lbl_motor_breve` fica para um motor futuro (`EM_BREVE` genérico,
  sem "em breve no TraceDraw").
  CATÁLOGO e MATERIAIS no TraceDraw: `tracedraw_catalogo.py` (mesmas regras/mensagens de `servico_catalogo`;
  `Controlador._catalogo_td` desvia cartao/conferir/selecionar/limpar/ignorar/exportar/sugerir/aplicar/descartar/abrir;
  faltam/pasta/regras seguem o comum). Documento = `document_info.file`; abrir = ferramenta `open`; prévia = cópias
  `NOME_PREVIA` (1 run_script); aplicar = apaga prévia + pinta (1 Ctrl+Z); preparação = 1 Ctrl+Z POR ETAPA (limpeza,
  gradientes via paradas do SVG temporário, adesivo em bitmap por `tracedraw_adesivo.pilhas_em_bitmap`, base);
  'Ignorar seleção' refaz pelo PathData na camada oculta (sem MoveToLayer; texto/bitmap/grupo/PowerClip recusados);
  sem janela de opções de SVG; metades não são juntadas. Teste: `teste_tracedraw_catalogo_materiais.py` (binário real).
  Barra de progresso do catálogo/materiais SÓ no TraceDraw (no Corel segue sem barra): `progresso_etapas.
  PLANO_TD_CATALOGO`/`plano_catalogo(acao, motor)` (etapas `conectar ao TraceDraw`, `catálogo: ler a página`,
  `preparação: ...`, `exportação do SVG`, `materiais: ...`; embrulho `preparação: adesivo/PowerClip em bitmap` em
  `GRUPOS`), ligada em `Controlador.catalogo` com `_progresso(..., cancelavel=False)`. `_com_td`: nenhuma exceção sobe
  (mensagem com o tipo + linha ERRO no log). Opção sem igual no motor: `Motor.SEM_IGUAL` (id do campo -> motivo; no
  TraceDraw `ck-cat-janela`), `info_motor()["sem_igual"]`, campos `[data-so-corel]` desligados com o motivo no app.js.
  Exceção inesperada no TraceDraw: tipo + "Ctrl+Z ... uma vez por etapa"; `_ler_corel` usa `motor().na_thread()`.
  Teste: `teste_tracedraw_catalogo_progresso.py` (Controlador + binário real).
  ADESIVO no TraceDraw: `tracedraw_adesivo.py` (Python puro + JS; mesmas regras do Corel). ADESIVOS
  (`organizar_adesivo`): pilhas só pelas caixas (`ac.agrupar_pilhas`), a pilha INTEIRA vira 1 bitmap. Sem
  ConvertToBitmap por script, o contorno é `pilhas_em_bitmap`: `JS_MOLDES` (1 run_script: por pilha um quadro
  retangular com a caixa EXATA da base, sem contorno/preenchimento, nome `NOME_MOLDE`, com cópias da pilha; cópia da
  base sem contorno e, se forma comum sem preenchimento, branca) e, no MESMO script, seleciona o molde e grava o PNG
  com `__call('export', {format:'png', selection:true, dpi})` (documento do script; a ferramenta MCP `export` da
  seleção deu PNG só com a base branca na janela real = "retângulos brancos" de 2026-12-17, e ficou só de reserva)
  → CONFERE cada PNG (`nesting/png_conteudo.py`, Python puro: filtros None/Sub/Up com inteiros grandes; tamanho,
  pixel visível, cor diferente da base `_fundo_da_base` quando há objetos por cima; ruim = reserva pela ferramenta
  e confere de novo; ainda ruim = pilha não montada) → `undo` tira os moldes (`_tirar_moldes` confere os ids
  da página; não bateu = redo + apaga o que é novo, aviso) → `JS_MONTAR` (1 run_script = 1 Ctrl+Z): `ImportBitmap`,
  `SetSize/SetPosition` na caixa da base, conferida a `TOLERANCIA_ALINHAMENTO_MM` 0,1; o bitmap entra no quadro da
  PRÓPRIA base (o `Duplicate` vai para o topo da camada e não há `OrderFrontOf`: assim a ordem fica), contorno e
  preenchimento uniformes da forma regravados (o `PlaceInsideFrame` os troca pelo padrão), conteúdo antigo e o resto da
  pilha apagados; pilha com erro = bitmap apagado, originais ficam. PNG em pasta temporária (o bitmap fica embutido).
  Depois, `JS_CONFERIR` (só leitura: PowerClip com 1 bitmap na caixa, objetos da pilha consumidos); falhou = `undo`
  da montagem (ids conferidos), `desfeito` no resultado e `servico` diz "ADESIVOS NÃO APLICADO".
  Base em GRUPO (o Corel solda): `_bases_em_grupo` lê o PathData das partes e `uniao_em_caminho` (shapely; sem ele,
  erro e o original fica) gera o recipiente com `CreatePath` (vai para o topo da camada; estilo da 1ª parte); o grupo sai.
  Bitmap sempre RGB (aviso no modo CMYK); efeitos entram como renderizados. SÍMBOLOS (2026-12-17): a instância
  (`Type` 'Symbol') e o grupo com uma dão ao script a caixa de reserva 10x10 mm (o `Bounds` não é o desenho; não há
  revert/ungroup por script; `ConvertToCurves` também dá 10x10), então `corrigir_caixas_de_simbolos` roda antes de
  agrupar as pilhas: `JS_MEDIR` põe uma cópia num quadro (fundo branco e, em outro, preto) e exporta o PNG, 2
  passadas (janela de 600 mm a 10 dpi; janela justa a até 254 dpi), `png_conteudo.caixa_visivel` acha a caixa dos
  pixels; grava em `arv` a caixa real (o `undo` tira os quadros); não mediu (vazio, passa da janela) = pilha com
  erro, original fica. Pilha com base símbolo (`simbolo` em `dados`): sem branco/sem contorno no molde e, na
  montagem, o quadro é NOVO (`CreateClipFrame` na caixa medida; a instância não vira quadro) e a instância sai.
  `_conferir_montagem` também compara a página inteira (ids soltos ou sumidos = `undo` + 'NÃO APLICADO' com o
  motivo). 2026-12-18 (usuário: 16 instâncias do mesmo símbolo, 15 sumiram): a regra transitiva de
  `ac.agrupar_pilhas` juntava tudo numa pilha só (caixas medidas se tocam) e o bitmap único, recortado na base da
  primeira, engolia as outras; agora `agrupar_pilhas_com_simbolos` (instância = âncora, nunca 2 na mesma pilha; o
  solto vai para a âncora com mais área em comum) e `_conferir_montagem` conta objetos e instâncias antes x depois
  (`JS_CONTAR`) e recusa pilha com mais de 1 instância ('ADESIVOS NÃO APLICADO' + undo). Os ~19 s da medição eram
  o decodificador PNG puro (`caixa_visivel`): agora soma byte a byte em inteiros (filtros 1/2) e varre só as margens
  (~4x); `_tirar_moldes` marca no log as leituras de ids. Testes: `teste_tracedraw_adesivo_simbolo2.py` (caso do
  usuário, falha no código antigo), `teste_png_caixa_filtros.py`. Teste: `teste_tracedraw_adesivo_simbolo.py`; sondas `tracedraw/sonda_adesivo_simbolo.py`,
  `sonda_simbolo_*.py`. 'Transformar em adesivo'
  (`adesivo_para_svg`, chamado por `tracedraw_acabamento.preparar_svg(adesivo_no_svg=True)` logo depois da cópia e
  antes de gradientes/base/cores; depois relê a página): `decidir_membros` = a regra do `corel_acabamento.
  adesivo_para_svg` (PowerClips do mais alto ao mais baixo, por baixo/travado/fora com os MESMOS motivos), triagem pela
  caixa, atalho do recipiente retangular, 1 run_script `JS_CAMINHOS` com o `PathData` só dos candidatos; dentro/fora
  por `dentro_do_adesivo` (shapely, se instalado, com `buffer(tol).covers`; senão `ac.objeto_dentro_do_adesivo`);
  furos pela regra par-ímpar (`poligonos_de_aneis`). Ligação: `servico._acabamento_td` (ADESIVOS e SVG);
  `progresso_etapas.PLANO_TD_ADESIVO/PLANO_TD_SVG_ADESIVO` (etapas `adesivo: moldes e PNG das pilhas`, `adesivo:
  conferir os PNG` (pilha i/n), `adesivo: desfazer os moldes`, `adesivo: montar PowerClips (bitmap)`, `adesivo:
  conferir a montagem`). Testes: `teste_tracedraw_adesivo.py` (binário real + Corel falso nos mesmos casos; confere
  os pixels dos PNG embutidos), `teste_tracedraw_adesivo_conferencia.py` (decodificador = referência nos 5 filtros;
  1 e 240 pilhas; PNG branco simulado = nada montado e 'NÃO APLICADO'; reserva; conferência ruim = desfeito);
  tempo: `medir_tracedraw_adesivo_antes_depois.py <raiz> [n]`.
  Sondas: `tracedraw/sonda_adesivo*.py`.
  **Cancelar em ADESIVOS e SVG (20/12/2026, os dois motores):** `servico.acabamento(..., cancelar=)` (o Controlador passa
  `cancelar=self._cancelar.is_set` quando a função aceita o parâmetro; as de teste sem ele seguem valendo) → motores
  `corel_acabamento.organizar_adesivo/adesivo_para_svg` e `tracedraw_adesivo.organizar_adesivo/pilhas_em_bitmap/
  adesivo_para_svg` e `tracedraw_acabamento.preparar_svg`. Só ENTRE etapas/pilhas (`nesting.contorno.checar_cancelamento`,
  nunca no meio de uma chamada; TraceDraw: a montagem é 1 run_script único e antes dele os moldes já são desfeitos).
  `Cancelado.passos` = quantos passos de desfazer já foram dados; `servico._cancelado_acabamento` desfaz SÓ esses
  (Corel `doc.Undo(n)`, TraceDraw `undo` n vezes; 0 passos = não desfaz nada, para nunca desfazer algo do usuário),
  devolve `cancelado=True`, mensagem "Cancelado..." (barra/relatório) e `rt.nota("CANCELADO ...")` (log de tempo); se
  o desfazer falhar, a mensagem manda usar Ctrl+Z. No SVG do Corel não há ponto de parada depois de criar a base (nº de
  passos desconhecido). Sem `cancelar` as chamadas são idênticas às de antes. Teste: `teste_cancelar_acabamento.py`
  (Corel falso com varrimento do ponto de cancelamento + TraceDraw real conferindo páginas/objetos idênticos).
  **Leitura menor (TraceDraw, 'Transformar em adesivo'):** `decidir_membros` com ≥ `LIMIAR_LEITURA_EM_DUAS_ETAPAS` (6)
  candidatos lê o `PathData` só dos PowerClips e, depois, só dos objetos que a caixa não decide (recipiente retangular
  com a caixa dentro = dentro sem ler o objeto); abaixo do limiar, 1 chamada como antes. Resultado idêntico (teste com 400
  cenas aleatórias x 2 tolerâncias). O log traz `adesivo-svg: leitura de curvas/nós de N forma(s) em X s: <formas>` e, se
  ≥ 5 s, uma linha "Aviso: leitura longa...". Teste: `teste_adesivo_leitura_menor.py`. Corel: `ler_pecas` lê LeftX/TopY
  1 vez por forma (antes 4), `CacheGeometria.obter/guardar(posicao=)`; teste `teste_ler_pecas_lote.py`. O TraceDraw já lê a
  seleção e os caminhos num run_script só (nada a agrupar).
  BASE e SVG no TraceDraw: `tracedraw_acabamento.py` (Python puro + JS; mesmas regras puras do Corel: `catalogo/base.py`
  e `nesting/acabamento.py`). Um run_script por etapa: `JS_LER` (árvore da página: camadas, grupos, quadros de recorte,
  cores {v, hex}), `JS_COPIAR` (`Page.Duplicate()` renomeada 'PathDraw SVG', apaga na cópia o que não foi escolhido,
  confere a posição, ativa e seleciona; devolve a árvore nova), `JS_BASE` (retângulos na 1ª camada = a de baixo,
  `OrderToBack`), `JS_PINTAR` (todas as cores); ferramenta `export` grava o SVG em `svg_tracedraw/` (no .gitignore) e,
  só com gradiente, um SVG temporário antes para ler as paradas (`paradas_do_svg`; o run_script não as dá). Cores:
  `rgb_para_cmyk` próprio (sem ICC), CMYK pulado, magenta = CMYK 0,100,0,0 (sai #ec008c), cor de MATERIAL em RGB
  EXATO só no TraceDraw (`alvo_svg`; conferido no SVG exportado: `conferir_materiais`). Ligação: `servico.acabamento(...,
  motor=)` → `_acabamento_td` (Corel sem motor = igual a antes); `Controlador._base_agora_td/_medir_base_td`;
  `progresso_etapas.plano(..., motor='tracedraw')`. Teste: `teste_tracedraw_base_svg.py` (binário real + Corel falso).
  VARREDURA dos botões nos dois motores (`/root/co/testes/pathdraw/teste_botoes_dois_motores.py`: Corel falso e TraceDraw
  real `--mcp`, em 'fechado', 'MCP desligado', 'erro de conexão estranho', seleção vazia e peças selecionadas): nenhum
  botão trava nem termina sem mensagem; nenhum texto/etapa do log do TraceDraw cita o Corel. Nomes: `motor.trocar_nome`
  (CorelDRAW e a palavra Corel → rótulo do motor; Corel = texto igual) no servico, no texto "Conferindo o ...", na etapa
  "reconferir o estado do ...", no aviso de fechar e nos logs de erro (`<rótulo>: <versão>`); na tela web, `nm()` e
  `nomeNosTextos()` (app.js, no `aplicarMotor`) trocam os textos fixos e `title` do HTML/JS (ficam de fora o seletor,
  `[data-so-corel]`, `[data-fixo-corel]`, `.nota-em-breve`). `MotorTraceDraw.conectar` só levanta `ErroTraceDraw` (qualquer
  outro erro de rede vira mensagem 'Não consegui falar com o TraceDraw (...)'). Tk (reserva): rótulos fixos não trocam.
  Seletor: web `#sel-motor` (seção CorelDRAW), Tk `var_motor`; `Controlador.escolher_motor`. Launcher: cartão
  `tracedraw` (`launcher.verificar_tracedraw`). Roteiro do usuário: `TESTE-TRACEDRAW.md`. Testes:
  `teste_motor_tracedraw.py` (binário real `--mcp`), `teste_motor_tracedraw_http.py` (falso do `--mcp-window`),
  `teste_motor_seletor.py`, `teste_launcher_tracedraw.py`. Levantamento: `/root/co/testes/pathdraw/tracedraw/`.

- Núcleo (Python puro, sem COM): `nesting/` (`quantidades.py` tem as regras de quantidade, inclusive
  `ler_quantidade_todas` / `aplicar_a_todas`, "Quantidade para todas"; `acabamento.py` tem as regras do
  adesivo e do SVG do PathToMesh: cores hex exatas, PILHAS (`agrupar_pilhas`: SÓ caixas, nunca lê curva/contorno), regra nova do
  SVG (`decidir_svg`), regra antiga (`regra_fundo`; opção desligada), gradiente (`cor_media_gradiente`,
  `media_dourada`, `contorno_do_gradiente`) e conferência de posição).
- Gradiente (sempre ligado; adesivo/PowerClip fica): leitura e conversão em `corel_acabamento.py`
  (`ler_preenchimento`: Fill.Type e, em tipo desconhecido, Fill.Fountain; `_paradas`: Colors + pontas;
  `gradiente_em_acrilico`), usada pelo botão SVG (`_tratar_svg`), por Limpar/Exportar
  (`corel_catalogo.achatar_gradientes`) e pelo Aplicar de materiais (linha `achatar`). Diagnóstico por peça na
  chave `diagnostico` do resultado e no log (TEMPORÁRIO: tirar o registro forçado em `pathdraw_app.py` depois de
  confirmado no Corel). Teste: `/root/co/testes/pathdraw/teste_gradiente.py`.
- Centralizar na página (`centralizar_h`/`centralizar_v`, padrão desligadas): `nesting/centralizar.py`
  calcula o deslocamento do bloco; `corel.PonteCorel.aplicar` soma ao destino de cada peça (mesmo passo de
  desfazer), por página (no TraceDraw também, por chapa/página); com chapas lado a lado é um bloco só; a sobra não é marcada (aviso). A prévia e o
  relatório continuam sem o deslocamento. Sem opção na CLI. Teste: `/root/co/testes/pathdraw/teste_centralizar.py`.
- Enviar ao catálogo (só janela web; sem rede, um documento por vez, só a página ativa): puro em `catalogo/`
  (`caminhos.py` código/modalidade pelo caminho, destino `<troféu>/SVG/<código>.svg`, o que falta,
  `catalogo.local.json`; `conferencia.py` uma regra para itens do SVG e do Corel; `ficha.py` contrato
  `/root/co/contratos/svg-ficha-pathdraw.md`), COM fina em `corel_catalogo.py` (a confirmar no Windows: veja o
  topo do arquivo), junção em `servico_catalogo.py`, `Controlador.catalogo(acao, dados)` / evento `catalogo`,
  seção `data-secao="catalogo"`. Tabela de cores vendorizada em `vendor/pathtomesh/` (hash em `VERSAO`).
  Roteiro do usuário: `TESTE-ENVIAR-CATALOGO.md`. Testes: `teste_catalogo_{puro,corel,janela}.py` (o puro lê
  `/root/Catalogo`).
- ADESIVO QUE NÃO PODE SUMIR (`catalogo/adesivos.py`, puro; KAR25004): conferência VERMELHA dizendo qual adesivo
  (tamanho e lugar) quando ele (a) está na página de origem e não na cópia 'PathDraw SVG' (botão SVG com 'Só a
  seleção' copia só o selecionado), (b) está atrás de uma chapa de base ou (c) não tem `<image>` no SVG. Entra em
  Conferir, Exportar, botão SVG (aviso), Trocar base/Fazer tudo, nos dois motores (`tda.avisos_de_adesivos`,
  `corel_catalogo.avisos_de_adesivos`). Criar a base recusa adesivo em camada travada por baixo; Trocar base recusa
  apagar adesivo agrupado com a base. `servico_catalogo._publicar` (único caminho para o catálogo) nunca grava imagem
  embutida e apaga de `<código>_Images/` só os `<código>_ImgIDn` que o SVG novo não usa. Testes:
  `teste_adesivo_sumido.py`; caso real (cópia): `kar25004/{reproduzir,fazer_tudo,ler_cdr}.py`.
- TELA de Enviar ao catálogo (`#cartao-catalogo` em app.html; só disposição, os ids e as ações são os de sempre): etapas
  'Fazer tudo' no topo e `.etapa-cat` Troféu, Preparar e Enviar (botões secundários) e três `<details class="avancado"
  data-grupo-cat>`: `gr-cat-ajustes`, `gr-cat-corrigir`, `gr-cat-predefinicoes` (Editar as bases fica dentro deste).
  O que o usuário abre fica em `grupos_catalogo` do config.local.json (`configuracao.GRUPOS_CATALOGO`); abrir sozinho
  não grava. Em app.js: `resumirAutomatico` (frase `txt-cat-auto` e "Mudado por você" em `txt-cat-mudado`),
  `revelarCatalogo` (depois de cada resposta: abre o grupo da lista ou do botão citado no erro, por `PISTAS_GRUPO`, e
  rola até a mensagem; botão novo citado em erro = pista nova), `SO_DA_TROCA` (desligados no Corel) e `btn-cat-base-ir`
  (Corel: leva a Criar base agora). Mensagens das predefinições de base saem em `st-cat-bases`, no próprio grupo.
  Testes no Chromium: `teste_tela_catalogo.py`; imagens: `capturar_tela_catalogo.py antes|depois` → `tela-catalogo/`.
- Preparação (mesma seção, `corel_catalogo.preparar`, UM passo de desfazer, em Limpar e Exportar):
  adesivo sempre em bitmap (`corel_acabamento.powerclips_em_bitmap`: reusa `_uma_pilha(no_lugar=True)`, um
  PowerClip por vez; mantém ordem/nome; pula o que já é um bitmap só COM a caixa do recipiente). `_uma_pilha`
  converte a duplicata inteira (base sem contorno; sem fill ganha branco), `_ajustar_bitmap` garante caixa do
  bitmap == recipiente (`TOLERANCIA_BITMAP_MM`; recorta com `Intersect`+`Bitmap.Crop`, ajusta com `SetSize`,
  senão ErroPeca; a confirmar no Corel), recipiente com o contorno ORIGINAL da base (o magenta só entra no
  botão SVG); no ADESIVOS a pilha INTEIRA (base PowerClip + textos/curvas/objetos por cima) vira 1 bitmap.
  Testes: `teste_adesivo_caixa.py`, `teste_adesivo_pilha_inteira.py`. A opção 'Criar a base ao converter para
  SVG' (`ck-svg-base`) fica junto dos botões, em Resultado (aba SVG), e na janela Tk (`var_criar_base`). Base: 'Criar base agora' (`criar_base_agora`), base
  medida da seleção (`catalogo/base.medir`, `teste_base_medida.py`), predefinições com duplicar/renomear/padrão
  (`base_padrao` volta escolhida ao abrir). Base automática só no Exportar
  (geometria e predefinições puras em `catalogo/base.py`; guardadas por `predefinicoes.py` em `bases`/
  `base_atual`, sem entrar no exportar/importar; nome `base.MARCA` = aviso na conferência; confirmação
  `confirmar: 'base'` antes de gravar). 'Ignorar seleção' = camada oculta `NOME_CAMADA_FORA`.
  Teste: `teste_catalogo_base.py`.
- BASE EM PERSPECTIVA AO EXPORTAR (só TraceDraw): `tracedraw_base_exportar.py`. AVISO: depois de `cartao`/`abrir`, na mesma
  tarefa e com a resposta já na tela, o Controlador emite `base_perspectiva` ('verificando' e depois `ttb.verificar`:
  'encontrada'|'real'|'nenhuma', ou 'erro'), só leitura, com o cliente já conectado (`motor.cliente_recente`); a tela
  (`mostrarEstadoBase`, `txt-cat-base-estado`) só mostra 'Verificando...' depois de 300 ms. EXPORTAR: com a caixinha
  `ck-cat-base-exportar` (config `procurar_base_exportar`, ligada) o pedido leva `troca` (os ajustes); achou = resposta
  `confirmar: 'base_perspectiva'` com a prévia do botão (`montar_previa`, comum aos dois, aqui SEM usar a seleção) e o
  pedido volta com `base_perspectiva` 'tirar' | 'manter'; cancelar = `base_trocar_cancelar`, que devolve página e seleção
  (`plano['voltar']`). 'tirar' com 'Deixar pronto' = `tp.executar(catalogo=pedido)`: o SVG da página pronta vai direto para
  o destino do catálogo (nenhum outro SVG); conferência vermelha = `ConferenciaVermelha` (desfaz tudo e pergunta). Sem
  'pronto' = troca e segue `tracedraw_catalogo.exportar` sem base automática (`base_perspectiva: 'feita'`). As perguntas
  de sempre continuam (`sobrescrever`, `existe` para o CDR). Testes: `teste_base_perspectiva_exportar.py <CÓDIGO|SEMBASE>`
  (um por vez), `teste_tela_catalogo.py`; imagens: `capturar_base_perspectiva.py` → `tela-base-perspectiva/`.
- 'FAZER TUDO' (`btn-cat-tudo`, o ÚNICO `botao-principal` do cartão; só TraceDraw: no Corel, `MotorCorel.INDISPONIVEL`):
  `tracedraw_fazer_tudo.fazer`, ação `fazer_tudo`. Só encadeia: `tp.documento` (o TraceDraw não dá o caminho do .cdr
  aberto) → `ttb.verificar` → `tbe.montar_previa` (sem mostrar) → `tp.executar`. Sem estado entre pedidos: as perguntas
  (`confirmar`: 'codigo' | 'varios_trofeus' | 'sobrescrever' | 'existe') vêm ANTES de mudar o desenho e 'vermelho' com ele já de
  volta; o pedido volta com a resposta. Sem troca (base de verdade ou `sem_base`): `tp.executar(plano=None, sem_troca=...)`
  na página que `_pagina_a_usar` ativa; a 'PathDraw SVG' de um '-pronto' é refeita e a velha sai (`JS_TIRAR_PAGINA`), sem
  decidir de novo o fundo. MEDIDAS da ficha: as da página pronta (antes dos materiais o corpo ainda não é reconhecido: dava
  0 x 0), salvo as digitadas. O que foi digitado no cartão só vale para o mesmo desenho (`_titulo_catalogo`). CANCELAR:
  `cancelar=` em `tp.executar`/`preparar_svg`, entre etapas, até começar a gravar (`TEXTOS_GRAVANDO`). Na tela
  (`pedirTudo`/`mostrarTudo`) a barra `#bloco-progresso` muda para junto do botão e volta a Resultado na tarefa seguinte.
  BASE (`catalogo/trocar_base.py`): regra comum (completada por `_pilha_concentrica`, que vai até `TOPO_PILHA` e leva as
  chapas de dentro), senão `_par_de_chapas` (base de uma cor: dois retângulos em degrau). Não achou: só no 'Fazer tudo',
  `tracedraw_trocar_base.achar_abrindo_grupos` abre os grupos e procura de novo (desfaz se não achar ou se o fluxo parar).
  `trofeus` separa por vazio horizontal (20 mm; 1 mm se cada um tem base) e ainda NÃO escolhe qual exportar (para 'só o
  troféu N', usar os `ids`). Testes: `teste_base_pilha_trofeus.py`, `teste_base_comum.py`; no catálogo, sem rodar o botão:
  `geo_base.py [--tudo-aberto]` + `veredito_base.py` (compara antes/depois), `diag_base.py`.
  TRÊS CAMINHOS da base no 'Fazer tudo': TROCAR (achou a base desenhada: apaga e põe a de verdade), CRIAR (não achou:
  `ttb.previa_criar` → mesmo `ttb.aplicar`, Automática 3+6 mm no pé do corpo (`tb.corpo_para_criar`, `_pe_criado`,
  `chapas_criadas`), SEM apagar nada; `base_criada`) e `sem_base`/`--sem-base` (a pedido: exporta sem base nenhuma).
  MEDALHA (modalidade) vai sem criar, com aviso; `varios_trofeus` continua parando; sinal de base já desenhada em imagem
  (`pode_ja_ter_base`, grupos abertos, sombra) cria mas deixa a conferência amarela. Teste: `teste_criar_base.py`; lote
  no catálogo: `lote_criar.py`, `diag_vermelho.py` (com x sem criar).
  Testes: `teste_fazer_tudo.py <CÓDIGO> [extras]` (todos: `rodar_fazer_tudo.py`), `teste_tela_catalogo.py`; imagens:
  `capturar_fazer_tudo.py` → `tela-fazer-tudo/`.
- 'FAZER TUDO' SEM JANELA (`fazer_tudo_servidor.py`, só Linux): roda o MESMO `tft.fazer` numa cópia em
  `<temp>/CATALOGO/<modalidade>/<código>/`, com `tracedraw --mcp` (stdio) e `recent_files` falso; publica em `--saida` só
  o que ficou 'pronto' (o SVG por último). Original conferido por hash. Trava `<tmp>/pathdraw-tracedraw.lock` (ocupado =
  erro na hora), >= 1500 MB livres para começar, mata acima de 900 MB de RSS ou de `--tempo-limite` (600 s); SIGTERM
  limpa tudo. DPI 300 como na tela (`--dpi`); arquivo grande pode dar `memoria` (CAM25004 `--sem-base`: passa de 1400 MB
  em 300 dpi, 700 MB em 150). Outras opções: `--min-livre-mb`, `--max-rss-mb`, `--trava`.
  CONTRATO versão 1, última linha do stdout (saída do processo: 0 pronto, 2 precisa_de_voce, 1 erro):
  `versao`, `resultado` ('pronto'|'precisa_de_voce'|'erro'), `codigo`, `modalidade`, `motivo` ('' no pronto;
  precisa_de_voce: 'sem_base' (o botão já não pede: cria), 'varios_trofeus' (com `trofeus` [{n, caixa {x,y,w,h} mm, tem_base}], n da esquerda),
  'vermelho', 'codigo', 'adesivo'; erro: 'memoria', 'tempo', 'abrir', 'ocupado',
  'interrompido', 'outro'), `mensagem`, `conferencia` ('verde'|'amarelo'|'vermelho'|null), `avisos` [texto], `etapa`
  ('pronto', onde parou ou ''), `arquivos` [relativos a `--saida`, só no pronto], `medidas` {altura_mm, largura_mm},
  `materiais` [{cor, nome, quantas}], `base_criada` (bool), `segundos`, `pico_mb` (RSS do TraceDraw), `versao_pathdraw`. Campo novo não muda
  a versão; mudar ou tirar um campo ou motivo muda. Testes: `teste_fazer_tudo_servidor.py [falso|real]`,
  `levantar_servidor.py <CÓDIGO|+N>...`.
- Botão 'Tirar base em perspectiva' (nome antigo 'Trocar base', que segue nos ids, ações, etapas do log e módulos; aba
  SVG, etapa Preparar; só TraceDraw): regra pura em `catalogo/trocar_base.py`. ACHAR a base antiga: só posição,
  1ª página (larga >= 65%, topo nos 25% de baixo e atrás das demais; PowerClip/bitmap/texto ficam e não medem o pé;
  sombra = retângulo com efeito que cobre tudo; grupo único = olha dentro; seleção do usuário = a base). As chapas seguintes
  da mesma pilha (mesmos lados, encostadas, subindo: `_continua_a_pilha`) também saem, mesmo acima dos 25%.
  FORMA (`detectar_forma`): elipse larga (ou curva em forma de elipse) na antiga = círculos; o usuário pode forçar.
  CENTRO = o do PÉ (`pecas_do_pe` + `medir_pe`: largura do contorno do corpo nos `FAIXA_PE_MM` = 10 mm de baixo; nos 8 SVG
  prontos do usuário a base está a até 2,3 mm dele, contra até 19 mm do centro do corpo); sem medida = centro da base
  antiga + aviso. PROPORÇÃO automática (padrão, `chapas_automaticas`): largura antiga x 0,953 (reta) ou 0,843 (redonda),
  profundidade 0,48, pé a 33%/40%, recuo 6/5 mm, nunca menor que o pé + 8 mm por lado; página '3d' = tamanho exato;
  a predefinição é opção (`chapas`, `arredondar`). PLAQUINHA (`sobre_a_base`/`acompanhar`): o que estava na frente da
  antiga anda em bloco para a frente da nova. Ligação em `tracedraw_trocar_base.py`: `previa` (lê, seleciona, devolve o
  plano) e `aplicar` (`JS_TROCAR`, 1 run_script = 1 Ctrl+Z; recusa se o desenho mudou desde a prévia; erro = `undo`).
  CORES das chapas (só o preenchimento): regra pura em `catalogo/cores_base.py`, leitura em `tracedraw_cores_base.escolher`
  (chamada pela `previa`). INTERNA = a cor da peça de fundo (`tb.peca_de_fundo` + `tda.cor_do_fundo`, a mesma do botão SVG).
  EXTERNA = a segunda cor: área VISÍVEL por cor (`areas_visiveis`, varredura por linhas; PowerClip cobre mas não dá cor;
  base antiga, plaquinha, texto, bitmap e grupo transformado fora), tons juntos por `mesma_cor` (`TOLERANCIA_TOM` = 15 no
  Lab; pretos por `ESCURO_L`), fora a do fundo e detalhe < `AREA_MINIMA` (1%). Sem segunda cor = a do maior adesivo do
  corpo se for todo em vetor; senão dourado (`tb.DOURADO`; preto se o fundo for dourado) com aviso. Nunca as duas iguais.
  Uma chapa só = a cor do fundo. À mão: `cores` {'interna','externa'} na ação `base_trocar` (campos na janela da prévia,
  `camposDeCor` em app.js, zerados a cada clique no botão). Regra x SVG do usuário: `referencia-bases/medir_cores.py`;
  amostras: `entregar_trocar_base.py <CÓDIGO> auto cores` → `entrega-cores/`; testes: `rodar_cores.py`.
  PRONTO PARA O PATHTOMESH (`ck-cat-troca-pronto`, ligado): `tracedraw_pronto.executar`, em sequência: troca;
  `tda.preparar_svg(pronto=True)` = a página nova 'PathDraw SVG' com as regras dos botões SVG e ADESIVOS (mais: abre grupos
  com PowerClip, limpeza do catálogo e contorno do adesivo em RGB exato #ec268f; o botão SVG sozinho segue em CMYK, que
  sai #ec008c); SVG leve e validação puros em `catalogo/pronto.py` (imagens em `<nome>_Images\`, x/y/width/height sem
  transform, `validar` com a tabela do PathToMesh) + ficha; `save` versão 25 em `<nome>-pronto.cdr`. NUNCA por cima do
  original; já existe = pergunta (`confirmar: 'existe'`; `existente`: 'substituir'|'outro_nome'). Etapa falhou = diz qual,
  `undo` até a foto das páginas bater e nenhum arquivo pela metade. MATERIAIS (só com
  `pronto`; o botão SVG não muda): contorno que não é de material conhecido = MDF 3 mm (`Plano(mdf=True)`; o contorno é
  refeito, `limpo`, porque o que fica atrás do preenchimento sai no SVG como área pintada, sem cor de contorno); corpo com
  mais de `tb.ALTURA_FUNDO_6_MM` (300, estrito; `altura_sem_base` = sem base e sem plaquinha, no plano da prévia) = a
  peça de trás (`tb.peca_de_fundo`) em MDF 6 mm (`tda.decidir_fundo`; fundo de outro material ou gradiente fica, com
  aviso). TRANSPARÊNCIA (todos os caminhos que põem contorno): regra única em `nesting/acabamento.py`
  (`contorno_do_transparente` = `#fff212` se sem contorno, cor sem material, `#fefefe` ou `#373435`; `aviso_transparente`
  para MDF/base; `contorno_do_gradiente(..., transparente)`). TraceDraw lê `Shape.Transparency` (0-100) dentro da árvore
  (`o.tr`; `Arvore.transparentes` herda do grupo); Corel usa `Transparency.Type` (`ca.ids_transparentes`); o Exportar tem
  `tcat._ops_transparentes` / `cc._contornar_transparentes`. Peça transparente não vira fundo MDF 6. As que foram para 3 mm vão em `duvidas`; bitmap solto em `imagens_soltas`. O TraceDraw não diz o caminho de um .cdr aberto (`file` = null): `tp.documento` usa o
  `recent_files` do settings.json das preferências com o mesmo nome; sem ele, pede a pasta ('Salvar em').
  PLAQUINHA NO 3D (só com `pronto`, só na página 'PathDraw SVG', depois das cores e antes de exportar): o motor põe as
  costas do corpo na linha do pé e as camadas crescem para a frente, por cima da base. `catalogo/pilha_3d.py` (puro)
  repete o empilhamento do blender_engine (`ESPESSURA_MM` = as `extrusao` dele: se mudarem lá, mude aqui), `frente` dá a
  face da frente (camadas até `FAIXA_FRENTE_MM` acima do pé) e `colocar` centraliza na área livre até a borda da chapa
  interna (`FOLGA_TROFEU_MM` 2; reduz por igual até `REDUCAO_MAXIMA` 25%). `tracedraw_plaquinha.colocar` lê e aplica (1
  run_script); sem adesivo deitado ali = nada muda. Testes: `teste_plaquinha.py [CÓDIGO]` (antes x depois); medir
  qualquer SVG: `medir_plaquinha.py`.
  Ações `base_trocar`/`base_trocar_aplicar` (`Controlador._trocar_base`, plano em `_troca_base`, vale uma vez). No Corel:
  `MotorCorel.INDISPONIVEL` (id do botão -> aviso) desliga o botão. Testes: `teste_trocar_base_puro.py`,
  `teste_trocar_base_arquivos.py <CÓDIGO>` e `teste_trocar_base_pronto.py <CÓDIGO>` (um arquivo real por vez, em cópia;
  memória vigiada em `trocar_base_comum.py`); medir os SVG do usuário: `referencia-bases/medir_pe.py`; amostras:
  `entregar_trocar_base.py <CÓDIGO>` → `entrega-trocar-base/`; todos em sequência: `rodar_trocar_base.py`; altura e fundo
  dos SVG do usuário: `referencia-bases/medir_fundo.py`; a pilha de um layout: `referencia-bases/sonda_pilha.py`.
- PowerClip já MOVIDO no TraceDraw: as caixas de `FrameContents` vêm nas coordenadas do quadro, não da página. `JS_MONTAR`
  (tracedraw_adesivo) confere tirando e recolocando o bitmap, e devolve `dentro` (caixa local) para o `JS_CONFERIR`; antes
  "corrigia" e o bitmap saía deslocado em dobro. Teste: `teste_tracedraw_adesivo_movido.py`.
- PowerClip DENTRO DE GRUPO ao exportar (TraceDraw, 30/12/2026, KAR25024: "1 objeto(s) sumiram (ids 44)" sem nada ter
  sumido; 64 dos 151 .cdr lidos do catálogo têm isso): `_conferir_montagem` compara a página inteira COM o conteúdo dos grupos
  (`Arvore.pais` x `JS_ESTRUTURA`: a mais, a menos ou em outro grupo = `undo`; 'culpada' = a pilha que deu o problema).
  Dentro de grupo movido/girado/esticado/espelhado o script só vê medidas locais e o bitmap sairia deslocado:
  `abrir_grupos_transformados` (`JS_GRUPOS`: abre uma CÓPIA e compara os contornos; `undo`) desagrupa só esses, com aviso.
  EXPORTAR QUE FALHA desfaz tudo (`tracedraw_catalogo.exportar`: `_foto` da página antes, `_desfazer_exportacao` até bater, no
  máximo os `passos` contados; `motor.exportacao_aberta` = o pedido anterior, que parou numa pergunta, entra junto se o
  desenho não mudou; a base tirada sem 'Deixar pronto' também, `base_tirada`). A página aberta e a seleção voltam
  (`ttb.restaurar_depois_de_falhar`, também no `tp.executar`). MEDIDAS da ficha (`tcat.medidas_da_ficha`, a mesma do 'Fazer
  tudo'): app.js manda em branco a que o usuário não mudou e ela é lida do corpo depois da preparação; exportar 'como está'
  com a base desenhada pode medir a base (sai aviso). Adesivo que não vira bitmap agora PARA a exportação (antes: aviso amarelo e base criada), com
  `_mensagem_adesivo` curta; o relatório vai em `#det-cat-log` ('Ver detalhes', recolhido só na falha). Testes:
  `teste_exportar_adesivo_grupo.py <CÓDIGO>`, `teste_fazer_tudo_adesivo.py <CÓDIGO>`, `rodar_adesivo_grupo.py`, `teste_tela_exportar_falha.py`,
  `rodar_adesivo_catalogo.py`; sondas `tracedraw/sonda_grupo_*.py`; imagens em `tela-adesivo-grupo/`.
- Abas do topo (só web): ENCAIXE | SVG (`.abas` no topo, `body[data-aba-ativa]`, `trocarAba()` em app.js; o CSS esconde
  `[data-aba="svg"]` na aba ENCAIXE e vice-versa; ids e funções não mudaram). ENCAIXE: predef, peças, tamanho, opções,
  páginas, Simular/ENCAIXAR, prévia. SVG: Adesivo e SVG, Enviar ao catálogo (base, ignorar seleção, exportar), ADESIVOS/SVG.
  CorelDRAW fica nas duas. A janela Tk não tem abas.
- Base pela seleção: `corel_catalogo.caixa_do_trofeu` usa o retângulo dos objetos selecionados (visíveis) se houver
  seleção; sem seleção, as peças com material da página (regra pura `catalogo/base.escolher_referencia`). Medir a base
  (`medir_base_selecionada`) NÃO usa a seleção (ela é a própria base).
- Base ao converter para SVG: checkbox `ck-svg-base` (aba SVG) → `criar_base` em `servico.acabamento('svg')`, com
  `base` = predefinição escolhida (injetada por `Controlador._acabamento`). `corel_catalogo.criar_base_na_conversao`
  só cria se nenhum objeto da página tem contorno de cor de base (`base.decidir_base_na_conversao`); senão avisa.
  Roda ANTES do SVG, num passo de desfazer próprio. Teste: `teste_base_selecao_aba.py`.
- SVG numa CÓPIA: `servico.acabamento('svg')` chama `PonteCorel.copiar_para_pagina_nova` (Duplicate + MoveToLayer
  numa página nova do mesmo tamanho, ordem preservada, posição conferida, página nova ativa e cópias selecionadas;
  falhou = apaga a cópia e a página). Base, magenta e conversão só mexem nessas cópias; os originais não são tocados.
  O ADESIVOS sozinho não copia. Passo de desfazer próprio: `NOME_DESFAZER_COPIA`.
- 'Transformar em adesivo' (aba SVG `ck-svg-adesivo`; Tk `var_adesivo_svg`; chave `adesivo_no_svg` em
  `servico.ler_opcoes_acabamento`): só no botão SVG, na cópia, ANTES da base e das cores. Regra pura em
  `nesting/acabamento.py` (`objeto_dentro_do_adesivo`, `ponto_no_adesivo`, `amostras_do_contorno`,
  `TOLERANCIA_DENTRO_MM` 0,2): objeto TODO dentro do contorno (geometria da forma; caixa se não der para ler);
  COM fina em `corel_acabamento.adesivo_para_svg` (reusa `_uma_pilha`, um PowerClip por vez; PowerClips do mais alto
  ao mais baixo; objeto por baixo, símbolo, travado ou que passa para fora fica à parte; relatório com contagem e
  motivos). Teste: `/root/co/testes/pathdraw/teste_svg_adesivo.py`.
  Velocidade (log real: 96 s antes da 1ª chamada COM): curvas/nós só são lidos DEPOIS de a caixa deixar o objeto
  como candidato, uma vez por objeto (cache), com atalho `caixa_se_retangulo`/`caixa_dentro` (recipiente retangular
  + caixa cabendo = dentro sem ler o objeto); etapas `adesivo-svg: ...` e `COM ler curvas/nós (...)` no log de tempo.
  `corel.sem_redesenho(app)` (Optimization/EventsEnabled/ScreenUpdating, sempre restaurados) envolve a cópia p/ página
  nova, o adesivo, a base e as cores; `ler_item(..., geometria_completa=False)` na base (só cor e caixa); cache de
  conversão CMYK por (tipo, hex) só dentro de `preparar_svg`. Testes antes/depois (Corel falso, contam chamadas COM):
  `medir_adesivo_svg_antes_depois.py` e `medir_svg_completo_antes_depois.py` (`<raiz> gravar` num worktree da origin/main).
- Cor da base criada na conversão = cor do fundo: regra pura `catalogo/base.escolher_fundo` (maior área; PowerClip
  empata a favor com >= 98%; sem cor legível = próximo maior; nada = preto avisado); leitura COM em
  `corel_catalogo.cor_do_fundo` (sólido, média do gradiente, preenchimento do recipiente do PowerClip). Bitmap não
  tem cor lida. Corel de mentira: `corel_falso_acabamento.py` agora tem páginas (Pages, AddPagesEx, MoveToLayer).
- CMYK (base e SVG): a BASE criada (agora, na conversão, automática no Exportar) sai SEMPRE em CMYK (preenchimento e
  contornos; `corel_catalogo.criar_base`, que devolve o CMYK do preenchimento; falhou converter = base não criada, nunca
  cai para RGB). No botão SVG, na CÓPIA, todo preenchimento chapado e todo contorno que não seja CMYK (RGB, HSB, Lab,
  cinza, Pantone/spot: tudo o que não é CMYK) vira CMYK pela conversão do Corel (`corel_acabamento.cores_para_cmyk`,
  último passo de cada peça em `_tratar_svg`; grupos peça a peça; conteúdo vetorial de PowerClip e paradas de gradiente
  que fica = melhor esforço; bitmap fora; o que já é CMYK não é tocado; preenchimento que não é chapado nem gradiente
  fica e é avisado). Magenta do adesivo = CMYK 0,100,0,0 (`MAGENTA_CMYK`). Comparação NORMALIZADA: `hex_normalizado`
  (usada por `corel_catalogo.hex_da_cor` e `cor_contorno_hex`) devolve o hex da tabela para uma cor CMYK (1: CMYK que o
  próprio PathDraw gravou, guardado em `_CMYK_PARA_HEX`; magenta 0,100,0,0 = `#ec268f`; 2: hex lido a até
  `TOLERANCIA_HEX_CMYK` por canal de uma cor da tabela do PathToMesh), então `tem_base`/material/magenta continuam
  funcionando. A cor do fundo da base é lida em CMYK exato (4 valores; gradiente = média em RGB, convertida na criação).
  Cor que já é CMYK (`cdrColorCMYK` ou `cdrColorCMYK255`; tipo ilegível: nome do modelo) NUNCA passa por
  `ConvertToCMYK` (o Corel real dá erro): só lê os valores; a conversão é protegida (`_converter_cmyk`, aviso no log).
  Valores de reserva do enum: CMYK=2, CMYK255=3, CMY=4, RGB=5 (o typelib do win32com tem prioridade).
  Pontos a confirmar no Corel: `Color.Type` (cdrColorCMYK/cdrColorRGB), `CMYKAssign`, `ConvertToCMYK`,
  `CreateCMYKColor`. Testes: `teste_cmyk_pular.py`, `teste_base_cmyk.py` (+ Corel de mentira com `Cor.PERDA` = ida e volta com perda).
- Material sugerido (na mesma seção): regras puras e aprendidas em `catalogo/materiais.py`
  (`materiais.local.json`, no .gitignore); COM fina em `corel_materiais.py` (a prévia são CÓPIAS com o nome
  `corel_catalogo.NOME_PREVIA`, que `formas_da_pagina` ignora; as peças só mudam no Aplicar; limpar/exportar
  recusam com prévia pendente; a confirmar no Windows: topo do arquivo). Ações `sugerir`, `aplicar_materiais`,
  `descartar_previa`, `regras`, `apagar_regra`. Teste: `/root/co/testes/pathdraw/teste_materiais.py`.
- Predefinições (núcleo, sem COM): `predefinicoes.py` (valores = opções do encaixe + dpi/cor/limite/regras
  antigas do adesivo/SVG; iniciais "Adesivo" margem 0 e "MDF" padrões; salvar/salvar como/renomear/excluir,
  `alterada`, `predefinicoes.local.json` ao lado do config.local.json, no .gitignore, lembra a última).
  Controlador: `predefinicao_*` (+ `alterada` na resposta de `guardar_opcoes`), ponte em `app_web.Api`;
  tela: bloco `#predef` fixo no topo da barra lateral + modal `#janela-nome` (app.html/app.js/estilo.css).
  Só na janela web. Teste: `teste_predefinicoes.py`.
  Exportar/importar: no núcleo `exportar_dados`/`gravar_exportacao` e `ler_importacao`/`conflitos`/`importar`
  (arquivo `{"formato": "PathDraw-predefinicoes", "versao": 1, "predefinicoes": [...]}`, sem caminhos; campos
  desconhecidos ignorados, faltantes no padrão; tudo ou nada). Diálogos de arquivo só em `app_web.Api`
  (`_dialogo_arquivo`, trocável em teste); Controlador: `predefinicoes_exportar`, `predefinicoes_importar_ler`
  (valida sem alterar) e `predefinicoes_importar_aplicar(decisoes)`. Tela: botões Exportar/Importar + modal
  genérico `#janela-escolha` (`perguntarEscolha()` em app.js; NÃO chamar de `escolha`: já existe `escolha(grupo, padrao)`
  e a duplicata quebrava `opcoes()`, por isso Salvar como…/Renomear não faziam nada). Teste: `teste_predefinicoes_importar.py`.
- Barra lateral: Predefinições é uma seção recolhível (`data-secao="predef"`, em `configuracao.SECOES`) como as outras;
  ao abrir o app só ela vem aberta (`carregarLayout` ignora o estado salvo das seções). Rótulo "Tamanho da página"
  (chaves internas como `tamanho`/`chapa` não mudam). Teste do modal de nome: `teste_predefinicoes_modal.py`.
  A seção CorelDRAW é a última da barra (no pé, `#cartao-corel { margin-top: auto }`); recolhida é uma faixa de uma linha (`#cartao-corel.fechada` no estilo.css; indicador
  `#luz-corel-faixa`, atualizado junto com `#luz-corel` por `luzCorel()` no app.js).
- Acesso rápido: `#predef-rapidas` (topo da `aside`, fora de `.barra-rolagem` e das seções), chips feitos por
  `desenharRapidas()` (app.js); clique usa `aplicarPredef(nome)`, o mesmo do seletor; o destaque vem de
  `iguais` na resposta de `guardar_opcoes` (`predefinicoes.iguais`). Teste: `teste_predefinicoes_rapidas.py`.
- Ponte COM fina: `corel.py`; `corel_acabamento.py` (adesivo: por pilha, cópia da base + UM bitmap de
  todos + PowerClip na cópia, contorno original; SVG: PowerClip = contorno magenta, sem contorno = branco, sem preenchimento
  = preto, cores existentes ficam; lote robusto: captura única, uma pilha isolada da outra, resumo
  "N pilhas: X ok, Y erro", seleção restaurada, `_limpar_powerclip` esvazia a cópia da base; `PRIMEIRO_ITEM_E_O_TOPO` = ordem de Shapes a confirmar no Corel);
  símbolos no adesivo: `reverter_simbolos` (Type = cdrSymbolShape, `Symbol.RevertToShapes`, desce em grupo,
  repete nos aninhados) roda dentro do BeginCommandGroup, antes das pilhas; falha = pilha pulada;
  detecção `_e_simbolo`: Type 23 (confirmado no Corel do usuário) e 21 aceitos, constante do typelib se existir,
  senão UMA sondagem de `shape.Symbol` por tipo desconhecido (fora de 1-7), em cache no lote; proteção
  `_desfazer_simbolo` reverte a cópia da base antes/depois de E_FAIL no PowerClip; `NOMES_TIPO` só com 6/7/23;
  modo de cor tenta ColorMode/PrimaryColorMode/ColorSpace/ColorContext; todas as reversões primeiro, por StaticID (`_Renovador` pega a referência
  de novo na página), lista recapturada depois; erro de pilha diz a etapa e o Type de cada objeto;
  testes `teste_adesivo_simbolos.py` e `teste_adesivo_placas_simbolo.py`;
  velocidade do adesivo: caixas e StaticID lidos UMA vez; pilhas só por caixas (sem teste de forma; o
  simulador conta `doc.leituras_forma` e o teste exige 0);
  teste: `/root/co/testes/trace-draw/medir_adesivo_velocidade.py` (chamadas COM por pilha; não depende dos caracteres);
  efeito Contorno no adesivo: `separar_contornos` (depois dos símbolos, antes das pilhas; `Effect.Separate`; o grupo
  gerado, Type 13, e tudo o que surgir entram na lista via `montar_lista_apos_separar`; falha = pilha pulada) e
  `_preparar_copia` (só nas cópias do bitmap: texto em curvas, caneta de contorno em objeto); nomes COM a confirmar
  no Windows; teste `teste_adesivo_contorno.py`;
  lógica entre os dois: `servico.py` (`servico.acabamento('adesivo'|'svg', ...)`, opção `regras_antigas`).
- Entrada: `pathdraw.py` (CLI, `--quantidade-todas`, `--adesivo`, `--pronto-svg`), `pathdraw_app.py`
  (Controlador + janela Tk; `organizar_adesivo` / `preparar_svg`), `app_web.py` + `ui_web/` (janela web),
  `launcher.py` + `launcher_web.py` (launcher). Botões ADESIVOS e SVG ficam na barra do ENCAIXAR (web e Tk);
  as opções (dpi, cor; em Avançado: regras antigas do SVG + mm) ficam no passo "5 Adesivo e SVG".
- Tela web em passos (`ui_web/app.html`, ordem de `data-secao`): predef, corel, pecas (1), tamanho (2, com
  margem e `ck-ajustar`), opcoes (3; `<details class="avancado">` com precisão/tempo/sobra), paginas (4,
  com centralizar), acabamento (5; Avançado com regras antigas). Chaves internas e ids não mudaram.
  `atualizarDependentes()` (app.js) liga/desliga `ck-ajustar` (Página atual) e `in-limite-mdf6` (regras
  antigas) e escreve os resumos `txt-resumo-*` dos títulos; roda a cada input/change/click na barra.
  `#guia` (passo a passo) some quando há pré-visualização. Painel por cima só < 700 px CSS (125%/150%).
  Campos: `.linha-medidas` (grade) > `.campo-rotulado` > `.com-unidade` (campo + unidade). Classes só do
  programa (o launcher não as usa). Inventário de controles: `teste_inventario_ui.py`; todos os testes:
  `rodar_todos.py` (`teste_quantidade_todas.py` já falhava na main, parte do pip do launcher).
- Cores do PathToMesh (só leitura do repo dele, `nucleo.py` MAPA_MATERIAIS; o material vem do CONTORNO):
  adesivo `#ec268f`, acrílico `#ed3237`, MDF 3 mm `#fefefe`, MDF 6 mm `#e6e7e8`. Se a tabela mudar lá,
  mude `nesting/acabamento.py`.
- Launcher IGUAL ao do PathToMesh (mesmos nomes de arquivo e funções; só muda o do projeto: nome, repo,
  `verificar_corel` no lugar de `verificar_blender`, `abrir_app` abre `pathdraw_app.py`). NÃO abre o programa
  sozinho: só no botão "▶ Abrir o app". Atualização AUTOMÁTICA na abertura (`_autoatualizar` →
  `_executar_atualizacao`, `deve_autoatualizar`, travas `_trava`/`_atualizando`/`_fim_atualizacao`/`abrindo`,
  mesma lógica, estados e mensagens `MSG_AUTO*` do PathToMesh): sem clique em Abrir atualiza na hora (resultado
  'nao'/'atualizou'/'reiniciou'/'falhou'); já clicou → adia; clique durante → espera e abre, sem reiniciar o
  launcher (avisa para reabrir); erro → aviso e segue; teste `teste_autoatualizar.py` (base: do PathToMesh).
  Atualização pelo botão: git, ou API+zip (só serve a repo público; o
  PathDraw é privado, então sem clone git o launcher manda rodar o `instalar.bat`), `proteger_config`, reinício do
  launcher quando `ARQUIVOS_LAUNCHER` mudam. `--preparar-config` (instalador; `--info-instalador` é o nome antigo).
  CSS: `ui_web/estilo.css` (compartilhado com o programa), `launcher.css` (só o layout do launcher).
  Fundo translúcido (Acrylic do Windows 11, igual ao PathToMesh): `tema_janela.fundo_translucido_pywebview`
  (DWM + WebView2 transparente; desliga com `PD_SEM_TRANSPARENCIA=1`), `Api.ativar_fundo_translucido`,
  classe `translucido` no `<html>` (app.js) e regras `html.translucido` no estilo.css. Teste:
  `teste_opacidade_pathtomesh.py`.
  Movimento (só web, padrão comum com o PathToMesh): `tema.css` define `--curva-padrao` (.4,0,.2,1),
  `--t-entrada` 280 ms, `--t-saida` 180 ms, botões 160 ms, deslize ≤ 4 px, reduced-motion global que desliga
  tudo, e `.recolhivel` (grid 0fr→1fr). Nada anima height/width (só o trilho do progresso). `animarAltura`
  em `app.js` agora só faz fade. Responsivo: clamp/auto-fit/flex-wrap e medias de 480 px (largura e altura).
  Testes: `teste_animacoes_responsivas.py`, `teste_transicoes.py`, `teste_sem_nome_antigo.py`.
- Log de tempo em tempo real (`registro_tempo.py`, Python puro; `REGISTRO` único, atalhos `rt.iniciar/fim/etapa/abrir/fechar/
  item/com/nota`; fora de uma execução tudo é no-op): cada ação do Controlador (`_em_segundo_plano`, menos "conferir Corel")
  abre uma execução e grava `logs/tempo-AAAAMMDD-HHMMSS-<ação>.log` linha a linha (rotação: últimos 20 `tempo-*.log`; os
  `erro-*.log` não são tocados). Etapas (INÍCIO/FIM + duração, contagem de objetos), objeto atual (`rt.item(i, total, rótulo)`,
  só uma atribuição; linha por objeto só no nível 'detalhado'), chamadas COM cronometradas (`with rt.com(...)`; >= 2 s =
  LENTO em qualquer nível), batimento ♥ a cada ~5 s por thread (etapa, objeto e há quanto tempo), resumo com as 5 etapas mais
  lentas. Pontos instrumentados: `servico.rodar/acabamento`, `corel.aplicar/copiar_para_pagina_nova`,
  `corel_acabamento._organizar/_uma_pilha/adesivo_para_svg/powerclips_em_bitmap/preparar_svg`, `corel_catalogo.preparar/
  exportar_svg`. Tela: aba LOG (web; `#cartao-log`, eventos `log`/`log_inicio`, `Controlador.log_estado/log_nivel/log_copiar/
  log_abrir_pasta`); a Tk só grava o arquivo. Nível padrão 'detalhado' (checkbox `ck-log-detalhado`). Teste:
  `/root/co/testes/pathdraw/teste_log_tempo.py`.
- Logs do programa: `Controlador._registrar_acao` (pathdraw_app.py) grava `logs/erro-*.log` (ação, relatório,
  versão do Corel; exceção via `gravar_excecao`) quando encaixar/simular/ADESIVOS/SVG têm ERRO, aviso ou
  exceção (sem erro só com o arquivo `logs/registrar-tudo` ou `PATHDRAW_REGISTRAR_TUDO=1`) e chama
  `registro_erros.enviar_em_segundo_plano` (thread, trava única, mesma `enviar_logs` do launcher, sem login);
  teste `teste_logs_programa.py`.
- Envio dos `tempo-*.log`: `Controlador._em_segundo_plano` chama `enviar_fundo` logo após `rt.fim()` (mesmo mecanismo
  dos `erro-*.log`: `registro_erros.enviar_logs` para a branch `logs`, sem login, em thread, sem travar sem internet;
  pendentes vão na próxima vez). `logs_locais/logs_pendentes` incluem `tempo-*.log`, mas só os prontos (com RESUMO, ou
  parados há >= 10 min). Higienização própria `higienizar_tempo`: COM/LENTO só com rótulos conhecidos + números (o resto
  vira `<OBJ>`), BATIMENTO só com a etapa, EXCEÇÃO só o tipo, aspas viram `<TXT>`, linhas fora do formato caem.
- Barra de progresso de ADESIVOS e SVG (`progresso_etapas.py`, Python puro): `registro_tempo.REGISTRO.observador`
  (evento 'inicio'/'fim' de etapa e 'item' i/n; funciona mesmo sem log ativo) alimenta um `Andamento` com PESOS por
  etapa folha (planos `PLANO_*`, escolhidos por `plano(funcao, adesivo_no_svg, criar_base)`); texto da etapa + "(i/n)";
  nunca diminui, teto 99% até `concluir()` (100% só com ok); etapas embrulho (`GRUPOS`) dão as filhas puladas como feitas.
  Ligado/desligado (finally) em `servico.acabamento` (a lógica antiga está em `_acabamento`). Limite de eventos: o
  `Controlador._progresso` (1% ou troca de etapa). Telas: web `mostrarAcabamento`/`ocupadoCorel(false)` e Tk
  `tratar('acabamento'/'erro')` fecham a barra (100% se ok, zero/some se erro). Exportar SVG (catálogo) não usa essa barra.
  Nome de etapa nova no log = incluir no plano (senão não pesa). Teste: `teste_progresso_adesivo_svg.py`.
- `ferramentas/balanco_tempo.py` (Python puro): `--logs <pasta> --desde AAAA-MM-DD --ate AAAA-MM-DD --saida <.md>`;
  lê `tempo-*.log` (programa, branch logs ou resumidos), gera balanço por ação (encaixe/adesivos/svg), ranking de etapas,
  COM mais lentas, LENTO, tempo por objeto, tendência vs. período anterior de mesmo tamanho e 3 sugestões; execução sem
  RESUMO = 'interrompida' com a última etapa vista. Teste: `/root/co/testes/pathdraw/teste_balanco_tempo.py`.
- Testes: `/root/co/testes/trace-draw/` (`teste_launcher_web.py`, `teste_reinicio_launcher.py`,
  `teste_abrir_programa.py`, `teste_atualizacao_logs.py`, `teste_launcher.py`, `teste_tk.py`,
  `checar_instalador.py`; `teste_acabamento.py` + `corel_falso_acabamento.py`,
  `teste_quantidade_todas.py`, `medir_launcher.py`, ...).
