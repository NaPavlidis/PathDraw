/* Trace-Draw — a janela do programa (aberta pelo launcher).
   Os botões chamam a Api do app_web.py (window.pywebview.api.<método>) pela função
   chamar('<método>', ...argumentos). As tarefas demoradas rodam no Python em threads; o que
   acontece chega por window.traceDraw.evento({...}) (evaluate_js).
   A pré-visualização é desenhada aqui, em SVG, com os dados de servico.previa (mm, origem no
   canto superior esquerdo da chapa, y para baixo). */
(function () {
  'use strict';

  var $ = function (id) { return document.getElementById(id); };
  var inicio = null;
  var fila = [];                    // avisos esperando a vez (um modal por vez)
  var estado = {
    tamanhos: [], selecionado: 'pagina', corel: null, ocupadoCorel: false,
    cores: ['#93CCFF', '#34D399', '#FFB875', '#ABCAE9', '#C9B6FF', '#FDE68A'],
    pecas: [],            // a lista lida do Corel (servico.ler_lista)
    quantidades: {},      // chave da peça -> texto digitado ou 'encher'
    agrupado: false       // peças iguais agrupadas numa linha só (com quantidade)
  };
  var SVGNS = 'http://www.w3.org/2000/svg';
  var TEXTO_CONFERINDO = 'Conferindo o CorelDRAW...';

  // ------------------------------------------------------------------ ponte com o Python
  function api() { return window.pywebview && window.pywebview.api; }

  function textoErro(erro) {
    if (!erro) return '';
    if (typeof erro === 'string') return erro;
    return erro.message || String(erro);
  }

  function registrarErro(resumo, erro) {
    try {
      var ponte = api();
      if (ponte && ponte.registrar_erro) {
        var p = ponte.registrar_erro(resumo + ': ' + textoErro(erro), (erro && erro.stack) || '');
        if (p && p.catch) p.catch(function () {});
      }
    } catch (e) { /* sem ponte: nada a fazer */ }
  }

  function chamar(metodo) {
    var args = Array.prototype.slice.call(arguments, 1);
    var ponte = api();
    if (!ponte || typeof ponte[metodo] !== 'function') {
      return Promise.reject(new Error('a ponte com o Python não tem o método ' + metodo));
    }
    return ponte[metodo].apply(ponte, args).catch(function (erro) {
      registrarErro('erro ao chamar ' + metodo, erro);
      mensagem('Erro ao chamar ' + metodo + ': ' + textoErro(erro));
      return new Promise(function () {});
    });
  }

  window.addEventListener('error', function (ev) { registrarErro('erro de JavaScript', ev.error || ev.message); });
  window.addEventListener('unhandledrejection', function (ev) { registrarErro('promessa sem tratamento', ev.reason); });

  // ------------------------------------------------------------------ utilidades
  function fmt(v) {          // 600 -> "600"; 2.5 -> "2,5" (como o configuracao.formatar_mm)
    var n = Math.round(Number(v) * 100) / 100;
    return String(n).replace('.', ',');
  }
  function pct(v) { return String(Math.round(Number(v) * 10) / 10).replace('.', ',') + '%'; }
  function el(tag, classe, texto) {
    var e = document.createElement(tag);
    if (classe) e.className = classe;
    if (texto !== undefined && texto !== null) e.textContent = texto;
    return e;
  }
  function svgEl(tag, attrs) {
    var e = document.createElementNS(SVGNS, tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    return e;
  }
  function icone(nome, classe) {
    var s = svgEl('svg', { 'class': 'ic' + (classe ? ' ' + classe : ''), 'aria-hidden': 'true' });
    s.appendChild(svgEl('use', { href: '#' + nome }));
    return s;
  }
  function adiar(funcao, ms) {
    var t = null;
    return function () {
      var args = arguments;
      clearTimeout(t);
      t = setTimeout(function () { funcao.apply(null, args); }, ms);
    };
  }

  // ------------------------------------------------------------------ modal (confirmação e erro)
  function modal(titulo, texto, tipo, aoSim) {
    fila.push({ titulo: titulo, texto: texto, tipo: tipo || 'aviso', aoSim: aoSim || null });
    if (fila.length === 1) abrirModal();
  }
  function abrirModal() {
    var a = fila[0];
    if (!a) return;
    var caixa = document.querySelector('.modal');
    caixa.classList.remove('tipo-aviso', 'tipo-erro');
    caixa.classList.add('tipo-' + a.tipo);
    var ic = $('aviso-icone');
    ic.querySelector('use').setAttribute('href', a.tipo === 'erro' ? '#i-erro' : '#i-aviso');
    ic.setAttribute('class', 'ic ic-titulo ' + (a.tipo === 'erro' ? 'erro' : 'aviso'));
    $('aviso-titulo').textContent = a.titulo;
    $('aviso-mensagem').textContent = a.texto;
    $('btn-aviso-nao').hidden = !a.aoSim;
    $('btn-aviso-ok').textContent = a.aoSim ? 'Sim' : 'OK';
    $('janela-aviso').hidden = false;
    $('btn-aviso-ok').focus();
  }
  function fecharModal(sim) {
    var a = fila.shift();
    $('janela-aviso').hidden = true;
    if (a && sim && a.aoSim) a.aoSim();
    if (fila.length) abrirModal();
  }

  // ------------------------------------------------------------------ detalhes (mensagens)
  function ocultarDetalhes() { $('bloco-detalhes').hidden = true; }
  function mensagem(texto) {
    var pre = $('txt-mensagens');
    pre.textContent += String(texto).replace(/\s+$/, '') + '\n';
    pre.hidden = false;
    $('bloco-detalhes').hidden = false;
    pre.scrollTop = pre.scrollHeight;
  }

  // ------------------------------------------------------------------ CorelDRAW
  function mostrarCorel(e) {
    estado.corel = e;
    var luz = $('luz-corel');
    luz.className = 'luz ' + (e.ok ? (e.selecionadas ? 'ok' : 'aviso') : 'aviso');
    var versao = e.versao_nome ? ' · ' + e.versao_nome : '';
    $('st-corel').textContent = e.ok ? ('Conectado' + versao + '. ' + e.mensagem) : e.mensagem;
    $('st-corel').className = 'body-sm ' + (e.ok && e.selecionadas ? 'sucesso' : (e.ok ? 'suave' : 'aviso'));
    var partes = [];
    if (e.nome_documento) partes.push(e.nome_documento);
    if (e.pagina) partes.push('página ' + fmt(e.pagina[0]) + ' × ' + fmt(e.pagina[1]) + ' mm');
    if (e.ok) partes.push(e.na_pagina + ' forma(s) na página');
    $('st-corel-doc').textContent = partes.join(' · ');
    var diag = e.diagnostico || '';
    $('bloco-diagnostico').hidden = !diag;
    $('txt-diagnostico').textContent = diag;
    if (!diag) { $('txt-diagnostico').hidden = true; aviso('st-diagnostico', '', ''); }
  }

  function copiarDiagnostico() {
    chamar('copiar_diagnostico').then(function (r) {
      aviso('st-diagnostico', r.mensagem, r.ok ? 'ok' : 'aviso');
      if (!r.ok) $('txt-diagnostico').hidden = false;   // para copiar à mão
    });
  }
  function verDiagnostico() {
    var pre = $('txt-diagnostico');
    pre.hidden = !pre.hidden;
    $('btn-ver-diagnostico').textContent = pre.hidden ? 'Ver detalhes' : 'Esconder detalhes';
  }

  // ------------------------------------------------------------------ tamanhos
  function itemTamanho(id) {
    for (var i = 0; i < estado.tamanhos.length; i++) if (estado.tamanhos[i].id === id) return estado.tamanhos[i];
    return null;
  }

  function desenharTamanhos() {
    var lista = $('lista-tamanhos');
    lista.textContent = '';
    estado.tamanhos.forEach(function (t, i) {
      var b = el('button', 'tamanho ' + t.tipo + (t.id === estado.selecionado ? ' selecionado' : ''));
      b.type = 'button';
      b.setAttribute('role', 'option');
      b.setAttribute('aria-selected', t.id === estado.selecionado ? 'true' : 'false');
      b.dataset.id = t.id;
      b.title = t.nome + ' — ' + t.medidas + (t.tipo === 'personalizado' ? ' (salvo por você)' : '');
      b.style.animationDelay = Math.min(i * 15, 300) + 'ms';
      b.appendChild(el('span', 't-nome', t.nome));
      b.appendChild(el('span', 't-medidas', t.medidas));
      if (t.tipo === 'pagina' && !t.largura) b.classList.add('desligado');
      b.addEventListener('click', function () { escolherTamanho(t.id); });
      if (t.tipo === 'personalizado') {
        var x = el('span', 'remover');
        x.setAttribute('role', 'button');
        x.setAttribute('tabindex', '0');
        x.setAttribute('aria-label', 'Remover ' + t.nome);
        x.title = 'Remover da lista';
        x.appendChild(icone('i-x'));
        var remover = function (ev) { ev.stopPropagation(); ev.preventDefault(); pedirRemover(t); };
        x.addEventListener('click', remover);
        x.addEventListener('keydown', function (ev) { if (ev.key === 'Enter' || ev.key === ' ') remover(ev); });
        b.appendChild(x);
      }
      lista.appendChild(b);
    });
  }

  function marcarSelecionado() {
    Array.prototype.forEach.call(document.querySelectorAll('.tamanho'), function (b) {
      var sel = b.dataset.id === estado.selecionado;
      b.classList.toggle('selecionado', sel);
      b.setAttribute('aria-selected', sel ? 'true' : 'false');
    });
  }

  function aviso(id, texto, tipo) {
    var e = $(id);
    e.textContent = texto || '';
    e.classList.remove('suave', 'sucesso', 'aviso');
    e.classList.add(tipo === 'ok' ? 'sucesso' : (tipo === 'aviso' ? 'aviso' : 'suave'));
  }

  function escolherTamanho(id) {
    var t = itemTamanho(id);
    if (!t) return;
    estado.selecionado = id;
    if (t.largura) {
      $('in-largura').value = fmt(t.largura);
      $('in-altura').value = fmt(t.altura);
    }
    $('in-largura').classList.remove('invalido');
    $('in-altura').classList.remove('invalido');
    aviso('st-tamanho', t.tipo === 'pagina'
      ? (t.largura ? 'A chapa é a página atual do CorelDRAW (' + t.medidas + ' mm).' : 'A chapa é a página atual do CorelDRAW.')
      : t.nome + ': ' + t.medidas + ' mm.', '');
    marcarSelecionado();
    guardar();
  }

  var validarDigitado = adiar(function () {
    chamar('validar_tamanho', $('in-largura').value, $('in-altura').value).then(function (r) {
      $('in-largura').classList.toggle('invalido', !r.ok && /Largura|lado/.test(r.mensagem));
      $('in-altura').classList.toggle('invalido', !r.ok && /Altura|lado/.test(r.mensagem));
      aviso('st-tamanho', r.ok ? 'Tamanho digitado: ' + r.texto + ' mm.' : r.mensagem, r.ok ? '' : 'aviso');
    });
  }, 250);

  function digitouTamanho() {
    estado.selecionado = 'digitado';
    marcarSelecionado();
    validarDigitado();
    guardar();
  }

  function salvarTamanho() {
    chamar('salvar_tamanho', $('in-nome').value, $('in-largura').value, $('in-altura').value).then(function (r) {
      aviso('st-tamanho', r.mensagem, r.ok ? 'ok' : 'aviso');
      if (r.tamanhos) {
        estado.tamanhos = r.tamanhos;
        estado.selecionado = r.selecionado;
        $('in-nome').value = '';
        desenharTamanhos();
      }
    });
  }

  function pedirRemover(t) {
    modal('Remover tamanho', 'Tirar "' + t.nome + '" (' + t.medidas + ' mm) da lista?', 'aviso', function () {
      chamar('remover_tamanho', t.id).then(function (r) {
        aviso('st-tamanho', r.mensagem, r.ok ? 'ok' : 'aviso');
        if (r.tamanhos) {
          estado.tamanhos = r.tamanhos;
          if (estado.selecionado === t.id) estado.selecionado = r.selecionado;
          desenharTamanhos();
        }
      });
    });
  }

  // ------------------------------------------------------------------ opções
  function segmento(grupo) {
    var b = document.querySelector('.segmento.ativo[data-grupo="' + grupo + '"]');
    return !!(b && b.dataset.valor === '1');
  }
  function definirSegmento(grupo, valor) {
    Array.prototype.forEach.call(document.querySelectorAll('.segmento[data-grupo="' + grupo + '"]'), function (b) {
      var ativo = (b.dataset.valor === '1') === !!valor;
      b.classList.toggle('ativo', ativo);
      b.setAttribute('aria-checked', ativo ? 'true' : 'false');
    });
  }
  // segmentos com valor em texto (data-texto="1"): modo e precisão
  function escolha(grupo, padrao) {
    var b = document.querySelector('.segmento.ativo[data-grupo="' + grupo + '"]');
    return b ? b.dataset.valor : padrao;
  }
  function definirEscolha(grupo, valor) {
    Array.prototype.forEach.call(document.querySelectorAll('.segmento[data-grupo="' + grupo + '"]'), function (b) {
      var ativo = b.dataset.valor === valor;
      b.classList.toggle('ativo', ativo);
      b.setAttribute('aria-checked', ativo ? 'true' : 'false');
    });
    if (grupo === 'modo') $('bloco-precisao').hidden = valor !== 'contorno';
  }

  function opcoes() {
    return {
      tamanho: estado.selecionado,
      largura: $('in-largura').value, altura: $('in-altura').value,
      espaco: $('in-espaco').value, margem: $('in-margem').value,
      rotacao: $('ck-rotacao').checked,
      pagina_inteira: segmento('pagina_inteira'),
      mesma_pagina: segmento('mesma_pagina'),
      ajustar_pagina: $('ck-ajustar').checked,
      modo: escolha('modo', 'contorno'),
      precisao: escolha('precisao', 'equilibrado'),
      limite_tempo: $('in-limite-tempo').value,
      separar_grupos: $('ck-separar-grupos').checked,
      separar_paginas: $('ck-separar-paginas').checked,
      max_chapas: $('in-max-chapas').value,
      agrupar_iguais: estado.agrupado,
      quantidades: quantidadesAtuais()
    };
  }

  // ------------------------------------------------------------------ peças e quantidades
  function quantidadesAtuais() {
    var q = {};
    estado.pecas.forEach(function (p) {
      var v = estado.quantidades[p.chave];
      if (v !== undefined && v !== null && String(v).replace(/\s+/g, '') !== '') q[p.chave] = v;
    });
    return q;
  }

  function lerPecas(reler) {
    aviso('st-pecas', '', '');
    var op = opcoes();
    op.reler = reler !== false;     // o botão relê tudo do Corel; "Agrupar" usa o que já foi lido
    chamar('ler_pecas', op).then(function (r) {
      if (r.ok) return;
      if (r.ocupado) aviso('st-pecas', 'Aguarde: o Trace-Draw ainda está terminando a tarefa anterior.', 'aviso');
      else if (r.mensagem) aviso('st-pecas', r.mensagem, 'aviso');
    });
  }

  function mostrarPecas(d) {
    var bloco = $('bloco-progresso');
    $('btn-cancelar').hidden = true;
    bloco.hidden = true;
    if (!d.ok) {
      aviso('st-pecas', d.mensagem || 'Não deu para ler as peças.', 'aviso');
      (d.avisos || []).forEach(function (a) { mensagem(a); });
      return;
    }
    var mudouGrupo = estado.agrupado !== !!d.agrupado;
    estado.agrupado = !!d.agrupado;
    var antes = estado.quantidades;
    estado.quantidades = {};
    estado.pecas = d.pecas || [];
    estado.pecas.forEach(function (p) {
      // o que o usuário já digitou vale, a não ser que as iguais tenham sido (des)agrupadas agora
      var v = (!mudouGrupo && antes[p.chave] !== undefined) ? antes[p.chave] : p.quantidade;
      estado.quantidades[p.chave] = (v === 'encher') ? 'encher' : String(v);
    });
    aviso('st-pecas', d.mensagem, 'ok');
    (d.avisos || []).forEach(function (a) { mensagem(a); });
    var iguais = $('bloco-iguais');
    if (d.grupos_iguais && !d.agrupado) {
      $('txt-iguais').textContent = 'Há ' + d.grupos_iguais + ' grupo(s) de peças iguais (' + d.iguais_total +
        ' formas). Agrupando, cada grupo vira uma peça com quantidade.';
      $('btn-agrupar').textContent = 'Agrupar as iguais';
      iguais.hidden = false;
    } else if (d.agrupado) {
      $('txt-iguais').textContent = 'Peças iguais agrupadas: a quantidade de cada linha começa com as formas que já existem.';
      $('btn-agrupar').textContent = 'Separar de novo';
      iguais.hidden = false;
    } else {
      iguais.hidden = true;
    }
    desenharPecas();
  }

  function miniatura(p) {
    var lado = Math.max(p.largura, p.altura, 0.01);
    var folga = lado * 0.06;
    var s = svgEl('svg', {
      'class': 'peca-miniatura', viewBox: (-folga) + ' ' + (-folga) + ' ' + (p.largura + 2 * folga) + ' ' + (p.altura + 2 * folga),
      preserveAspectRatio: 'xMidYMid meet', 'aria-hidden': 'true'
    });
    if (p.d) {
      var fechado = /Z/.test(p.d);
      s.appendChild(svgEl('path', { d: p.d, 'class': fechado ? '' : 'linha' }));
    }
    return s;
  }

  function textoTotal() {
    var total = 0, encher = 0, distintas = 0;
    estado.pecas.forEach(function (p) {
      var v = estado.quantidades[p.chave];
      if (v === 'encher') { encher += 1; distintas += 1; return; }
      var n = parseInt(v, 10);
      if (!isNaN(n) && n > 0) { total += n; distintas += 1; }
    });
    var t = total + ' peça(s) no encaixe (' + distintas + ' distinta(s))';
    if (encher) t += ' + ' + encher + ' em "encher a chapa"';
    return t;
  }

  function atualizarTotal() {
    var p = $('st-pecas-total');
    p.hidden = !estado.pecas.length;
    p.textContent = estado.pecas.length ? textoTotal() : '';
  }

  function desenharPecas() {
    var lista = $('lista-pecas');
    lista.textContent = '';
    estado.pecas.forEach(function (p, i) {
      var linha = el('div', 'peca-linha');
      linha.style.animationDelay = Math.min(i * 15, 300) + 'ms';
      linha.appendChild(miniatura(p));
      var info = el('div', 'peca-info');
      var nome = el('span', 'p-nome', p.nome);
      nome.title = p.nome;
      info.appendChild(nome);
      var medidas = el('span', 'p-medidas', fmt(p.largura) + ' × ' + fmt(p.altura) + ' mm');
      if (p.iguais > 1) {
        medidas.appendChild(document.createTextNode(' · '));
        medidas.appendChild(el('span', 'p-iguais', p.iguais + ' iguais na seleção'));
      }
      info.appendChild(medidas);
      linha.appendChild(info);
      var campo = el('input', 'campo campo-num campo-qtd');
      campo.setAttribute('inputmode', 'numeric');
      campo.setAttribute('aria-label', 'Quantidade de ' + p.nome);
      campo.title = 'Quantas desta peça (a original conta como uma; 0 = fica de fora)';
      var encher = el('button', 'botao botao-secundario botao-mini botao-encher', 'Encher');
      encher.type = 'button';
      encher.title = 'Encher a chapa: o máximo que couber desta peça (nas sobras das chapas)';
      var mostrar = function () {
        var v = estado.quantidades[p.chave];
        var cheio = v === 'encher';
        encher.classList.toggle('ativo', cheio);
        encher.setAttribute('aria-pressed', cheio ? 'true' : 'false');
        campo.disabled = cheio;
        campo.value = cheio ? 'máx.' : v;
        var n = parseInt(v, 10);
        campo.classList.toggle('invalido', !cheio && !/^\s*\d+\s*$/.test(String(v)));
        linha.classList.toggle('zero', !cheio && n === 0);
        atualizarTotal();
      };
      campo.addEventListener('input', function () { estado.quantidades[p.chave] = campo.value; mostrar(); });
      encher.addEventListener('click', function (ev) {
        ev.preventDefault();
        var cheio = estado.quantidades[p.chave] === 'encher';
        estado.quantidades[p.chave] = cheio ? String(p.iguais > 1 && estado.agrupado ? p.iguais : 1) : 'encher';
        mostrar();
      });
      linha.appendChild(campo);
      linha.appendChild(encher);
      lista.appendChild(linha);
      mostrar();
    });
    atualizarTotal();
  }

  function alternarAgrupar() {
    estado.agrupado = !estado.agrupado;
    guardar();
    lerPecas(false);     // a geometria já está no cache: é rápido
  }

  function carregarOpcoes(op) {
    $('in-largura').value = op.largura;
    $('in-altura').value = op.altura;
    $('in-espaco').value = op.espaco;
    $('in-margem').value = op.margem;
    $('ck-rotacao').checked = !!op.rotacao;
    $('ck-ajustar').checked = !!op.ajustar_pagina;
    $('ck-separar-grupos').checked = !!op.separar_grupos;
    $('ck-separar-paginas').checked = !!op.separar_paginas;
    $('in-max-chapas').value = op.max_chapas || '';
    estado.agrupado = !!op.agrupar_iguais;
    $('in-limite-tempo').value = op.limite_tempo || '60';
    definirSegmento('pagina_inteira', op.pagina_inteira);
    definirSegmento('mesma_pagina', op.mesma_pagina);
    definirEscolha('modo', op.modo || 'contorno');
    definirEscolha('precisao', op.precisao || 'equilibrado');
  }

  var guardar = adiar(function () { chamar('guardar_opcoes', opcoes()); }, 400);

  // ------------------------------------------------------------------ simular / encaixar
  function rodar(metodo) {
    aviso('st-acao', '', '');
    chamar(metodo, opcoes()).then(function (r) {
      if (r.ok) return;
      if (r.ocupado) aviso('st-acao', 'Aguarde: o Trace-Draw ainda está terminando a tarefa anterior.', 'aviso');
      else if (r.mensagem) aviso('st-acao', r.mensagem, 'aviso');
    });
  }

  function ocupadoCorel(ativo, texto) {
    estado.ocupadoCorel = !!ativo;
    ['btn-simular', 'btn-encaixar', 'btn-corel', 'btn-ler-pecas', 'btn-agrupar'].forEach(function (id) { $(id).disabled = !!ativo; });
    if (!ativo) { $('btn-cancelar').hidden = true; return; }
    if (texto === TEXTO_CONFERINDO) {
      $('luz-corel').className = 'luz procurando';
      return;
    }
    var bloco = $('bloco-progresso');
    bloco.classList.remove('pronto');
    bloco.hidden = false;
    $('barra-progresso').style.width = '0%';
    $('txt-progresso').textContent = texto || 'Trabalhando...';
    aviso('st-acao', '', '');
  }

  function progresso(fracao, texto, cancelavel) {
    $('bloco-progresso').hidden = false;
    $('barra-progresso').style.width = Math.round(Math.max(0, Math.min(1, fracao)) * 1000) / 10 + '%';
    $('txt-progresso').textContent = texto || '';
    $('btn-cancelar').hidden = !(cancelavel && estado.ocupadoCorel);
  }

  function nota(tipo, nomeIcone, texto) {
    var n = el('div', 'nota nota-' + tipo);
    n.appendChild(icone(nomeIcone));
    n.appendChild(el('span', '', texto));
    return n;
  }

  function mostrarResultado(d) {
    var bloco = $('bloco-progresso');
    $('btn-cancelar').hidden = true;
    if (d.ok) { bloco.classList.add('pronto'); $('barra-progresso').style.width = '100%'; }
    else bloco.hidden = true;
    aviso('st-acao', d.mensagem, d.ok ? 'ok' : 'aviso');
    if (d.cancelado) return;          // cancelado: a prévia anterior continua na tela
    var resumo = $('resumo');
    resumo.textContent = '';
    var r = d.resumo;
    if (r) {
      var numeros = el('div', 'numeros');
      [[r.n_chapas, r.n_chapas === 1 ? 'chapa' : 'chapas', false],
       [pct(r.aproveitamento), r.base_aproveitamento === 'caixas' ? 'aproveitamento (pelas caixas)' : 'aproveitamento real', true],
       [r.n_pecas, 'peça(s) encaixada(s)', false]].forEach(function (n) {
        var c = el('div', 'numero' + (n[2] ? ' destaque' : ''));
        c.appendChild(el('b', '', String(n[0])));
        c.appendChild(el('span', '', n[1]));
        numeros.appendChild(c);
      });
      resumo.appendChild(numeros);
      resumo.appendChild(el('p', 'mono-sm suave', (r.modo === 'contorno'
        ? 'Encaixe pelo contorno real' : 'Encaixe por retângulo') +
        (r.segundos ? ' · calculado em ' + String(r.segundos).replace('.', ',') + ' s' : '')));
      if (r.quantidades && r.pecas && r.pecas.length) {
        var porPeca = r.pecas.filter(function (p) { return p.encher || p.pedidas; }).map(function (p) {
          return p.nome + ': ' + (p.encher ? 'encher → ' + p.colocadas : p.colocadas + ' de ' + p.pedidas);
        });
        if (porPeca.length) resumo.appendChild(el('p', 'mono-sm suave', porPeca.join(' · ')));
      }
      var lista = el('div', 'chapas-lista');
      r.chapas.forEach(function (ch, i) {
        var linha = el('div', 'chapa-linha');
        var nomeChapa = el('span', 'suave', ch.nome || ('Chapa ' + ch.numero));
        nomeChapa.title = nomeChapa.textContent;
        linha.appendChild(nomeChapa);
        var trilho = el('div', 'mini-trilho');
        var barra = el('div', 'mini-barra');
        barra.style.width = Math.max(0, Math.min(100, ch.aproveitamento)) + '%';
        barra.style.animationDelay = Math.min(i * 60, 600) + 'ms';
        trilho.appendChild(barra);
        linha.appendChild(trilho);
        linha.appendChild(el('span', 'pct', pct(ch.aproveitamento)));
        linha.title = ch.pecas + ' peça(s)';
        lista.appendChild(linha);
      });
      resumo.appendChild(lista);
      if (r.quantidades && r.faltaram) {
        var faltas = r.pecas.filter(function (p) { return p.faltaram; }).map(function (p) {
          return p.nome + ': faltaram ' + p.faltaram + ' de ' + p.pedidas;
        });
        resumo.appendChild(nota('aviso', 'i-aviso', r.faltaram + ' das peças pedidas não couberam (' + faltas.join('; ') +
          '). As originais que não couberam ficam onde estão; as cópias que não couberam não são criadas.'));
      } else if (r.nao_couberam) {
        resumo.appendChild(nota('aviso', 'i-aviso', r.nao_couberam + ' peça(s) maiores que a chapa não couberam e ficaram onde estavam.'));
      }
    }
    (d.avisos || []).forEach(function (a) { resumo.appendChild(nota('aviso', 'i-aviso', a)); });
    if (d.ok && !d.simulado) {
      resumo.appendChild(nota('ok', 'i-desfazer', (inicio && inicio.msg_desfazer) || 'Para desfazer, aperte Ctrl+Z uma vez no CorelDRAW.'));
    } else if (d.ok && d.simulado) {
      resumo.appendChild(nota('info', 'i-olho', 'Simulação: nada foi movido. Clique em ENCAIXAR para aplicar.'));
    }
    resumo.hidden = !resumo.childNodes.length;
    desenharPrevia(d.previa);
  }

  // Pré-visualização: uma figura (SVG) por chapa. viewBox em mm: o navegador escala.
  function desenharPrevia(p) {
    var area = $('previa');
    area.textContent = '';
    if (!p || !p.chapas || !p.chapas.length) return;
    var W = p.largura, H = p.altura;
    var raio = Math.min(W, H) * 0.012;
    // a cor vem da peça (as cópias têm a cor da original), na ordem em que as peças aparecem
    var corDe = {}, nCores = 0;
    p.chapas.forEach(function (ch) {
      ch.pecas.forEach(function (pc) { if (!(String(pc.id) in corDe)) corDe[String(pc.id)] = nCores++; });
    });
    p.chapas.forEach(function (ch, k) {
      var fig = el('figure', 'folha');
      fig.style.animationDelay = Math.min(k * 50, 400) + 'ms';
      var s = svgEl('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': 'Chapa ' + ch.numero });
      s.appendChild(svgEl('rect', { 'class': 'fundo-chapa', x: 0, y: 0, width: W, height: H, rx: raio }));
      if (p.margem > 0) {
        s.appendChild(svgEl('rect', { 'class': 'margem', x: p.margem, y: p.margem, width: Math.max(0, W - 2 * p.margem), height: Math.max(0, H - 2 * p.margem) }));
      }
      ch.pecas.forEach(function (pc, i) {
        var cor = estado.cores[corDe[String(pc.id)] % estado.cores.length];
        var r = pc.d
          ? svgEl('path', { 'class': 'peca', d: pc.d, fill: cor })        // contorno real (com furos)
          : svgEl('rect', {
            'class': 'peca', x: pc.x, y: pc.y, width: Math.max(pc.w, 0.01), height: Math.max(pc.h, 0.01),
            rx: Math.min(pc.w, pc.h) * 0.06, fill: cor
          });
        r.style.animationDelay = Math.min(i * 12, 700) + 'ms';
        var titulo = svgEl('title');
        var giro = pc.angulo ? ' (girada ' + fmt(pc.angulo) + '°)' : (pc.girada ? ' (girada 90°)' : '');
        titulo.textContent = (pc.nome || ('Peça ' + (Number(pc.id) + 1))) + (pc.copia ? ' (cópia ' + pc.copia + ')' : '') +
          ': ' + fmt(pc.w) + ' × ' + fmt(pc.h) + ' mm' + giro;
        r.appendChild(titulo);
        s.appendChild(r);
      });
      var leg = el('figcaption');
      leg.appendChild(el('span', '', (ch.nome || ('Chapa ' + ch.numero)) + ' · ' + ch.pecas.length + ' peça(s)'));
      leg.appendChild(el('span', 'destaque', pct(ch.aproveitamento)));
      fig.appendChild(s);
      fig.appendChild(leg);
      area.appendChild(fig);
    });
  }

  // ------------------------------------------------------------------ eventos do Python
  window.traceDraw = {
    evento: function (d) {
      try {
        if (d.tipo === 'versao') $('txt-versao').textContent = d.texto;
        else if (d.tipo === 'mensagem') mensagem(d.texto);
        else if (d.tipo === 'ocupado') {
          if (d.faixa === 'corel') ocupadoCorel(d.ativo, d.texto);
        } else if (d.tipo === 'corel') {
          mostrarCorel(d.estado);
          estado.tamanhos = d.tamanhos;
          if (estado.selecionado !== 'digitado' && !itemTamanho(estado.selecionado)) estado.selecionado = d.selecionado;
          desenharTamanhos();
        } else if (d.tipo === 'progresso') progresso(d.fracao, d.texto, d.cancelavel);
        else if (d.tipo === 'pecas') mostrarPecas(d);
        else if (d.tipo === 'resultado') mostrarResultado(d);
        else if (d.tipo === 'erro') modal(d.titulo, d.mensagem, 'erro');
        else if (d.tipo === 'aviso') modal(d.titulo, d.mensagem, 'aviso');
      } catch (e) {
        registrarErro('erro ao mostrar evento', e);
      }
      return true;
    }
  };

  function ligar(id, funcao) {
    $(id).addEventListener('click', function (ev) { ev.preventDefault(); funcao(); });
  }

  function iniciar() {
    if (inicio) return;
    inicio = {};
    chamar('estado_inicial').then(function (e) {
      inicio = e;
      document.title = e.nome_app;
      if (e.icone) { $('logo').src = e.icone; $('logo').hidden = false; }
      if (e.cores_pecas && e.cores_pecas.length) estado.cores = e.cores_pecas;
      estado.tamanhos = e.tamanhos;
      estado.selecionado = e.selecionado;
      carregarOpcoes(e.opcoes);
      desenharTamanhos();
      if (estado.selecionado !== 'digitado') {
        var t = itemTamanho(estado.selecionado);
        if (t && t.largura) { $('in-largura').value = fmt(t.largura); $('in-altura').value = fmt(t.altura); }
      }
      if (e.aviso_config) mensagem(e.aviso_config);
      if (e.avisos_launcher) mensagem(e.avisos_launcher);
      chamar('verificar_tudo');
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    ligar('btn-corel', function () { chamar('atualizar_corel'); });
    ligar('btn-ler-pecas', function () { lerPecas(true); });
    ligar('btn-agrupar', alternarAgrupar);
    ligar('btn-salvar-tamanho', salvarTamanho);
    ligar('btn-simular', function () { rodar('simular'); });
    ligar('btn-encaixar', function () { rodar('encaixar'); });
    ligar('btn-cancelar', function () { $('btn-cancelar').hidden = true; chamar('cancelar'); });
    ligar('btn-copiar-diagnostico', copiarDiagnostico);
    ligar('btn-ver-diagnostico', verDiagnostico);
    ligar('btn-pasta-logs', function () { chamar('abrir_pasta_logs'); });
    ligar('btn-ocultar-detalhes', ocultarDetalhes);
    ligar('btn-aviso-ok', function () { fecharModal(true); });
    ligar('btn-aviso-nao', function () { fecharModal(false); });
    ['in-largura', 'in-altura'].forEach(function (id) { $(id).addEventListener('input', digitouTamanho); });
    ['in-espaco', 'in-margem', 'in-limite-tempo', 'in-max-chapas'].forEach(function (id) { $(id).addEventListener('input', guardar); });
    ['ck-rotacao', 'ck-ajustar', 'ck-separar-grupos', 'ck-separar-paginas'].forEach(function (id) { $(id).addEventListener('change', guardar); });
    $('in-nome').addEventListener('keydown', function (ev) { if (ev.key === 'Enter') { ev.preventDefault(); salvarTamanho(); } });
    Array.prototype.forEach.call(document.querySelectorAll('.segmento'), function (b) {
      b.addEventListener('click', function () {
        if (b.dataset.texto) definirEscolha(b.dataset.grupo, b.dataset.valor);
        else definirSegmento(b.dataset.grupo, b.dataset.valor === '1');
        guardar();
      });
    });
    document.addEventListener('keydown', function (ev) {
      if ($('janela-aviso').hidden) return;
      if (ev.key === 'Escape') fecharModal(false);
      else if (ev.key === 'Enter') { ev.preventDefault(); fecharModal(true); }
    });
    var ponte = api();
    if (ponte && typeof ponte.estado_inicial === 'function') iniciar();
  });

  window.addEventListener('pywebviewready', iniciar);
})();
