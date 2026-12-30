/* PathDraw — launcher no visual do app.
   Os botões chamam a ApiLauncher do launcher_web.py (window.pywebview.api.<método>) pela função
   chamar('<método>'). As tarefas rodam no Python numa thread; o resultado chega por
   window.pdLauncher.evento({...}) (evaluate_js). */
(function () {
  'use strict';

  var $ = function (id) { return document.getElementById(id); };
  var inicio = null;
  var fila = [];                  // avisos esperando a vez (um modal por vez)

  function api() {
    return window.pywebview && window.pywebview.api;
  }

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

  function chamar(metodo, valor) {
    var ponte = api();
    if (!ponte || typeof ponte[metodo] !== 'function') {
      return Promise.reject(new Error('a ponte com o Python não tem o método ' + metodo));
    }
    return (valor === undefined ? ponte[metodo]() : ponte[metodo](valor)).catch(function (erro) {
      registrarErro('erro ao chamar ' + metodo, erro);
      mensagem('Erro ao chamar ' + metodo + ': ' + textoErro(erro));
      return new Promise(function () {});
    });
  }

  window.addEventListener('error', function (ev) { registrarErro('erro de JavaScript', ev.error || ev.message); });
  window.addEventListener('unhandledrejection', function (ev) { registrarErro('promessa sem tratamento', ev.reason); });

  // ------------------------------------------------------------------ "Ver detalhes" recolhido
  // O texto longo (diagnóstico, erro do pip, traceback) nunca aparece solto: fica aqui, fechado, com rolagem e
  // "Copiar". Criado na primeira vez, logo depois do elemento `depois`; sem texto, some.
  function copiar(pre, botao) {
    var s = window.getSelection();
    s.selectAllChildren(pre);
    var ok = false;
    try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    if (ok) s.removeAllRanges();
    botao.textContent = ok ? 'Copiado' : 'Use Ctrl+C';     // não copiou: o texto fica selecionado
  }

  function porDetalhes(id, depois, texto) {
    var bloco = $(id);
    texto = String(texto || '');
    if (!bloco) {
      if (!texto) return;
      bloco = document.createElement('details');
      bloco.id = id;
      bloco.className = 'mais-launcher';
      var titulo = document.createElement('summary');
      titulo.className = 'body-sm';
      titulo.textContent = 'Ver detalhes';
      var pre = document.createElement('pre');
      pre.className = 'relatorio mono-sm';
      pre.tabIndex = 0;
      var botao = document.createElement('button');
      botao.type = 'button';
      botao.className = 'botao botao-secundario botao-mini';
      botao.addEventListener('click', function () { copiar(pre, botao); });
      bloco.appendChild(titulo);
      bloco.appendChild(pre);
      bloco.appendChild(botao);
      depois.parentNode.insertBefore(bloco, depois.nextSibling);
    }
    bloco.querySelector('pre').textContent = texto;
    bloco.querySelector('button').textContent = 'Copiar';
    bloco.hidden = !texto;
    if (!texto) bloco.open = false;
  }

  // ------------------------------------------------------------------ modal (confirmação e erro)
  function modal(titulo, texto, tipo, aoSim, detalhes) {
    fila.push({ titulo: titulo, texto: texto, tipo: tipo || 'aviso', aoSim: aoSim || null, detalhes: detalhes || '' });
    if (fila.length === 1) abrirModal();
  }

  function abrirModal() {
    var a = fila[0];
    if (!a) return;
    var caixa = document.querySelector('.modal-aviso');
    caixa.classList.remove('tipo-aviso', 'tipo-erro', 'tipo-info');
    caixa.classList.add('tipo-' + a.tipo);
    var icone = $('aviso-icone');
    icone.querySelector('use').setAttribute('href', a.tipo === 'erro' ? '#i-erro' : '#i-aviso');
    icone.setAttribute('class', 'ic ic-titulo ' + (a.tipo === 'erro' ? 'erro' : 'aviso'));
    $('aviso-titulo').textContent = a.titulo;
    $('aviso-mensagem').textContent = a.texto;
    porDetalhes('det-aviso', $('aviso-mensagem'), a.detalhes);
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

  // ------------------------------------------------------------------ tela
  var ROTULOS = { atualizacao: 'st-atualizacao', dependencias: 'st-dependencias', corel: 'st-corel',
                  tracedraw: 'st-tracedraw', logs: 'st-logs' };
  var BOTOES = { atualizar: 'btn-atualizar', abrir: 'btn-abrir' };

  function status(cartao, texto, ok, extra) {
    var el = $(ROTULOS[cartao]);
    if (!el) return;
    var andamento = ok === null || ok === undefined;
    var icone = andamento ? '' : (ok ? '✅ ' : '⚠ ');
    el.textContent = icone + texto;
    el.classList.remove('suave', 'sucesso', 'aviso');
    el.classList.add(andamento ? 'suave' : (ok ? 'sucesso' : 'aviso'));
    porDetalhes('det-' + cartao, el, extra.detalhes);
    // o que está fazendo agora (neutro = só informação, ex.: "Instalado e fechado.")
    if (andamento && !extra.neutro && detalhes.trabalhando) $('txt-tarefa').textContent = texto;
    if (cartao === 'tracedraw') {
      $('btn-tracedraw-abrir').hidden = !extra.pode_abrir;
      $('ck-tracedraw-junto').checked = extra.abrir_junto !== false;
    }
  }

  // ------------------------------------------------------------------ bloco de detalhes
  // Aparece enquanto o launcher trabalha (evento 'ocupado') e some quando termina. Se a tarefa
  // escreveu alguma mensagem (resultado da atualização, erro do pip...), ele fica na tela até o
  // usuário clicar em "Ocultar", para dar tempo de ler.
  var detalhes = { trabalhando: false, novas: false, sumir: null, longos: [] };
  var ESPERA_SUMIR_MS = 1200;

  function mostrarDetalhes() {
    if (detalhes.sumir) { clearTimeout(detalhes.sumir); detalhes.sumir = null; }
    $('bloco-detalhes').hidden = false;
  }

  function ocultarDetalhes() {
    if (detalhes.sumir) { clearTimeout(detalhes.sumir); detalhes.sumir = null; }
    detalhes.novas = false;
    $('bloco-detalhes').hidden = true;
  }

  function ocupado(ativo) {
    detalhes.trabalhando = !!ativo;
    $('bloco-detalhes').classList.toggle('trabalhando', detalhes.trabalhando);
    if (detalhes.trabalhando) {
      detalhes.novas = false;
      $('txt-tarefa').textContent = 'Trabalhando...';
      mostrarDetalhes();
      return;
    }
    $('txt-tarefa').textContent = 'Concluído.';
    if (!detalhes.novas) {
      detalhes.sumir = setTimeout(function () { detalhes.sumir = null; $('bloco-detalhes').hidden = true; }, ESPERA_SUMIR_MS);
    }
  }

  function mensagem(texto, longo) {
    var pre = $('txt-mensagens');
    if (longo) {
      detalhes.longos.push(longo);
      porDetalhes('det-mensagens', pre, detalhes.longos.join('\n\n'));
    }
    pre.textContent += String(texto).replace(/\s+$/, '') + '\n';
    pre.hidden = false;
    detalhes.novas = true;
    if (!detalhes.trabalhando) $('txt-tarefa').textContent = 'Detalhes';
    mostrarDetalhes();
    pre.scrollTop = pre.scrollHeight;
  }

  function ajustarLogo() {
    if (!inicio || !inicio.logos) return;
    var img = $('logo-cabecalho');
    var largo = window.innerWidth >= inicio.limite_logo;
    var fonte = largo ? (inicio.logos.largo || inicio.logos.normal) : (inicio.logos.normal || inicio.logos.largo);
    if (!fonte) { img.hidden = true; $('nome-app').hidden = false; return; }
    if (img.getAttribute('src') !== fonte) img.setAttribute('src', fonte);
    img.classList.toggle('largo', largo && !!inicio.logos.largo);
    img.hidden = false;
    $('nome-app').hidden = false;       // o PathDraw tem só o ícone: o nome fica ao lado dele
  }

  window.pdLauncher = {
    evento: function (d) {
      try {
        if (d.tipo === 'status') {
          status(d.cartao, d.texto, d.ok, d);
        } else if (d.tipo === 'versao') {
          $('txt-versao').textContent = d.texto;
        } else if (d.tipo === 'botao') {
          var b = $(BOTOES[d.botao]);
          if (b) {
            b.disabled = !d.ativo;
            if (d.texto) b.textContent = d.texto;
          }
        } else if (d.tipo === 'mensagem') {
          mensagem(d.texto, d.detalhes);
        } else if (d.tipo === 'ocupado') {
          ocupado(d.ativo);
        } else if (d.tipo === 'erro') {
          modal(d.titulo, d.mensagem, 'erro', null, d.detalhes);
        }
      } catch (e) {
        registrarErro('erro ao mostrar evento do launcher', e);
      }
      return true;
    }
  };

  function clicarAtualizar() {
    chamar('pode_atualizar').then(function (r) {
      if (!r.ok) return;
      modal('Atualizar', inicio ? inicio.pergunta_atualizar : 'Baixar a versão nova do GitHub agora?', 'aviso',
            function () { chamar('atualizar'); });
    });
  }

  function ligar(id, funcao) {
    $(id).addEventListener('click', function (ev) { ev.preventDefault(); funcao(); });
  }

  function iniciar() {
    if (inicio) return;
    inicio = {};
    chamar('estado_inicial').then(function (e) {
      inicio = e;
      document.title = e.nome_app + ' - Launcher';
      $('nome-app').textContent = e.nome_app;
      $('logo-cabecalho').alt = e.nome_app;
      $('btn-abrir').textContent = e.texto_abrir;
      $('ck-tracedraw-junto').checked = e.abrir_junto !== false;
      ajustarLogo();
      chamar('verificar_tudo');
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    ligar('btn-atualizar', clicarAtualizar);
    ligar('btn-procurar', function () { chamar('procurar_atualizacao'); });
    ligar('btn-instalar', function () { chamar('instalar_dependencias'); });
    ligar('btn-corel', function () { chamar('conferir_corel'); });
    ligar('btn-tracedraw', function () { chamar('conferir_tracedraw'); });
    ligar('btn-tracedraw-pasta', function () { chamar('indicar_pasta_tracedraw'); });
    ligar('btn-tracedraw-abrir', function () { chamar('abrir_tracedraw'); });
    $('ck-tracedraw-junto').addEventListener('change', function () {
      var ck = this;
      chamar('guardar_abrir_junto', ck.checked).then(function (r) { if (!r.ok) ck.checked = !ck.checked; });
    });
    ligar('btn-pasta-logs', function () { chamar('abrir_pasta_logs'); });
    ligar('btn-enviar-logs', function () { chamar('enviar_logs'); });
    ligar('btn-abrir', function () { $('btn-abrir').disabled = true; chamar('abrir_app'); });
    ligar('btn-ocultar-detalhes', ocultarDetalhes);
    ligar('btn-aviso-ok', function () { fecharModal(true); });
    ligar('btn-aviso-nao', function () { fecharModal(false); });
    document.addEventListener('keydown', function (ev) {
      if ($('janela-aviso').hidden) return;
      if (ev.key === 'Escape') fecharModal(false);
      else if (ev.key === 'Enter' && !(ev.target.closest && ev.target.closest('.mais-launcher'))) {
        ev.preventDefault();
        fecharModal(true);
      }
    });
    window.addEventListener('resize', ajustarLogo);
    var ponte = api();
    if (ponte && typeof ponte.estado_inicial === 'function') iniciar();
  });

  window.addEventListener('pywebviewready', iniciar);
})();
