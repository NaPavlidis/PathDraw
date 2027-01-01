/* PathDraw — a janela do programa (aberta pelo launcher).
   Os botões chamam a Api do app_web.py (window.pywebview.api.<método>) pela função
   chamar('<método>', ...argumentos). As tarefas demoradas rodam no Python em threads; o que
   acontece chega por window.pathDraw.evento({...}) (evaluate_js).
   A pré-visualização é desenhada aqui, em SVG, com os dados de servico.previa (mm, origem no
   canto superior esquerdo da chapa, y para baixo). */
(function () {
  'use strict';

  var $ = function (id) { return document.getElementById(id); };
  var inicio = null;
  var fila = [];                    // avisos esperando a vez (um modal por vez)
  var estado = {
    opcoesTamanho: [],    // as 3 opções: A4, página atual do Corel, Personalizado
    salvos: [],           // os tamanhos salvos pelo usuário (dentro de Personalizado)
    selecionado: 'pagina', corel: null, ocupadoCorel: false,
    predef: { nomes: [], atual: null, alterada: false }, predefIguais: [], nomeAoOk: null,
    gruposCatalogo: {},    // grupos de Enviar ao catálogo que o USUÁRIO abriu (lembrados; abrir sozinho não conta)
    barraRecolhida: false, // barra lateral recolhida (janela larga; lembrado entre as execuções)
    painelAberto: false,   // janela estreita: a barra aberta por cima da pré-visualização
    cores: ['#93CCFF', '#34D399', '#FFB875', '#ABCAE9', '#C9B6FF', '#FDE68A'],
    pecas: [],            // a lista lida do Corel (servico.ler_lista)
    quantidades: {},      // chave da peça -> texto digitado ou 'encher'
    agrupado: false       // peças iguais agrupadas numa linha só (com quantidade)
  };
  var SVGNS = 'http://www.w3.org/2000/svg';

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
      mensagem('Erro interno ao chamar ' + metodo + ': ' + textoErro(erro) +
        '. Tente de novo; se repetir, feche e abra o PathDraw e mande a pasta Logs (botão no rodapé) ao suporte.');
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
  // o indicador de dentro da seção e o da faixa recolhida andam juntos
  function luzCorel(classe) {
    $('luz-corel').className = $('luz-corel-faixa').className = 'luz ' + classe;
  }
  function mostrarCorel(e) {
    estado.corel = e;
    luzCorel(e.ok ? (e.selecionadas ? 'ok' : 'aviso') : 'aviso');
    var versao = e.versao_nome ? ' · ' + e.versao_nome : '';
    $('st-corel').textContent = e.ok ? ('Conectado' + versao + '. ' + e.mensagem) : e.mensagem;
    $('st-corel').className = 'body-sm ' + (e.ok && e.selecionadas ? 'sucesso' : (e.ok ? 'suave' : 'aviso'));
    var partes = [];
    if (e.nome_documento) partes.push(e.nome_documento);
    if (e.pagina) partes.push('página ' + fmt(e.pagina[0]) + ' × ' + fmt(e.pagina[1]) + ' mm');
    if (e.ok) partes.push(e.na_pagina + ' forma(s) na página');
    $('st-corel-doc').textContent = partes.join(' · ');
    // resumo no título (visível com a seção fechada): conectado ou não, com a cor do estado
    var resumo = $('txt-resumo-corel');
    resumo.textContent = e.ok ? (e.selecionadas ? 'conectado · ' + e.selecionadas + ' selec.' : 'conectado') : 'não conectado';
    resumo.className = 'mono-sm secao-resumo ' + (e.ok ? (e.selecionadas ? 'sucesso' : 'suave') : 'aviso');
    resumo.title = $('st-corel').textContent;
    var diag = e.diagnostico || '';
    $('bloco-diagnostico').hidden = !diag;
    $('txt-diagnostico').textContent = diag;
    if (!diag) { $('txt-diagnostico').hidden = true; aviso('st-diagnostico', '', ''); }
  }

  // ------------------------------------------------------------------ programa de desenho (Corel / TraceDraw)
  // As funções que o motor ainda não faz (hoje nenhuma: o TraceDraw faz todas) ficam desligadas com o
  // texto m.em_breve: as seções ficam 'inert' (sem mexer no disabled de cada campo) e os botões
  // ADESIVOS/SVG desligados (travarEmBreve, chamada também ao fim de cada tarefa).
  var SECOES_BREVE = {'cartao-acabamento': 'svg', 'cartao-catalogo': 'catalogo'};
  function emBreve(funcao) {
    var m = estado.motor;
    return !!(m && m.suporta && m.suporta[funcao] === false);
  }
  function travarEmBreve() {
    var m = estado.motor || {};
    [['btn-adesivo', 'adesivo'], ['btn-svg', 'svg']].forEach(function (par) {
      var b = $(par[0]);
      if (!b) return;
      if (b.dataset.tituloOriginal === undefined) b.dataset.tituloOriginal = b.title;
      if (emBreve(par[1])) { b.disabled = true; b.title = m.em_breve; b.classList.add('em-breve'); }
      else { b.title = b.dataset.tituloOriginal; b.classList.remove('em-breve'); if (!estado.ocupadoCorel) b.disabled = false; }
    });
  }
  // O nome do programa de desenho nos textos fixos: 'CorelDRAW' e 'Corel' viram o rótulo do motor ativo
  // (com o Corel o texto fica como está escrito). Fora: o seletor e o que só vale para o Corel.
  var FORA_DO_NOME = '#sel-motor, [data-so-corel], #txt-motor-breve, #txt-resumo-corel, .nota-em-breve, [data-fixo-corel]';
  function nm(texto) {
    var m = estado.motor;
    if (!m || !m.rotulo || m.motor === 'corel' || typeof texto !== 'string') return texto;
    return texto.replace(/CorelDRAW/g, m.rotulo).replace(/\bCorel\b/g, m.rotulo);
  }
  function nomeNosTextos() {
    var orig = nomeNosTextos.orig || (nomeNosTextos.orig = new Map());
    var pares = [];
    var passeio = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null);
    var no;
    while ((no = passeio.nextNode())) {
      var pai = no.parentElement;
      if (!pai || /^(SCRIPT|STYLE|OPTION)$/.test(pai.tagName) || pai.closest(FORA_DO_NOME)) continue;
      if (orig.has(no) || /Corel/.test(no.nodeValue)) { if (!orig.has(no)) orig.set(no, no.nodeValue); pares.push(no); }
    }
    pares.forEach(function (n) { var t = nm(orig.get(n)); if (n.nodeValue !== t) n.nodeValue = t; });
    Array.prototype.forEach.call(document.querySelectorAll('[title], [aria-label]'), function (e) {
      if (e.closest(FORA_DO_NOME)) return;
      ['title', 'aria-label'].forEach(function (a) {
        var chave = 'orig' + a.replace('-', '');
        var v = e.getAttribute(a);
        if (v === null) return;
        if (e.dataset[chave] === undefined) { if (!/Corel/.test(v)) return; e.dataset[chave] = v; }
        e.setAttribute(a, nm(e.dataset[chave]));
      });
    });
  }
  function aplicarMotor(m) {
    if (!m || !m.motor) return;
    estado.motor = m;
    nomeNosTextos();
    if ($('sel-motor').value !== m.motor) $('sel-motor').value = m.motor;
    document.body.setAttribute('data-motor', m.motor);
    Array.prototype.forEach.call(document.querySelectorAll('#cartao-corel .secao-nome'), function (el) { el.textContent = m.rotulo; });
    $('txt-motor-breve').hidden = !(emBreve('adesivo') || emBreve('catalogo'));
    Object.keys(SECOES_BREVE).forEach(function (id) {
      var secao = $(id);
      if (!secao) return;
      var breve = emBreve(SECOES_BREVE[id]);
      var corpo = secao.querySelector('.secao-corpo');
      var nota = secao.querySelector('.nota-em-breve');
      if (!nota && corpo) {
        nota = document.createElement('p');
        nota.className = 'body-sm aviso nota-em-breve';
        secao.insertBefore(nota, corpo);
      }
      if (nota) { nota.textContent = m.em_breve + '.'; nota.hidden = !breve; }
      if (corpo) corpo.inert = breve;
      secao.classList.toggle('em-breve', breve);
    });
    // Enviar ao catálogo: num motor que só faça a Base (criar agora, medir, predefinições), o resto fica
    // desligado com m.em_breve. 'Transformar em adesivo' (aba SVG) segue o suporte ao adesivo do motor.
    var corpoCat = $('corpo-catalogo'), soBase = emBreve('catalogo') && !emBreve('base');
    if (corpoCat) {
      if (soBase) corpoCat.inert = false;
      Array.prototype.forEach.call(corpoCat.querySelectorAll('button, input, select'), function (el) {
        var fora = soBase && !/^(btn|in|sel|ck)-cat-base/.test(el.id || '');
        el.inert = fora;
        el.classList.toggle('em-breve', fora);
      });
      var notaCat = $('cartao-catalogo') && $('cartao-catalogo').querySelector('.nota-em-breve');
      if (notaCat && soBase) {
        notaCat.textContent = m.em_breve + ': enviar ao catálogo e materiais. A Base já funciona no ' + m.rotulo + '.';
        notaCat.hidden = false;
      }
    }
    var ckAdesivo = $('ck-svg-adesivo'), rotAdesivo = ckAdesivo && ckAdesivo.closest('label');
    if (rotAdesivo) {
      var semAdesivo = emBreve('adesivo');
      rotAdesivo.inert = semAdesivo;
      rotAdesivo.classList.toggle('em-breve', semAdesivo);
      if (rotAdesivo.dataset.tituloOriginal === undefined) rotAdesivo.dataset.tituloOriginal = rotAdesivo.title;
      rotAdesivo.title = semAdesivo ? m.em_breve : rotAdesivo.dataset.tituloOriginal;
    }
    // o que não existe igual no outro programa fica desligado com o motivo (m.sem_igual = {id do campo: motivo})
    Array.prototype.forEach.call(document.querySelectorAll('[data-so-corel]'), function (rot) {
      var campo = rot.querySelector('input'), motivo = (m.sem_igual || {})[campo ? campo.id : ''] || '';
      if (rot.dataset.tituloOriginal === undefined) rot.dataset.tituloOriginal = rot.title;
      if (campo) { campo.disabled = !!motivo; if (motivo) campo.checked = false; }
      rot.classList.toggle('em-breve', !!motivo);
      rot.title = motivo || rot.dataset.tituloOriginal;
    });
    // 'Tirar base em perspectiva' só existe no TraceDraw: no outro programa, desligado com o aviso à vista (e tudo o que é só dele)
    var semTroca = (m.indisponivel || {})['btn-cat-base-trocar'] || '';
    $('btn-cat-base-trocar').disabled = !!semTroca;
    SO_DA_TROCA.forEach(function (id) {
      $(id).disabled = !!semTroca;
      var rotulo = $(id).closest('label');
      if (rotulo) rotulo.classList.toggle('desligado', !!semTroca);
    });
    $('tit-cat-ajuste-troca').textContent = 'Ao tirar a base em perspectiva' + (semTroca ? ' (só no TraceDraw)' : '');
    $('txt-cat-base-faz').hidden = !!semTroca;
    if (estado.motorDaBase !== m.motor) { estado.motorDaBase = m.motor; mostrarEstadoBase(''); }   // o aviso era do outro programa
    $('lin-cat-base-ir').hidden = !semTroca;
    $('txt-cat-base-trocar').textContent = semTroca;
    $('txt-cat-base-trocar').hidden = !semTroca;
    estado.semTudo = (m.indisponivel || {})['btn-cat-tudo'] || '';
    $('btn-cat-tudo').disabled = !!estado.semTudo || estado.ocupadoCorel;
    $('txt-cat-tudo-motor').textContent = estado.semTudo;
    $('txt-cat-tudo-motor').hidden = !estado.semTudo;
    if (estado.semTudo) dizerTudo('');
    resumirAutomatico();
    travarEmBreve();
  }
  function escolherMotor() {
    var nome = $('sel-motor').value;
    chamar('escolher_motor', nome).then(function (r) {
      if (r) aplicarMotor(r);
      if (r && r.ok === false && r.mensagem) mensagem(r.mensagem);
    });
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
  // Só 3 opções: A4, a página atual do Corel (a página inteira, lida na hora de simular e de
  // encaixar) e Personalizado (os campos). Os salvos ('pers:...') aparecem só dentro de
  // Personalizado; escolher um deles põe as medidas nos campos.
  var TEXTO_MARGEM_PAGINA = 'A margem da chapa (logo abaixo) também vale aqui.';

  function opcaoDe(id) { return String(id || '').indexOf('pers:') === 0 ? 'digitado' : id; }
  function itemTamanho(id) {
    var listas = [estado.opcoesTamanho, estado.salvos];
    for (var k = 0; k < listas.length; k++) {
      for (var i = 0; i < listas[k].length; i++) if (listas[k][i].id === id) return listas[k][i];
    }
    return null;
  }
  function medidasDigitadas() {
    var w = $('in-largura').value.trim(), h = $('in-altura').value.trim();
    return (w || '?') + ' × ' + (h || '?');
  }
  function medidasOpcao(t) {
    if (t.tipo === 'pagina') return t.largura ? fmt(t.largura) + ' × ' + fmt(t.altura) + ' mm' : nm('Corel não conectado');
    if (t.tipo === 'digitado') return medidasDigitadas() + ' mm';
    return '';
  }

  function textoTamanho() {
    var id = estado.selecionado, t = itemTamanho(opcaoDe(id));
    if (!t) return '';
    if (t.tipo === 'pagina') {
      return nm('A chapa é a página inteira do documento ativo do CorelDRAW' +
        (t.largura ? ' (' + fmt(t.largura) + ' × ' + fmt(t.altura) + ' mm agora)' : '') +
        ', lida de novo na hora de simular e de encaixar. ' + TEXTO_MARGEM_PAGINA);
    }
    if (t.tipo === 'a4') return 'A4 em pé: 210 × 297 mm.';
    var salvo = id !== 'digitado' ? itemTamanho(id) : null;
    return salvo ? salvo.nome + ': ' + salvo.medidas + ' mm (salvo por você).' : 'Personalizado: ' + medidasDigitadas() + ' mm.';
  }

  function resumoTamanho() {      // o que aparece no título da seção recolhida
    var t = itemTamanho(opcaoDe(estado.selecionado));
    if (!t) return '';
    if (t.tipo === 'a4') return 'A4';
    if (t.tipo === 'pagina') return 'Página' + (t.largura ? ' ' + fmt(t.largura) + '×' + fmt(t.altura) : '');
    return medidasDigitadas().replace(/ /g, '');
  }

  function botaoTamanho(t, classeExtra, i) {
    var b = el('button', 'tamanho ' + t.tipo + (classeExtra || ''));
    b.type = 'button';
    b.setAttribute('role', 'radio');
    b.dataset.id = t.id;
    b.style.animationDelay = Math.min(i * 15, 300) + 'ms';
    b.appendChild(el('span', 't-nome', t.nome));
    b.addEventListener('click', function () { escolherTamanho(t.id); });
    return b;
  }

  function desenharTamanhos() {
    var lista = $('lista-tamanhos');
    lista.textContent = '';
    estado.opcoesTamanho.forEach(function (t, i) {
      var b = botaoTamanho(t, '', i);
      var medidas = medidasOpcao(t);
      if (medidas) b.appendChild(el('span', 't-medidas', medidas));
      b.title = t.tipo === 'pagina' ? nm('A página inteira do documento ativo do CorelDRAW (lida na hora de simular e de encaixar)')
        : (t.tipo === 'a4' ? 'A4 em pé, 210 × 297 mm' : 'Digite a largura e a altura ou escolha um tamanho salvo');
      if (t.tipo === 'pagina' && !t.largura) b.classList.add('desligado');
      lista.appendChild(b);
    });
    var salvos = $('lista-salvos');
    salvos.textContent = '';
    estado.salvos.forEach(function (t, i) {
      var b = botaoTamanho(t, '', i);
      b.setAttribute('role', 'button');
      b.title = t.nome + ' — ' + t.medidas + ' mm (salvo por você)';
      b.appendChild(el('span', 't-medidas', t.medidas));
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
      salvos.appendChild(b);
    });
    $('st-sem-salvos').hidden = estado.salvos.length > 0;
    marcarSelecionado();
  }

  function marcarSelecionado() {
    var opcao = opcaoDe(estado.selecionado);
    Array.prototype.forEach.call(document.querySelectorAll('#lista-tamanhos .tamanho'), function (b) {
      var sel = b.dataset.id === opcao;
      b.classList.toggle('selecionado', sel);
      b.setAttribute('aria-checked', sel ? 'true' : 'false');
    });
    Array.prototype.forEach.call(document.querySelectorAll('#lista-salvos .tamanho'), function (b) {
      b.classList.toggle('selecionado', b.dataset.id === estado.selecionado);
    });
    $('bloco-personalizado').hidden = opcao !== 'digitado';
    var dig = document.querySelector('#lista-tamanhos .tamanho.digitado .t-medidas');
    if (dig) dig.textContent = medidasDigitadas() + ' mm';
    $('txt-resumo-tamanho').textContent = resumoTamanho();
    atualizarDependentes();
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
    if (t.tipo === 'personalizado') {     // um salvo: as medidas vão para os campos
      $('in-largura').value = fmt(t.largura);
      $('in-altura').value = fmt(t.altura);
      $('in-largura').classList.remove('invalido');
      $('in-altura').classList.remove('invalido');
    }
    marcarSelecionado();
    aviso('st-tamanho', textoTamanho(), '');
    if (t.tipo === 'digitado') validarDigitado();
    guardar();
  }

  var validarDigitado = adiar(function () {
    chamar('validar_tamanho', $('in-largura').value, $('in-altura').value).then(function (r) {
      $('in-largura').classList.toggle('invalido', !r.ok && /Largura|lado/.test(r.mensagem));
      $('in-altura').classList.toggle('invalido', !r.ok && /Altura|lado/.test(r.mensagem));
      if (opcaoDe(estado.selecionado) === 'digitado') aviso('st-tamanho', r.ok ? textoTamanho() : r.mensagem, r.ok ? '' : 'aviso');
    });
  }, 250);

  function digitouTamanho() {
    estado.selecionado = 'digitado';
    marcarSelecionado();
    validarDigitado();
    guardar();
  }

  // os tamanhos que vêm do Python (estado_inicial, evento 'corel'/'tamanhos', salvar, remover)
  function receberTamanhos(d, selecionado) {
    if (d.opcoes_tamanho) estado.opcoesTamanho = d.opcoes_tamanho;
    if (d.salvos) estado.salvos = d.salvos;
    if (selecionado) estado.selecionado = selecionado;
    if (!itemTamanho(estado.selecionado)) {
      estado.selecionado = opcaoDe(estado.selecionado) === 'digitado' ? 'digitado' : (d.selecionado || 'pagina');
    }
    desenharTamanhos();
    if (opcaoDe(estado.selecionado) === 'pagina') aviso('st-tamanho', textoTamanho(), '');
  }

  function salvarTamanho() {
    chamar('salvar_tamanho', $('in-nome').value, $('in-largura').value, $('in-altura').value).then(function (r) {
      if (r.salvos) {
        receberTamanhos(r, r.selecionado);
        $('in-nome').value = '';
      }
      aviso('st-tamanho', r.mensagem, r.ok ? 'ok' : 'aviso');
    });
  }

  function pedirRemover(t) {
    modal('Remover tamanho', 'Tirar "' + t.nome + '" (' + t.medidas + ' mm) da lista?', 'aviso', function () {
      chamar('remover_tamanho', t.id).then(function (r) {
        if (r.salvos) receberTamanhos(r, estado.selecionado === t.id ? r.selecionado : null);
        aviso('st-tamanho', r.mensagem, r.ok ? 'ok' : 'aviso');
      });
    });
  }

  // ------------------------------------------------------------------ barra lateral e seções
  // só janela muito estreita (abaixo de 700 px "CSS": ex. 1050 px reais com escala de 150%) vira
  // painel por cima; em 100%, 125% e 150% a janela padrão mostra a barra e o resultado lado a lado
  var mqEstreita = window.matchMedia ? window.matchMedia('(max-width: 699px)') : null;
  function janelaEstreita() { return !!(mqEstreita && mqEstreita.matches); }

  function mostrarBarra() {
    var corpo = $('corpo-app'), estreita = janelaEstreita();
    corpo.classList.toggle('recolhida', !estreita && estado.barraRecolhida);
    corpo.classList.toggle('painel-aberto', estreita && estado.painelAberto);
    $('fundo-barra').hidden = !(estreita && estado.painelAberto);
    var aberta = estreita ? estado.painelAberto : !estado.barraRecolhida;
    $('btn-barra').setAttribute('aria-expanded', aberta ? 'true' : 'false');
    $('btn-barra').title = aberta ? 'Recolher a barra lateral' : 'Mostrar a barra lateral (opções)';
    $('barra-lateral').setAttribute('aria-hidden', aberta ? 'false' : 'true');
  }

  function alternarBarra() {
    if (janelaEstreita()) {
      estado.painelAberto = !estado.painelAberto;   // o painel por cima não é lembrado
    } else {
      estado.barraRecolhida = !estado.barraRecolhida;
      guardarLayout();
    }
    mostrarBarra();
  }

  function fecharPainel() {
    if (!estado.painelAberto) return false;
    estado.painelAberto = false;
    mostrarBarra();
    return true;
  }

  function secoes() { return document.querySelectorAll('.secao[data-secao]'); }

  function definirSecao(secao, aberta) {
    secao.classList.toggle('fechada', !aberta);
    secao.querySelector('.secao-alternar').setAttribute('aria-expanded', aberta ? 'true' : 'false');
    secao.querySelector('.secao-corpo').hidden = !aberta;
  }

  // Transição visual da altura do cartão ao recolher/expandir (o estado já foi aplicado, o clique
  // é instantâneo). Sem animação com "movimento reduzido" ou sem a API de animações.
  function animarAltura(el, de) {
    try {
      if (!el.animate || (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches)) return;
      var ate = el.offsetHeight;
      if (!de || !ate || de === ate) return;
      // só fade (sem animar height, que daria salto de layout em janelas de tamanhos diferentes)
      el.animate([{ opacity: 0.6 }, { opacity: 1 }],
                 { duration: 280, easing: 'cubic-bezier(0.4, 0, 0.2, 1)' });
    } catch (e) { /* só enfeite */ }
  }

  function estadoSecoes() {
    var s = {};
    Array.prototype.forEach.call(secoes(), function (secao) { s[secao.dataset.secao] = !secao.classList.contains('fechada'); });
    return s;
  }

  function carregarLayout(op) {
    estado.barraRecolhida = !!op.barra_recolhida;
    var s = op.secoes || {};
    // Ao abrir o app, todas as seções vêm fechadas, menos a de Predefinições (o que o usuário
    // abrir/fechar depois vale só até fechar o app).
    Array.prototype.forEach.call(secoes(), function (secao) { definirSecao(secao, secao.dataset.secao === 'predef'); });
    $('ck-cat-base-exportar').checked = op.procurar_base_exportar !== false;
    estado.gruposCatalogo = op.grupos_catalogo || {};
    Array.prototype.forEach.call(gruposCatalogo(), function (g) { g.open = !!estado.gruposCatalogo[g.dataset.grupoCat]; });
    mostrarBarra();
  }

  var guardarLayout = adiar(function () {
    chamar('guardar_opcoes', { secoes: estadoSecoes(), barra_recolhida: estado.barraRecolhida });
  }, 300);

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
    if (grupo === 'sobra') $('bloco-lado-sobra').hidden = valor !== 'retangular';
  }

  // Estados que dependem de outras opções (habilitado/desabilitado, com o motivo na tela) e os
  // resumos dos passos, que aparecem no título quando a seção está fechada.
  var NOMES_MODO = { contorno: 'contorno', retangulo: 'retângulo' };
  function atualizarDependentes() {
    resumirAutomatico();
    var pagina = opcaoDe(estado.selecionado) === 'pagina';
    $('ck-ajustar').disabled = pagina;
    $('rot-ajustar').classList.toggle('desligado', pagina);
    $('st-ajustar').hidden = !pagina;
    var antigas = $('ck-regras-antigas').checked;
    $('in-limite-mdf6').disabled = !antigas;
    $('in-limite-mdf6').closest('.campo-rotulado').classList.toggle('desligado', !antigas);
    $('txt-resumo-pecas').textContent = (segmento('pagina_inteira') ? 'página inteira' : 'só a seleção') +
      (estado.pecas.length ? ' · ' + estado.pecas.length + ' tipo(s)' : '');
    var esp = $('in-espaco').value.trim();
    $('txt-resumo-opcoes').textContent = (NOMES_MODO[escolha('modo', 'contorno')] || '') +
      (esp ? ' · ' + esp + ' mm' : '') + ($('ck-rotacao').checked ? ' · gira' : '');
    var pag = [segmento('mesma_pagina') ? 'lado a lado' : 'páginas novas'];
    if ($('in-max-chapas').value.trim()) pag.push('máx. ' + $('in-max-chapas').value.trim());
    if ($('ck-centralizar-h').checked || $('ck-centralizar-v').checked) pag.push('centralizado');
    $('txt-resumo-paginas').textContent = pag.join(' · ');
    var cor = $('sel-modo-cor');
    $('txt-resumo-acabamento').textContent = ($('in-dpi').value.trim() || '?') + ' dpi' +
      (cor.selectedIndex >= 0 ? ' · ' + cor.options[cor.selectedIndex].text.toLowerCase() : '');
    $('txt-resumo-predef').textContent = estado.predef.atual ? estado.predef.atual + (estado.predef.alterada ? ' •' : '') : 'nenhuma';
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
      sobra: escolha('sobra', 'retangular'),
      lado_sobra: escolha('lado_sobra', 'direita'),
      marcar_sobra: $('ck-marcar-sobra').checked,
      centralizar_h: $('ck-centralizar-h').checked,
      centralizar_v: $('ck-centralizar-v').checked,
      agrupar_iguais: estado.agrupado,
      dpi: $('in-dpi').value, modo_cor: $('sel-modo-cor').value,
      limite_mdf6: $('in-limite-mdf6').value, regras_antigas: $('ck-regras-antigas').checked,
      quantidades: quantidadesAtuais()
    };
  }

  // ------------------------------------------------------------------ predefinições
  // Um conjunto de opções (encaixe + adesivo + SVG) que se troca de uma vez. O Python guarda no
  // predefinicoes.local.json; aqui só o seletor, os botões e o aviso "(alterada)".
  function desenharPredef() {
    var p = estado.predef, sel = $('sel-predef');
    sel.textContent = '';
    var nenhuma = el('option', '', 'Nenhuma (opções atuais)');
    nenhuma.value = '';
    sel.appendChild(nenhuma);
    p.nomes.forEach(function (n) {
      var o = el('option', '', n + (n === p.atual && p.alterada ? ' •' : ''));
      o.value = n;
      sel.appendChild(o);
    });
    sel.value = p.atual || '';
    var tem = !!p.atual;
    $('predef-alterada').hidden = !(tem && p.alterada);
    ['btn-predef-salvar', 'btn-predef-renomear', 'btn-predef-excluir'].forEach(function (id) { $(id).disabled = !tem; });
    $('predef').classList.toggle('alterada', tem && !!p.alterada);
    desenharRapidas();
    atualizarDependentes();
  }
  // Faixa de acesso rápido: um chip por predefinição. Os chips só são recriados quando os nomes
  // mudam (o foco do teclado não se perde ao clicar); o destaque vem do Python ("iguais").
  function desenharRapidas() {
    var faixa = $('predef-rapidas'), nomes = estado.predef.nomes, chave = JSON.stringify(nomes);
    faixa.hidden = !nomes.length;
    if (faixa.dataset.nomes !== chave) {
      faixa.dataset.nomes = chave;
      faixa.textContent = '';
      nomes.forEach(function (n) {
        var b = el('button', 'chip-predef', n);
        b.type = 'button';
        b.title = n + ' (clique para aplicar)';
        b.addEventListener('click', function () { aplicarPredef(n); });
        faixa.appendChild(b);
      });
    }
    Array.prototype.forEach.call(faixa.children, function (b, i) {
      var ativo = estado.predefIguais.indexOf(nomes[i]) >= 0;
      b.classList.toggle('ativo', ativo);
      b.setAttribute('aria-pressed', ativo ? 'true' : 'false');
    });
  }
  function receberPredef(r) {
    estado.predef = { nomes: r.nomes || [], atual: r.atual || null, alterada: !!r.alterada };
    desenharPredef();
    guardar();     // a lista ou a tela pode ter mudado: confere quais chips batem com as opções
  }
  function avisoPredef(r) { aviso('st-predef', r.mensagem || '', r.ok ? 'ok' : 'aviso'); }
  function aplicarPredef(nome) {     // usada pelo seletor e pelos chips de acesso rápido
    if (!nome) {
      chamar('predefinicao_nenhuma').then(function (r) { receberPredef(r); avisoPredef(r); });
      return;
    }
    chamar('predefinicao_aplicar', nome).then(function (r) {
      receberPredef(r);
      avisoPredef(r);
      if (!r.ok || !r.opcoes) return;
      var op = r.opcoes;
      carregarOpcoes(op);
      $('in-dpi').value = op.dpi;
      $('sel-modo-cor').value = op.modo_cor;
      $('in-limite-mdf6').value = op.limite_mdf6;
      $('ck-regras-antigas').checked = !!op.regras_antigas;
      atualizarDependentes();
      estado.selecionado = op.tamanho;
      receberTamanhos(r, op.tamanho);
      var t = itemTamanho(estado.selecionado);
      if (t && t.tipo === 'personalizado') { $('in-largura').value = fmt(t.largura); $('in-altura').value = fmt(t.altura); }
      ['in-largura', 'in-altura'].forEach(function (id) { $(id).classList.remove('invalido'); });
      marcarSelecionado();
      aviso('st-tamanho', textoTamanho(), '');
      if (opcaoDe(estado.selecionado) === 'digitado') validarDigitado();
    });
  }
  function pedirNome(titulo, inicial, aoOk) {
    estado.nomeAoOk = aoOk;
    $('nome-titulo').textContent = titulo;
    $('in-predef-nome').value = inicial || '';
    aviso('st-nome', '', '');
    $('janela-nome').hidden = false;
    $('in-predef-nome').focus();
    $('in-predef-nome').select();
  }
  function fecharNome(ok) {
    if (!ok) { $('janela-nome').hidden = true; estado.nomeAoOk = null; return; }
    var nome = $('in-predef-nome').value.trim();
    if (!nome) { aviso('st-nome', 'Digite um nome.', 'aviso'); return; }
    var f = estado.nomeAoOk;
    if (!f) return;
    f(nome, function (r) {            // o Python recusou (nome repetido...): a janela fica aberta
      if (r.ok) { $('janela-nome').hidden = true; estado.nomeAoOk = null; }
      else aviso('st-nome', r.mensagem, 'aviso');
    });
  }
  function salvarPredef() {
    chamar('predefinicao_salvar', estado.predef.atual, opcoes()).then(function (r) { receberPredef(r); avisoPredef(r); });
  }
  function salvarPredefComo() {
    pedirNome('Salvar como…', '', function (nome, fim) {
      chamar('predefinicao_salvar_como', nome, opcoes()).then(function (r) {
        receberPredef(r); avisoPredef(r); fim(r);
      });
    });
  }
  function renomearPredef() {
    var antigo = estado.predef.atual;
    pedirNome('Renomear', antigo, function (nome, fim) {
      chamar('predefinicao_renomear', antigo, nome, opcoes()).then(function (r) {
        receberPredef(r); avisoPredef(r); fim(r);
      });
    });
  }
  function excluirPredef() {
    var nome = estado.predef.atual;
    modal('Excluir predefinição', 'Excluir "' + nome + '"? As opções atuais da tela continuam como estão.', 'aviso', function () {
      chamar('predefinicao_excluir', nome).then(function (r) { receberPredef(r); avisoPredef(r); });
    });
  }

  // Exportar / Importar: levar as predefinições de um PC para outro (arquivo .json)
  var escolhaAtual = null;
  function perguntarEscolha(titulo, texto, opcoes, aoEscolher, extra) {   // (não pode se chamar "escolha": já existe uma função com esse nome)
    escolhaAtual = aoEscolher;
    $('escolha-titulo').textContent = titulo;
    $('escolha-mensagem').textContent = texto;
    $('escolha-extra').textContent = '';
    $('escolha-extra').hidden = !extra;
    if (extra) extra.forEach(function (e) { $('escolha-extra').appendChild(e); });
    var rodape = $('escolha-botoes');
    rodape.textContent = '';
    opcoes.forEach(function (o) {
      var b = el('button', 'botao ' + (o.principal ? 'botao-principal' : 'botao-secundario'), o.rotulo);
      b.type = 'button';
      b.addEventListener('click', function () { fecharEscolha(o.valor); });
      rodape.appendChild(b);
    });
    $('janela-escolha').hidden = false;
    var primeiro = rodape.querySelector('.botao-principal') || rodape.firstChild;
    if (primeiro) primeiro.focus();
  }
  function fecharEscolha(valor) {
    var f = escolhaAtual;
    escolhaAtual = null;
    $('janela-escolha').hidden = true;
    if (f) f(valor);
  }
  function exportarPredef() {
    var atual = estado.predef.atual;
    function exportar(nome) {
      chamar('predefinicoes_exportar', nome || '').then(function (r) {
        receberPredef(r);
        if (r.cancelado) return;
        avisoPredef(r);
      });
    }
    if (!atual) { exportar(''); return; }
    perguntarEscolha('Exportar predefinições', 'Exportar todas as predefinições ou só a selecionada ("' + atual + '")?', [
      { rotulo: 'Todas', valor: 'todas', principal: true },
      { rotulo: 'Só a selecionada', valor: 'uma' },
      { rotulo: 'Cancelar', valor: null }
    ], function (v) {
      if (v === 'todas') exportar('');
      else if (v === 'uma') exportar(atual);
    });
  }
  function importarPredef() {
    chamar('predefinicoes_importar_escolher').then(function (r) {
      if (r.cancelado) return;
      if (!r.ok) { receberPredef(r); avisoPredef(r); modal('Não deu para importar', r.mensagem, 'erro'); return; }
      var pendentes = (r.conflitos || []).slice(), decisoes = {};
      function proximo() {
        if (!pendentes.length) {
          chamar('predefinicoes_importar_aplicar', decisoes).then(function (x) {
            receberPredef(x); avisoPredef(x); guardar();
            if (!x.ok) modal('Não deu para importar', x.mensagem, 'erro');
          });
          return;
        }
        var nome = pendentes.shift();
        perguntarEscolha('Nome repetido', 'Já existe uma predefinição chamada "' + nome + '". O que fazer com a que vem no arquivo?', [
          { rotulo: 'Substituir', valor: 'substituir', principal: true },
          { rotulo: 'Manter as duas', valor: 'manter' },
          { rotulo: 'Pular', valor: 'pular' },
          { rotulo: 'Cancelar importação', valor: null }
        ], function (v) {
          if (v === null) { aviso('st-predef', 'Importação cancelada. Nada foi alterado.', ''); return; }
          decisoes[nome] = v;
          proximo();
        });
      }
      proximo();
    });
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
      if (r.ocupado) aviso('st-pecas', 'Aguarde: o PathDraw ainda está terminando a tarefa anterior.', 'aviso');
      else if (r.mensagem) aviso('st-pecas', r.mensagem, 'aviso');
    });
  }

  function mostrarPecas(d) {
    var bloco = $('bloco-progresso');
    $('btn-cancelar').hidden = true;
    bloco.hidden = true;
    if (!d.ok) {
      aviso('st-pecas', d.mensagem || nm('Não deu para ler as peças. Confira se o CorelDRAW está aberto, com as peças selecionadas, e clique em Atualizar (CorelDRAW).'), 'aviso');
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
    $('bloco-todas').hidden = !estado.pecas.length;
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
    atualizarDependentes();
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

  function aplicarATodas() {
    var atuais = {};
    estado.pecas.forEach(function (p) { atuais[p.chave] = estado.quantidades[p.chave]; });
    chamar('aplicar_quantidade_todas', $('in-qtd-todas').value, atuais).then(function (r) {
      if (!r.ok) {
        $('in-qtd-todas').classList.add('invalido');
        aviso('st-pecas', r.mensagem, 'aviso');
        return;
      }
      $('in-qtd-todas').classList.remove('invalido');
      estado.pecas.forEach(function (p) { estado.quantidades[p.chave] = String(r.quantidades[p.chave]); });
      desenharPecas();
      aviso('st-pecas', r.mensagem, 'ok');
    });
  }

  // ------------------------------------------------------------------ adesivo e SVG do PathToMesh
  function acabamento(metodo) {
    aviso('st-acab', '', '');
    aviso('st-acao', '', '');
    $('txt-acab').hidden = true;
    $('txt-relatorio').hidden = true;
    var dados = { dpi: $('in-dpi').value, modo_cor: $('sel-modo-cor').value,
                  limite_mdf6: $('in-limite-mdf6').value, regras_antigas: $('ck-regras-antigas').checked,
                  pagina_inteira: segmento('pagina_inteira'),
                  criar_base: metodo === 'preparar_svg' && $('ck-svg-base').checked,
                  adesivo_no_svg: metodo === 'preparar_svg' && $('ck-svg-adesivo').checked && !emBreve('adesivo') };
    chamar(metodo, dados).then(function (r) {
      if (r.ok) return;
      var m = r.ocupado ? 'Aguarde: o PathDraw ainda está terminando a tarefa anterior.' : r.mensagem;
      if (m) { aviso('st-acab', m, 'aviso'); aviso('st-acao', m, 'aviso'); }
    });
  }

  function mostrarAcabamento(d) {
    // a barra termina em 100% se deu certo; com erro volta ao normal (some)
    var bloco = $('bloco-progresso');
    $('btn-cancelar').hidden = true;
    if (d.ok) { bloco.hidden = false; bloco.classList.add('pronto'); $('barra-progresso').style.width = '100%'; }
    else bloco.hidden = true;
    aviso('st-acab', d.mensagem, d.ok ? 'ok' : 'aviso');
    var t = $('txt-acab');
    t.textContent = (d.linhas || []).concat(d.avisos || []).join('\n');
    t.hidden = !t.textContent;
    // o mesmo relatório na área Resultado, ao lado do ENCAIXAR
    aviso('st-acao', d.mensagem, d.ok ? 'ok' : 'aviso');
    var rel = $('txt-relatorio');
    rel.textContent = t.textContent;
    rel.hidden = !rel.textContent;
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
    definirEscolha('sobra', op.sobra || 'retangular');
    definirEscolha('lado_sobra', op.lado_sobra || 'direita');
    $('ck-marcar-sobra').checked = !!op.marcar_sobra;
    $('ck-centralizar-h').checked = !!op.centralizar_h;
    $('ck-centralizar-v').checked = !!op.centralizar_v;
    atualizarDependentes();
  }

  var guardar = adiar(function () {
    chamar('guardar_opcoes', opcoes()).then(function (r) {
      if (!r) return;
      estado.predefIguais = r.iguais || [];
      if (estado.predef.alterada !== !!r.alterada) {
        estado.predef.alterada = !!r.alterada;
        desenharPredef();
      } else desenharRapidas();
    });
  }, 400);

  // ------------------------------------------------------------------ simular / encaixar
  function rodar(metodo) {
    aviso('st-acao', '', '');
    chamar(metodo, opcoes()).then(function (r) {
      if (r.ok) return;
      if (r.ocupado) aviso('st-acao', 'Aguarde: o PathDraw ainda está terminando a tarefa anterior.', 'aviso');
      else if (r.mensagem) aviso('st-acao', r.mensagem, 'aviso');
    });
  }

  function ocupadoCorel(ativo, texto) {
    estado.ocupadoCorel = !!ativo;
    ['btn-simular', 'btn-encaixar', 'btn-corel', 'btn-ler-pecas', 'btn-agrupar', 'btn-adesivo', 'btn-svg'].forEach(function (id) { $(id).disabled = !!ativo; });
    $('sel-motor').disabled = !!ativo;
    $('btn-cat-tudo').disabled = !!ativo || !!estado.semTudo;
    travarEmBreve();      // ADESIVOS/SVG continuam desligados se o motor ainda não faz
    if (!ativo) {
      $('btn-cancelar').hidden = true;
      // erro inesperado/cancelamento sem resultado: a barra não fica parada no meio
      if (!$('bloco-progresso').classList.contains('pronto')) $('bloco-progresso').hidden = true;
      return;
    }
    if (/^Conferindo o (CorelDRAW|TraceDraw)\.\.\.$/.test(texto || '')) {
      luzCorel('procurando');
      return;
    }
    var bloco = $('bloco-progresso');
    // a barra é uma só: no 'Fazer tudo' ela fica junto do botão; nas outras tarefas, em Resultado
    if (/^Fazendo tudo/.test(texto || '')) $('bloco-cat-tudo').insertBefore(bloco, $('st-cat-tudo'));
    else if (bloco.parentNode.id === 'bloco-cat-tudo') $('txt-relatorio').parentNode.insertBefore(bloco, $('txt-relatorio'));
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
      var numeros = el('div', 'numeros' + (r.sobra_modo ? ' numeros-4' : ''));
      var itens = [[r.n_chapas, r.n_chapas === 1 ? 'chapa' : 'chapas', ''],
       [pct(r.aproveitamento), r.base_aproveitamento === 'caixas' ? 'aproveitamento (pelas caixas)' : 'aproveitamento real', ' destaque'],
       [r.n_pecas, 'peça(s) encaixada(s)', '']];
      if (r.sobra_modo) {     // a sobra da última chapa: L × A em mm
        itens.push([r.sobra ? medidasSobra(r.sobra) : '—',
          r.sobra ? 'sobra ' + NOMES_LADOS[r.sobra.lado] + (r.n_chapas > 1 ? ' (última chapa)' : '') : 'sem sobra',
          ' sobra-num']);
      }
      itens.forEach(function (n) {
        var c = el('div', 'numero' + n[2]);
        c.appendChild(el('b', '', String(n[0])));
        c.appendChild(el('span', '', n[1]));
        numeros.appendChild(c);
      });
      resumo.appendChild(numeros);
      resumo.appendChild(el('p', 'mono-sm suave', (r.modo === 'contorno'
        ? 'Encaixe pelo contorno real' : 'Encaixe por retângulo') +
        (r.sobra_modo === 'retangular' ? ' · sobra retangular ' + NOMES_LADOS[r.lado_sobra] : '') +
        (r.sobra_modo === 'maximo' ? ' · máximo aproveitamento' : '') +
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
        linha.title = ch.pecas + ' peça(s)' + (ch.sobra ? ' · sobra ' + medidasSobra(ch.sobra) : '');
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
      resumo.appendChild(nota('ok', 'i-desfazer', nm((inicio && inicio.msg_desfazer) || 'Para desfazer, aperte Ctrl+Z uma vez no CorelDRAW.')));
    } else if (d.ok && d.simulado) {
      resumo.appendChild(nota('info', 'i-olho', 'Simulação: nada foi movido. Clique em ENCAIXAR para aplicar.'));
    }
    resumo.hidden = !resumo.childNodes.length;
    desenharPrevia(d.previa);
  }

  // ------------------------------------------------------------------ sobra retangular
  var NOMES_LADOS = { direita: 'à direita', embaixo: 'embaixo', esquerda: 'à esquerda', cima: 'em cima' };

  function medidasSobra(sb) { return fmt(sb.w) + ' × ' + fmt(sb.h) + ' mm'; }

  // o retângulo da sobra, destacado, com as medidas no meio (de pé, se a sobra for uma tira alta)
  function desenharSobra(s, sb, W, H) {
    var g = svgEl('g', { 'class': 'sobra-grupo' });
    var r = svgEl('rect', { 'class': 'sobra', x: sb.x, y: sb.y, width: Math.max(sb.w, 0.01), height: Math.max(sb.h, 0.01) });
    var titulo = svgEl('title');
    titulo.textContent = 'Sobra ' + NOMES_LADOS[sb.lado] + ': ' + medidasSobra(sb);
    r.appendChild(titulo);
    g.appendChild(r);
    var texto = medidasSobra(sb);
    var dePe = sb.h > sb.w * 1.4;
    var comprido = dePe ? sb.h : sb.w, curto = dePe ? sb.w : sb.h;
    var tam = Math.min(Math.min(W, H) * 0.06, curto * 0.35, comprido * 0.85 / (texto.length * 0.62));
    if (tam >= Math.min(W, H) * 0.012) {     // sobra pequena demais para o texto: só o retângulo
      var cx = sb.x + sb.w / 2, cy = sb.y + sb.h / 2;
      var t = svgEl('text', {
        'class': 'sobra-texto', x: cx, y: cy, 'font-size': tam, 'text-anchor': 'middle', 'dominant-baseline': 'central'
      });
      if (dePe) t.setAttribute('transform', 'rotate(-90 ' + cx + ' ' + cy + ')');
      t.textContent = texto;
      g.appendChild(t);
    }
    s.appendChild(g);
  }

  // Pré-visualização: uma figura (SVG) por chapa. viewBox em mm: o navegador escala.
  function desenharPrevia(p) {
    var area = $('previa');
    area.textContent = '';
    var vazia = !p || !p.chapas || !p.chapas.length;
    $('guia').hidden = !vazia;          // o passo a passo some quando há chapas para mostrar
    if (vazia) return;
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
      if (ch.sobra) desenharSobra(s, ch.sobra, W, H);
      var leg = el('figcaption');
      leg.appendChild(el('span', '', (ch.nome || ('Chapa ' + ch.numero)) + ' · ' + ch.pecas.length + ' peça(s)' +
        (ch.sobra ? ' · sobra ' + medidasSobra(ch.sobra) : '')));
      leg.appendChild(el('span', 'destaque', pct(ch.aproveitamento)));
      fig.appendChild(s);
      fig.appendChild(leg);
      area.appendChild(fig);
    });
  }

  // ------------------------------------------------------------------ enviar ao catálogo
  var SO_DA_TROCA = ['ck-cat-base-3d', 'sel-cat-troca-forma', 'sel-cat-troca-proporcao', 'ck-cat-troca-pronto',
    'in-cat-troca-pasta', 'btn-cat-troca-pasta', 'ck-cat-base-exportar'];
  // o aviso da etapa Preparar: há base em perspectiva na primeira página? (só o TraceDraw responde)
  var ESTADO_BASE = {
    verificando: ['Verificando a base...', ''],
    encontrada: ['Base em perspectiva encontrada', 'aviso'],
    real: ['Já tem base de verdade', 'ok'],
    nenhuma: ['Não achei base separada: selecione a base no desenho e clique em Tirar base em perspectiva', ''],
    erro: ['Não consegui verificar a base: clique em Ler documento de novo', 'aviso']
  };
  var esperaBase = null;
  function mostrarEstadoBase(nome) {
    clearTimeout(esperaBase);
    var linha = $('txt-cat-base-estado'), e = ESTADO_BASE[nome];
    function escrever() {
      linha.hidden = !e;
      linha.firstChild.className = 'luz' + (e && e[1] ? ' ' + e[1] : '');
      linha.lastChild.textContent = e ? e[0] : '';
    }
    if (nome !== 'verificando') { escrever(); return; }
    linha.hidden = true;                       // o aviso velho sai já; 'Verificando...' só aparece se demorar
    esperaBase = setTimeout(escrever, 300);
  }
  var CAMPOS_TROFEU = { codigo: 'in-cat-codigo', modalidade: 'in-cat-modalidade', altura: 'in-cat-altura', largura: 'in-cat-largura' };
  function preencherTrofeu(d) {
    $('in-cat-codigo').value = d.codigo || '';
    $('in-cat-modalidade').value = d.modalidade || '';
    // vem número do documento, ou o texto que o usuário digitou
    $('in-cat-altura').value = typeof d.altura_mm === 'string' ? d.altura_mm : d.altura_mm ? fmt(d.altura_mm) : '';
    $('in-cat-largura').value = typeof d.largura_mm === 'string' ? d.largura_mm : d.largura_mm ? fmt(d.largura_mm) : '';
    Object.keys(CAMPOS_TROFEU).forEach(function (k) { medidasLidas[k] = $(CAMPOS_TROFEU[k]).value; });
    resumirAutomatico();
  }
  var medidasLidas = { altura: '', largura: '' };     // as do 'Ler documento': diferente disso = o usuário mudou
  function gruposCatalogo() { return document.querySelectorAll('details[data-grupo-cat]'); }
  function abrirGrupo(nome) { $('gr-cat-' + nome).open = true; }
  // a frase da etapa Preparar: o que está no automático e, à parte, o que o usuário mudou nos ajustes
  function resumirAutomatico() {
    var troca = !$('btn-cat-base-trocar').disabled, pronto = $('ck-cat-troca-pronto').checked;
    var forma = $('sel-cat-troca-forma'), tamanho = $('sel-cat-troca-proporcao'), auto = [], mudado = [];
    if (troca) {
      if (forma.value === 'auto') auto.push('forma');
      else mudado.push('forma ' + forma.options[forma.selectedIndex].text.toLowerCase());
      if (tamanho.value === 'auto') auto.push('tamanho');
      else mudado.push('tamanho da predefinição');
      if (!$('ck-cat-base-3d').checked) mudado.push('sem o tamanho da página 3d');
      auto.push('cores');
      if (pronto) auto.push('materiais', 'adesivo', 'SVG', 'CDR 25');
      else mudado.push('só tira a base, sem SVG nem CDR 25');
      if (!$('ck-cat-base-exportar').checked) mudado.push('exportar sem procurar base em perspectiva');
    }
    escreverSeMudou('txt-cat-base-faz', !troca ? '' : pronto ?
      'Tira a base desenhada, põe a de verdade e já gera SVG, adesivo e CDR 25' : 'Tira a base desenhada e põe a de verdade');
    if (!$('ck-cat-bitmap').checked) mudado.push('adesivo sem virar bitmap ao enviar');
    if ($('in-cat-altura').value.trim() !== medidasLidas.altura || $('in-cat-largura').value.trim() !== medidasLidas.largura) {
      mudado.push('medidas do troféu');
    }
    if ($('ck-cat-janela').checked) mudado.push('opções de SVG à mostra');
    escreverSeMudou('txt-cat-auto', auto.length ? 'Automático: ' + emLista(auto) : '');
    escreverSeMudou('txt-cat-mudado', mudado.length ? 'Mudado por você: ' + emLista(mudado) : '');
  }
  function emLista(itens) {
    return itens.length < 2 ? itens.join('') : itens.slice(0, -1).join(', ') + ' e ' + itens[itens.length - 1];
  }
  function escreverSeMudou(id, texto) {     // sem reescrever igual: o leitor de tela não repete a frase
    if ($(id).textContent !== texto) $(id).textContent = texto;
    $(id).hidden = !texto;
  }
  // o erro manda usar algo que fica num grupo: o grupo abre sozinho
  var PISTAS_GRUPO = [
    ['ajustes', /pasta CATALOGO|essa pasta não existe|opções de SVG|Adesivo sempre em bitmap/i],
    ['corrigir', /prévia de materiais|Sugerir materiais|Descartar prévia|Criar base agora|Limpar|Ignorar seleção/],
    ['predefinicoes', /predefinição de base/i]
  ];
  // depois de cada resposta: abre o grupo do que apareceu e traz a mensagem para a parte visível da barra
  function revelarCatalogo(d) {
    if (d.ok === false) {
      PISTAS_GRUPO.forEach(function (p) { if (p[1].test(d.mensagem || '')) abrirGrupo(p[0]); });
    }
    var alvo = d.acao === 'fazer_tudo' ? $('st-cat-tudo') : $('st-cat');
    if (d.acao === 'faltam' || d.acao === 'pasta') alvo = $('st-cat-pasta');
    else if ($('st-cat-bases').textContent) { alvo = $('st-cat-bases'); abrirGrupo('predefinicoes'); }
    else if (d.acao === 'sugerir' && !$('lista-cat-materiais').hidden) { alvo = $('lista-cat-materiais'); abrirGrupo('corrigir'); }
    else if (/regra/.test(d.acao) && !$('lista-cat-regras').hidden) { alvo = $('lista-cat-regras'); abrirGrupo('corrigir'); }
    if (alvo.textContent) alvo.scrollIntoView({ block: 'nearest' });
  }
  function pedirCatalogo(acao, dados) {
    chamar('catalogo', acao, dados || {});
  }
  var documentoCatalogo = null;     // o .cdr do cartão (o Python recusa se o ativo for outro)
  function exportarCatalogo(extra) {
    if (documentoCatalogo === null) { $('st-cat').textContent = 'Clique em "Ler documento" antes de exportar.'; return; }
    var d = extra || {
      documento: documentoCatalogo,
      codigo: $('in-cat-codigo').value, modalidade: $('in-cat-modalidade').value,
      altura_mm: $('in-cat-altura').value, largura_mm: $('in-cat-largura').value,
      janela_corel: $('ck-cat-janela').checked
    };
    if (!extra) {
      // TraceDraw: medida que o usuário não mudou vai em branco e o Python lê de novo, depois dos materiais
      if (!$('btn-cat-base-trocar').disabled) ['altura', 'largura'].forEach(function (k) {
        if ($(CAMPOS_TROFEU[k]).value.trim() === medidasLidas[k]) d[k + '_mm'] = '';
      });
      Object.assign(d, opcoesBitmap());
      // TraceDraw: o Python procura a base em perspectiva e, se achar, devolve a prévia antes de exportar
      if (!$('btn-cat-base-trocar').disabled && $('ck-cat-base-exportar').checked) d.troca = opcoesTroca();
    }
    pedirCatalogo('exportar', d);
  }
  function opcoesTroca() {
    return {
      cores: coresTroca, usar_3d: $('ck-cat-base-3d').checked, forma: $('sel-cat-troca-forma').value,
      proporcao: $('sel-cat-troca-proporcao').value, pronto: $('ck-cat-troca-pronto').checked,
      pasta: $('in-cat-troca-pasta').value
    };
  }
  function cancelarExportar(d) {
    // com a prévia da base pendente, a seleção do usuário volta (o Python responde com a mensagem)
    var pendente = (d.pedido || {}).base_perspectiva === 'tirar' || d.confirmar === 'base_perspectiva';
    if (pendente) { mostrarLogCatalogo([]); pedirCatalogo('base_trocar_cancelar'); return; }
    $('st-cat').textContent = 'Exportação cancelada: nada foi gravado.' +
      ((d.linhas || []).length ? nm(' Ctrl+Z no Corel desfaz a preparação da página.') : '');
  }
  // exportar achou a base em perspectiva: a mesma prévia do botão, com três escolhas
  function mostrarPreviaExportar(d) {
    var extra = d.sem_troca ? null : camposDeCor(d.cores), botoes = [{ rotulo: 'Cancelar', valor: false }];
    if (extra) {
      var outra = d.forma === 'redonda' ? 'reta' : 'redonda';
      var forma = el('button', 'botao botao-secundario botao-mini', outra === 'reta' ? 'Usar retangular' : 'Usar redonda');
      forma.type = 'button';
      forma.addEventListener('click', function () { fecharEscolha({ forma: outra }); });
      extra.push(forma);
    }
    botoes.push({ rotulo: 'Exportar como está', valor: 'manter', principal: !!d.sem_troca });
    if (!d.sem_troca) botoes.push({ rotulo: 'Tirar a base e exportar', valor: 'tirar', principal: true });
    perguntarEscolha('Base em perspectiva encontrada', d.texto, botoes, function (valor) {
      if (!valor) { cancelarExportar(d); return; }
      if (valor.forma || valor.chapa) {                   // outra forma ou cor: refaz a prévia
        if (valor.forma) { $('sel-cat-troca-forma').value = valor.forma; resumirAutomatico(); }
        else coresTroca[valor.chapa] = valor.cor;
        d.pedido.troca = opcoesTroca();
      } else d.pedido.base_perspectiva = valor;
      exportarCatalogo(d.pedido);
    }, extra);
  }
  // 'Fazer tudo': um clique para o troféu aberto; o Python só devolve pergunta quando falta algo
  function dizerTudo(texto, tipo, resumo) {
    var p = $('st-cat-tudo'), lista = $('lista-cat-resumo');
    p.className = 'body-sm dica' + (tipo ? ' ' + tipo : '');
    p.textContent = texto;
    lista.textContent = '';
    (resumo || []).forEach(function (r) { lista.appendChild(el('li', '', r)); });
    lista.hidden = !lista.childNodes.length;
  }
  function pedirTudo() {
    var c = {};                       // só o que o usuário mudou no cartão depois de 'Ler documento'
    Object.keys(CAMPOS_TROFEU).forEach(function (k) {
      var v = $(CAMPOS_TROFEU[k]).value.trim();
      if (v && v !== medidasLidas[k]) c[k + (k === 'altura' || k === 'largura' ? '_mm' : '')] = v;
    });
    if (c.codigo || c.modalidade) { c.codigo = $('in-cat-codigo').value; c.modalidade = $('in-cat-modalidade').value; }
    coresTroca = { interna: '', externa: '' };
    dizerTudo('');
    pedirCatalogo('fazer_tudo', { troca: opcoesTroca(), dpi: $('in-dpi').value, modo_cor: $('sel-modo-cor').value, cartao: c });
  }
  function mostrarTudo(d) {
    $('st-cat').textContent = '';
    if (d.conferencia) mostrarConferencia(d.conferencia);
    if (d.ok) {
      preencherTrofeu(d.cartao);
      documentoCatalogo = d.documento || '';
      mostrarEstadoBase(d.tem_base ? 'real' : 'nenhuma');
      limparMateriais();
      if (d.falta && !$('lista-cat-faltam').hidden) mostrarFaltam(d.falta);
    }
    mostrarLogCatalogo(d.linhas, true);            // recolhido: o resumo já diz o principal
    dizerTudo(d.confirmar ? '' : d.mensagem || '', d.ok ? 'ok' : d.cancelado ? '' : 'erro', d.resumo);
    if (!d.confirmar) return;
    function seguir(mais) {
      if (!mais) { dizerTudo('Cancelado: o desenho está como antes e nada foi gravado.'); return; }
      pedirCatalogo('fazer_tudo', Object.assign(d.pedido, mais));
    }
    if (d.confirmar === 'codigo') { perguntarTrofeu(d, seguir); return; }
    if (d.confirmar === 'existe') { perguntarExiste(d, function (v) { seguir(v && { existente: v }); }, 'Fazer tudo'); return; }
    var caso = { sem_base: ['sem_base', 'Exportar sem trocar a base'],
      varios_trofeus: ['sem_base', 'Exportar tudo sem trocar a base'], vermelho: ['aceitar_vermelho', 'Fazer mesmo assim'] }[d.confirmar] ||
      ['sobrescrever', 'Sobrescrever'];
    perguntarEscolha('Fazer tudo', d.mensagem, [
      { rotulo: 'Cancelar', valor: false }, { rotulo: caso[1], valor: true, principal: true }
    ], function (sim) { var r = {}; r[caso[0]] = true; seguir(sim && r); });
  }
  function perguntarTrofeu(d, seguir) {
    var campos = [['Código', d.codigo], ['Modalidade', d.modalidade]].map(function (c) {
      var rotulo = el('label', 'campo-rotulado'), campo = el('input', 'campo');
      rotulo.appendChild(el('span', 'label-md suave', c[0]));
      campo.value = c[1] || '';
      campo.autocomplete = 'off';
      campo.addEventListener('keydown', function (ev) { if (ev.key === 'Enter') { ev.preventDefault(); fecharEscolha(true); } });
      rotulo.appendChild(campo);
      return rotulo;
    });
    function valor(i) { return campos[i].lastChild.value.trim(); }
    perguntarEscolha('Que troféu é este?', d.mensagem, [
      { rotulo: 'Cancelar', valor: false }, { rotulo: 'Continuar', valor: true, principal: true }
    ], function (sim) {
      if (sim && !(valor(0) && valor(1))) {
        perguntarTrofeu({ mensagem: 'Preencha o código e a modalidade.', codigo: valor(0), modalidade: valor(1) }, seguir);
      } else seguir(sim && { codigo: valor(0), modalidade: valor(1) });
    }, campos);
    campos[d.codigo ? 1 : 0].lastChild.focus();
  }
  function opcoesBitmap() {
    return { adesivo_bitmap: $('ck-cat-bitmap').checked, dpi: $('in-dpi').value, modo_cor: $('sel-modo-cor').value };
  }
  var CAMPOS_BASE = {       // chave da predefinição de base -> campo
    margem: 'in-cat-base-margem', profundidade: 'in-cat-base-profundidade', minimo: 'in-cat-base-minimo',
    pe: 'in-cat-base-pe', recuo_lado: 'in-cat-base-recuo_lado', recuo_vertical: 'in-cat-base-recuo_vertical'
  };
  var bases = [];
  var baseNoEditor = '';
  function preencherSelect(campo, opcoes, valor) {
    campo.textContent = '';
    opcoes.forEach(function (o) {
      var op = el('option', '', o.nome);
      op.value = o.cor;
      campo.appendChild(op);
    });
    campo.value = valor;
  }
  function mostrarBases(d) {
    if (!d || !d.bases) return;
    bases = d.bases;
    preencherSelect($('sel-cat-base'), bases.map(function (b) {
      return { cor: b.nome, nome: b.nome === d.base_padrao ? b.nome + ' (padrão)' : b.nome };
    }).concat([{ cor: '', nome: 'Não criar base' }]), d.base_atual);
    var atual = bases.filter(function (b) { return b.nome === d.base_atual; })[0] || bases[0];
    var v = atual.valores;
    baseNoEditor = atual.nome;
    $('ck-cat-base-padrao').checked = atual.nome === d.base_padrao;
    $('ck-cat-base-padrao').disabled = !d.base_atual;
    $('in-cat-base-nome').value = atual.nome;
    preencherSelect($('sel-cat-base-externa'), d.cores_base, v.externa);
    preencherSelect($('sel-cat-base-interna'), [{ cor: '', nome: 'Nenhuma' }].concat(d.cores_base), v.interna);
    Object.keys(CAMPOS_BASE).forEach(function (c) { $(CAMPOS_BASE[c]).value = fmt(v[c]); });
  }
  function salvarBase() {
    var v = { externa: $('sel-cat-base-externa').value, interna: $('sel-cat-base-interna').value };
    Object.keys(CAMPOS_BASE).forEach(function (c) { v[c] = $(CAMPOS_BASE[c]).value; });
    pedirCatalogo('base_salvar', { nome: $('in-cat-base-nome').value, valores: v });
  }
  function linhaCatalogo(lista, texto, nivel, aoClicar) {
    var b = el('button', 'item-catalogo');
    b.type = 'button';
    var luz = el('span', 'luz ' + nivel);
    b.appendChild(luz);
    b.appendChild(el('span', 'body-sm', texto));
    if (aoClicar) b.addEventListener('click', aoClicar);
    else b.disabled = true;
    lista.appendChild(b);
  }
  var LUZ_NIVEL = { verde: 'ok', amarelo: 'aviso', vermelho: 'erro' };
  function mostrarConferencia(c) {
    var lista = $('lista-cat-avisos');
    lista.textContent = '';
    if (!c || !c.semaforo) return;
    $('luz-catalogo').className = 'luz ' + LUZ_NIVEL[c.semaforo];
    (c.avisos || []).forEach(function (a) {
      linhaCatalogo(lista, a.texto, LUZ_NIVEL[a.nivel], a.ids.length ?
        function () { pedirCatalogo('selecionar', { ids: a.ids }); } : null);
    });
    lista.hidden = !lista.childNodes.length;
    $('st-cat').textContent = 'Conferência: ' + c.semaforo.toUpperCase() +
      (lista.hidden ? ' (nenhum aviso).' : ' (clique num aviso para selecionar a peça no Corel).'.replace('Corel', (estado.motor && estado.motor.rotulo) || 'Corel'));
  }
  function mostrarFaltam(r) {
    var lista = $('lista-cat-faltam');
    lista.textContent = '';
    $('st-cat-pasta').textContent = (r.raiz ? r.raiz + ' — ' : '') + (r.mensagem || '');
    (r.itens || []).forEach(function (i) {
      var motivo = i.motivo === 'sem_svg' ? 'sem SVG' : 'SVG antigo';
      linhaCatalogo(lista, i.modalidade + ' / ' + i.codigo + ' (' + motivo + ')', 'aviso',
        function () { pedirCatalogo('abrir', { cdr: i.cdr }); });
    });
    lista.hidden = !lista.childNodes.length;
  }
  var escolhasMateriais = {};       // id da peça -> cor da tabela ('' = não mexer)
  function limparMateriais() {
    escolhasMateriais = {};
    $('lista-cat-materiais').textContent = '';
    $('lista-cat-materiais').hidden = true;
    $('btn-cat-aplicar').disabled = true;
  }
  function mostrarMateriais(d) {
    limparMateriais();
    var lista = $('lista-cat-materiais');
    (d.materiais_pecas || []).forEach(function (p) {
      var linha = el('div', 'linha-material');
      var peca = el('button', 'item-catalogo');
      peca.type = 'button';
      peca.title = nm('Selecionar a peça no Corel');
      peca.appendChild(el('span', 'body-sm', p.rotulo + ': ' + p.motivo));
      peca.addEventListener('click', function () { pedirCatalogo('selecionar', { ids: [p.id] }); });
      var campo = el('select', 'campo');
      campo.setAttribute('aria-label', 'Material de ' + p.rotulo);
      [{ cor: '', nome: 'Não mexer' }].concat(d.tabela).forEach(function (m) {
        var o = el('option', '', m.cor ? m.nome + ' (' + m.cor + ')' : m.nome);
        o.value = m.cor;
        campo.appendChild(o);
      });
      campo.value = p.sugerido;
      escolhasMateriais[p.id] = p.sugerido;
      campo.addEventListener('change', function () { escolhasMateriais[p.id] = campo.value; });
      linha.appendChild(peca);
      linha.appendChild(campo);
      lista.appendChild(linha);
    });
    lista.hidden = !lista.childNodes.length;
    $('btn-cat-aplicar').disabled = lista.hidden;
  }
  function mostrarRegras(d) {
    var lista = $('lista-cat-regras');
    lista.textContent = '';
    (d.regras || []).forEach(function (r) {
      linhaCatalogo(lista, r.texto + ' (clique para apagar)', 'ok', function () {
        perguntarEscolha('Regras aprendidas', 'Apagar a regra: ' + r.texto + '?', [
          { rotulo: 'Cancelar', valor: false },
          { rotulo: 'Apagar', valor: true, principal: true }
        ], function (sim) { if (sim) pedirCatalogo('apagar_regra', { tipo: r.tipo, valor: r.valor }); });
      });
    });
    lista.hidden = !lista.childNodes.length;
    $('st-cat').textContent = d.mensagem || '';
  }
  // o relatório: à vista quando deu certo; na falha vem recolhido em 'Ver detalhes' (a mensagem curta já diz o que fazer)
  function mostrarLogCatalogo(linhas, falhou) {
    $('txt-cat-log').textContent = (linhas || []).join('\n');
    $('det-cat-log').hidden = !(linhas || []).length;
    $('det-cat-log').open = !falhou;
  }
  // cores das chapas trocadas à mão na prévia ('' = automática); valem só para o troféu desta prévia
  var coresTroca = { interna: '', externa: '' };
  function camposDeCor(cores) {
    return (cores || []).map(function (c) {
      var linha = el('div', 'cor-chapa');
      var rotulo = el('label', 'cor-chapa');
      var campo = el('input');
      campo.type = 'color';
      campo.value = c.hex;
      campo.title = 'Trocar a cor à mão: a prévia é refeita';
      campo.addEventListener('change', function () { fecharEscolha({ chapa: c.chapa, cor: campo.value }); });
      rotulo.appendChild(campo);
      rotulo.appendChild(el('span', 'body-sm', c.nome + (c.manual ? ' (à mão)' : ' (automática)')));
      linha.appendChild(rotulo);
      if (c.manual) {
        var auto = el('button', 'botao botao-secundario botao-mini', 'Automática');
        auto.type = 'button';
        auto.addEventListener('click', function () { fecharEscolha({ chapa: c.chapa, cor: '' }); });
        linha.appendChild(auto);
      }
      return linha;
    });
  }
  // 'Tirar base em perspectiva': primeiro a prévia (nada muda, só seleciona), depois a confirmação e aí a troca
  function mostrarTrocaDeBase(d) {
    if (d.ok && d.conferencia) mostrarConferencia(d.conferencia);
    if (d.ok && d.acao === 'base_trocar_aplicar') baseTirada(d);
    mostrarLogCatalogo(d.linhas, !d.ok && !d.confirmar);
    $('st-cat').textContent = d.mensagem || '';
    if (!d.confirmar) return;
    function responder(valor) {
      if (valor === 'reta' || valor === 'redonda') {      // outra forma: refaz a prévia
        $('sel-cat-troca-forma').value = valor;
        resumirAutomatico();
        previaTrocaDeBase();
      } else if (valor && valor.chapa) {                  // outra cor: refaz a prévia
        coresTroca[valor.chapa] = valor.cor;
        previaTrocaDeBase();
      } else if (valor) pedirCatalogo('base_trocar_aplicar', valor === true ? {} : { existente: valor });
      else $('st-cat').textContent = 'Cancelado: nada foi mudado no desenho.';
    }
    if (d.confirmar === 'existe') { perguntarExiste(d, responder); return; }
    if (!d.ok) return;
    perguntarEscolha('Tirar base em perspectiva', d.texto, [
      { rotulo: 'Cancelar', valor: false },
      d.forma === 'redonda' ? { rotulo: 'Usar retangular', valor: 'reta' } : { rotulo: 'Usar redonda', valor: 'redonda' },
      { rotulo: 'Tirar a base', valor: true, principal: true }
    ], responder, camposDeCor(d.cores));
  }
  function perguntarExiste(d, responder, titulo) {
    perguntarEscolha(titulo || 'Tirar base em perspectiva', d.mensagem, [
      { rotulo: 'Cancelar', valor: false },
      { rotulo: 'Substituir', valor: 'substituir' },
      { rotulo: 'Gravar com outro nome', valor: 'outro_nome', principal: true }
    ], responder);
  }
  // a base saiu: o aviso muda e, se saiu um CDR novo, é ele o documento aberto
  function baseTirada(d) {
    mostrarEstadoBase('real');
    if (d.documento !== undefined && documentoCatalogo !== null) documentoCatalogo = d.documento;
  }
  function previaTrocaDeBase() {
    pedirCatalogo('base_trocar', Object.assign(opcoesTroca(), { dpi: $('in-dpi').value, modo_cor: $('sel-modo-cor').value }));
  }
  function mostrarCatalogo(d) {
    $('st-cat-bases').textContent = '';
    if (d.acao === 'faltam' || d.acao === 'pasta') { mostrarFaltam(d); return; }
    if (d.acao === 'fazer_tudo') { mostrarTudo(d); return; }
    if ((d.acao === 'regras' || d.acao === 'apagar_regra') && d.ok) { mostrarRegras(d); return; }
    if (d.acao === 'base_agora') {
      if (d.ok) { mostrarConferencia(d.conferencia); mostrarLogCatalogo(d.linhas); }
      $('st-cat').textContent = d.mensagem || '';
      return;
    }
    if (d.acao === 'base_trocar_cancelar') { $('st-cat').textContent = d.mensagem || ''; return; }
    if (d.acao === 'base_trocar' || d.acao === 'base_trocar_aplicar') { mostrarTrocaDeBase(d); return; }
    if (d.acao.indexOf('base_') === 0) {
      mostrarBases(d);
      if (d.acao === 'base_medir' && d.ok) $('in-cat-base-medida').value = '';
      $('st-cat').textContent = '';
      $('st-cat-bases').textContent = d.mensagem || '';       // junto dos botões que o usuário acabou de usar
      return;
    }
    var falhou = d.acao === 'exportar' && !d.ok && !d.confirmar;
    if (d.acao === 'sugerir') { mostrarMateriais(d); mostrarLogCatalogo(d.linhas); }
    if ((d.acao === 'aplicar_materiais' || d.acao === 'descartar_previa') && d.ok) {
      limparMateriais();
      mostrarConferencia(d.conferencia);
      mostrarLogCatalogo(d.linhas);
    }
    if (d.acao === 'conferir' && d.ok) { mostrarConferencia(d); return; }
    if (d.acao === 'cartao' && d.ok) {
      documentoCatalogo = d.documento || '';
      preencherTrofeu(d);
      dizerTudo('');
      $('luz-catalogo').className = 'luz';
      $('lista-cat-avisos').hidden = true;
      mostrarLogCatalogo([]);
      limparMateriais();
    }
    if (d.acao === 'limpar' && d.ok) {
      mostrarConferencia(d.conferencia);
      mostrarLogCatalogo(d.linhas);
    }
    if (d.acao === 'exportar') {
      if ((d.linhas || []).length || falhou) mostrarLogCatalogo(d.linhas, falhou);
      if (d.conferencia) mostrarConferencia(d.conferencia);
      if (d.falta && !$('lista-cat-faltam').hidden) mostrarFaltam(d.falta);
      if (d.base_tirada) baseTirada(d);
    }
    if ((d.diagnostico || []).length) mostrarLogCatalogo((d.linhas || []).concat(d.diagnostico), falhou);
    $('st-cat').textContent = d.mensagem || '';
    if (d.acao === 'exportar' && d.confirmar === 'base_perspectiva') {
      mostrarEstadoBase('encontrada');
      mostrarPreviaExportar(d);
    } else if (d.acao === 'exportar' && d.confirmar === 'existe') {
      perguntarExiste(d, function (valor) {
        if (!valor) { cancelarExportar(d); return; }
        d.pedido.existente = valor;
        exportarCatalogo(d.pedido);
      });
    } else if (d.acao === 'exportar' && d.confirmar) {
      var campo = { vermelho: 'aceitar_vermelho', base: 'aceitar_base' }[d.confirmar] || 'sobrescrever';
      var rotulo = { vermelho: 'Exportar mesmo assim', base: 'Exportar com a base' }[d.confirmar] || 'Sobrescrever';
      perguntarEscolha('Enviar ao catálogo', d.mensagem, [
        { rotulo: 'Cancelar', valor: false },
        { rotulo: rotulo, valor: true, principal: true }
      ], function (sim) {
        if (!sim) { cancelarExportar(d); return; }
        d.pedido[campo] = true;
        exportarCatalogo(d.pedido);
      });
    }
  }
  function ligarCatalogo() {
    Array.prototype.forEach.call(gruposCatalogo(), function (g) {
      // clique ou Enter/Espaço no título (o 'open' só muda depois do clique)
      g.querySelector('summary').addEventListener('click', function () {
        setTimeout(function () {
          estado.gruposCatalogo[g.dataset.grupoCat] = g.open;
          chamar('guardar_opcoes', { grupos_catalogo: estado.gruposCatalogo });
        }, 0);
      });
    });
    ligar('btn-cat-base-ir', function () {
      abrirGrupo('corrigir');
      $('btn-cat-base-agora').focus();
      $('btn-cat-base-agora').scrollIntoView({ block: 'nearest' });
    });
    ligar('btn-cat-tudo', pedirTudo);
    ligar('btn-cat-ler', function () { pedirCatalogo('cartao'); });
    ligar('btn-cat-conferir', function () { pedirCatalogo('conferir'); });
    ligar('btn-cat-limpar', function () { pedirCatalogo('limpar', opcoesBitmap()); });
    ligar('btn-cat-ignorar', function () { pedirCatalogo('ignorar'); });
    ligar('btn-cat-base-salvar', salvarBase);
    ligar('btn-cat-base-excluir', function () { pedirCatalogo('base_excluir', { nome: baseNoEditor }); });
    ligar('btn-cat-base-duplicar', function () { pedirCatalogo('base_duplicar', { nome: baseNoEditor }); });
    ligar('btn-cat-base-renomear', function () {
      pedirCatalogo('base_renomear', { nome: baseNoEditor, novo: $('in-cat-base-nome').value });
    });
    ligar('btn-cat-base-agora', function () { pedirCatalogo('base_agora'); });
    ligar('btn-cat-base-trocar', function () {
      coresTroca = { interna: '', externa: '' };
      previaTrocaDeBase();
    });
    ligar('btn-cat-troca-pasta', function () {
      chamar('base_trocar_escolher_pasta').then(function (r) { if (r && r.pasta) $('in-cat-troca-pasta').value = r.pasta; });
    });
    ligar('btn-cat-base-medir', function () { pedirCatalogo('base_medir', { nome: $('in-cat-base-medida').value }); });
    $('ck-cat-base-padrao').addEventListener('change', function () {
      pedirCatalogo('base_padrao', { nome: baseNoEditor, marcar: $('ck-cat-base-padrao').checked });
    });
    $('sel-cat-base').addEventListener('change', function () {
      pedirCatalogo('base_escolher', { nome: $('sel-cat-base').value });
    });
    ligar('btn-cat-sugerir', function () { limparMateriais(); pedirCatalogo('sugerir'); });
    ligar('btn-cat-aplicar', function () { pedirCatalogo('aplicar_materiais', { escolhas: escolhasMateriais }); });
    ligar('btn-cat-descartar', function () { pedirCatalogo('descartar_previa'); });
    ligar('btn-cat-regras', function () {
      var lista = $('lista-cat-regras');
      if (!lista.hidden) { lista.hidden = true; return; }
      pedirCatalogo('regras');
    });
    ligar('btn-cat-exportar', function () {
      coresTroca = { interna: '', externa: '' };
      exportarCatalogo();
    });
    $('ck-cat-base-exportar').addEventListener('change', function () {
      resumirAutomatico();
      chamar('guardar_opcoes', { procurar_base_exportar: $('ck-cat-base-exportar').checked });
    });
    ligar('btn-cat-faltam', function () { pedirCatalogo('faltam'); });
    ligar('btn-cat-pasta', function () { chamar('catalogo_escolher_pasta'); });
  }

  // ------------------------------------------------------------------ log de tempo ao vivo (aba LOG)
  var linhasLog = [];
  var MAX_LINHAS_LOG = 2000;      // a tela guarda só as últimas; o arquivo logs/tempo-*.log tem tudo
  function pintarLog() {
    var caixa = $('txt-log');
    if (!caixa) return;
    var noFim = caixa.scrollTop + caixa.clientHeight >= caixa.scrollHeight - 24;
    caixa.textContent = linhasLog.join('\n');
    if (noFim) caixa.scrollTop = caixa.scrollHeight;
  }
  function logLinhas(linhas, arquivo) {
    Array.prototype.push.apply(linhasLog, linhas);
    if (linhasLog.length > MAX_LINHAS_LOG) linhasLog.splice(0, linhasLog.length - MAX_LINHAS_LOG);
    if (arquivo) $('txt-log-arquivo').textContent = 'Arquivo desta execução: ' + arquivo;
    pintarLog();
    if (document.body.getAttribute('data-aba-ativa') !== 'log') $('aba-log').classList.add('novo');
  }
  function logInicio(arquivo) {
    linhasLog = [];
    pintarLog();
    $('txt-log-arquivo').textContent = 'Arquivo desta execução: ' + (arquivo || '(não foi possível gravar o arquivo)');
  }
  function ligarLog() {
    ligar('btn-log-pasta', function () { chamar('log_abrir_pasta'); });
    ligar('btn-log-copiar', function () {
      chamar('log_copiar').then(function (r) { if (r && r.mensagem) mensagem(r.mensagem); });
    });
    ligar('btn-log-limpar', function () { linhasLog = []; pintarLog(); });
    $('ck-log-detalhado').addEventListener('change', function () {
      chamar('log_nivel', $('ck-log-detalhado').checked ? 'detalhado' : 'normal');
    });
    // ao abrir (ou se o programa recarregar a página), recupera o que já foi gravado nesta sessão
    chamar('log_estado').then(function (r) {
      if (!r) return;
      $('ck-log-detalhado').checked = r.nivel !== 'normal';
      if (r.linhas && r.linhas.length) { linhasLog = r.linhas.slice(-MAX_LINHAS_LOG); pintarLog(); }
      if (r.arquivo) $('txt-log-arquivo').textContent = 'Arquivo desta execução: ' + r.arquivo;
    });
  }

  // ------------------------------------------------------------------ eventos do Python
  window.pathDraw = {
    evento: function (d) {
      try {
        if (d.tipo === 'log') { logLinhas(d.linhas || [], d.arquivo); return; }
        if (d.tipo === 'log_inicio') { logInicio(d.arquivo); return; }
        if (d.tipo === 'versao') $('txt-versao').textContent = d.texto;
        else if (d.tipo === 'mensagem') mensagem(d.texto);
        else if (d.tipo === 'ocupado') {
          if (d.faixa === 'corel') ocupadoCorel(d.ativo, d.texto);
        } else if (d.tipo === 'motor') {
          aplicarMotor(d);
        } else if (d.tipo === 'corel') {
          if (d.motor) aplicarMotor(d.motor);
          mostrarCorel(d.estado);
          receberTamanhos(d);
        } else if (d.tipo === 'tamanhos') {
          receberTamanhos(d);     // a página atual foi lida de novo ao simular/encaixar
        } else if (d.tipo === 'progresso') progresso(d.fracao, d.texto, d.cancelavel);
        else if (d.tipo === 'pecas') mostrarPecas(d);
        else if (d.tipo === 'resultado') mostrarResultado(d);
        else if (d.tipo === 'acabamento') mostrarAcabamento(d);
        else if (d.tipo === 'catalogo') { mostrarCatalogo(d); revelarCatalogo(d); }
        else if (d.tipo === 'base_perspectiva') mostrarEstadoBase(d.estado);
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

  function ligarFundoTranslucido() {
    var ponte = api();
    if (!ponte || typeof ponte.ativar_fundo_translucido !== 'function') return;
    // sem chamar(): se falhar, só fica a cor sólida (sem aviso)
    ponte.ativar_fundo_translucido().then(function (r) {
      document.documentElement.classList.toggle('translucido', !!(r && r.ok));
    }).catch(function () { document.documentElement.classList.remove('translucido'); });
  }

  function iniciar() {
    if (inicio) return;
    inicio = {};
    chamar('estado_inicial').then(function (e) {
      inicio = e;
      document.title = e.nome_app;
      if (e.icone) { $('logo').src = e.icone; $('logo').hidden = false; }
      if (e.cores_pecas && e.cores_pecas.length) estado.cores = e.cores_pecas;
      carregarOpcoes(e.opcoes);
      carregarLayout(e.opcoes);
      receberTamanhos(e, e.selecionado);
      var t = itemTamanho(estado.selecionado);
      if (t && t.tipo === 'personalizado') { $('in-largura').value = fmt(t.largura); $('in-altura').value = fmt(t.altura); }
      marcarSelecionado();
      aviso('st-tamanho', textoTamanho(), '');
      receberPredef(e.predefinicoes || {});
      mostrarBases(e.bases);
      aplicarMotor(e.motor);
      guardar();     // confere se as opções abertas ainda são as da predefinição (marca "alterada")
      if (e.aviso_config) mensagem(e.aviso_config);
      if (e.avisos_launcher) mensagem(e.avisos_launcher);
      chamar('verificar_tudo');
      // fundo translúcido (Acrylic do Windows 11): só se o Python conseguiu ligar o efeito; senão a
      // cor sólida continua (Windows 10, transparência desligada, erro)
      setTimeout(ligarFundoTranslucido, 600);
    });
  }

  // Abas do topo: ENCAIXE e SVG mostram cada uma só o que é dela (o CSS esconde pelo data-aba)
  function trocarAba(nome) {
    document.body.setAttribute('data-aba-ativa', nome);
    Array.prototype.forEach.call(document.querySelectorAll('[data-aba-botao]'), function (b) {
      var ativa = b.getAttribute('data-aba-botao') === nome;
      b.classList.toggle('ativa', ativa);
      b.setAttribute('aria-selected', ativa ? 'true' : 'false');
    });
    if (nome === 'log') { $('aba-log').classList.remove('novo'); pintarLog(); }
  }

  document.addEventListener('DOMContentLoaded', function () {
    ligar('aba-encaixe', function () { trocarAba('encaixe'); });
    ligar('aba-svg', function () { trocarAba('svg'); });
    ligar('aba-log', function () { trocarAba('log'); });
    ligarLog();
    ligar('btn-corel', function () { chamar('atualizar_corel'); });
    $('sel-motor').addEventListener('change', escolherMotor);
    ligar('btn-ler-pecas', function () { lerPecas(true); });
    ligar('btn-agrupar', alternarAgrupar);
    ligar('btn-aplicar-todas', aplicarATodas);
    ligar('btn-adesivo', function () { acabamento('organizar_adesivo'); });
    ligar('btn-svg', function () { acabamento('preparar_svg'); });
    ligarCatalogo();
    $('in-qtd-todas').addEventListener('keydown', function (ev) { if (ev.key === 'Enter') { ev.preventDefault(); aplicarATodas(); } });
    ligar('btn-salvar-tamanho', salvarTamanho);
    $('sel-predef').addEventListener('change', function () { aplicarPredef($('sel-predef').value); });
    ligar('btn-predef-salvar', salvarPredef);
    ligar('btn-predef-como', salvarPredefComo);
    ligar('btn-predef-renomear', renomearPredef);
    ligar('btn-predef-excluir', excluirPredef);
    ligar('btn-predef-exportar', exportarPredef);
    ligar('btn-predef-importar', importarPredef);
    ligar('btn-nome-ok',function () { fecharNome(true); });
    ligar('btn-nome-cancelar', function () { fecharNome(false); });
    ['in-dpi', 'in-limite-mdf6'].forEach(function (id) { $(id).addEventListener('input', guardar); });
    ['sel-modo-cor', 'ck-regras-antigas'].forEach(function (id) { $(id).addEventListener('change', guardar); });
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
    ['ck-rotacao', 'ck-ajustar', 'ck-separar-grupos', 'ck-separar-paginas', 'ck-marcar-sobra',
      'ck-centralizar-h', 'ck-centralizar-v'].forEach(function (id) { $(id).addEventListener('change', guardar); });
    $('in-nome').addEventListener('keydown', function (ev) { if (ev.key === 'Enter') { ev.preventDefault(); salvarTamanho(); } });
    Array.prototype.forEach.call(document.querySelectorAll('.segmento'), function (b) {
      b.addEventListener('click', function () {
        if (b.dataset.texto) definirEscolha(b.dataset.grupo, b.dataset.valor);
        else definirSegmento(b.dataset.grupo, b.dataset.valor === '1');
        guardar();
      });
    });
    // qualquer mudança na barra atualiza os estados dependentes e os resumos dos passos (os
    // ouvintes acima, no próprio controle, rodam antes deste, que está no ancestral)
    ['input', 'change', 'click'].forEach(function (tipo) {
      $('barra-lateral').addEventListener(tipo, function () { atualizarDependentes(); });
    });
    ligar('btn-barra', alternarBarra);
    $('fundo-barra').addEventListener('click', fecharPainel);
    Array.prototype.forEach.call(secoes(), function (secao) {
      secao.querySelector('.secao-alternar').addEventListener('click', function (ev) {
        ev.preventDefault();
        var antes = secao.offsetHeight;
        definirSecao(secao, secao.classList.contains('fechada'));
        animarAltura(secao, antes);   // só visual: o estado já mudou
        guardarLayout();
      });
    });
    // na faixa recolhida do Corel, clicar no texto do estado também abre a seção
    $('txt-resumo-corel').addEventListener('click', function () { $('cartao-corel').querySelector('.secao-alternar').click(); });
    if (mqEstreita) {
      var mudouLargura = function () { estado.painelAberto = false; mostrarBarra(); };
      if (mqEstreita.addEventListener) mqEstreita.addEventListener('change', mudouLargura);
      else if (mqEstreita.addListener) mqEstreita.addListener(mudouLargura);
    }
    mostrarBarra();
    document.addEventListener('keydown', function (ev) {
      if (!$('janela-escolha').hidden) {
        if (ev.key === 'Escape') { ev.preventDefault(); fecharEscolha(null); }
        return;
      }
      if (!$('janela-nome').hidden) {
        if (ev.key === 'Escape') fecharNome(false);
        else if (ev.key === 'Enter') { ev.preventDefault(); fecharNome(true); }
        return;
      }
      if ($('janela-aviso').hidden) {
        if (ev.key === 'Escape' && fecharPainel()) ev.preventDefault();
        return;
      }
      if (ev.key === 'Escape') fecharModal(false);
      else if (ev.key === 'Enter') { ev.preventDefault(); fecharModal(true); }
    });
    var ponte = api();
    if (ponte && typeof ponte.estado_inicial === 'function') iniciar();
  });

  window.addEventListener('pywebviewready', iniciar);
})();
