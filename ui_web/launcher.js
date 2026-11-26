/* Trace-Draw — o launcher: mostra as etapas (atualização, dependências, abrir o programa) que o
   launcher.py faz sozinho. Os botões chamam a Api do launcher_web.py (window.pywebview.api) pela
   função chamar('<método>'); o andamento chega por window.traceDraw.evento({...}). */
(function () {
  'use strict';

  var $ = function (id) { return document.getElementById(id); };
  var inicio = null;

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
    var ponte = api();
    if (!ponte || typeof ponte[metodo] !== 'function') {
      return Promise.reject(new Error('a ponte com o Python não tem o método ' + metodo));
    }
    return ponte[metodo]().catch(function (erro) {
      registrarErro('erro ao chamar ' + metodo, erro);
      mensagem('Erro ao chamar ' + metodo + ': ' + textoErro(erro));
      return new Promise(function () {});
    });
  }

  window.addEventListener('error', function (ev) { registrarErro('erro de JavaScript', ev.error || ev.message); });
  window.addEventListener('unhandledrejection', function (ev) { registrarErro('promessa sem tratamento', ev.reason); });

  function el(tag, classe, texto) {
    var e = document.createElement(tag);
    if (classe) e.className = classe;
    if (texto !== undefined && texto !== null) e.textContent = texto;
    return e;
  }

  // ------------------------------------------------------------------ etapas
  var CLASSES = { andamento: 'suave', ok: 'sucesso', aviso: 'aviso', erro: 'erro' };

  function desenharEtapas(etapas) {
    var lista = $('etapas');
    lista.textContent = '';
    etapas.forEach(function (e) {
      var linha = el('div', 'etapa');
      linha.id = 'etapa-' + e.id;
      var luz = el('span', 'luz');
      luz.setAttribute('aria-hidden', 'true');
      var pilha = el('div', 'pilha-xs');
      pilha.appendChild(el('p', 'label-md destaque', e.nome));
      pilha.appendChild(el('p', 'body-sm suave st-etapa', 'Aguarde...'));
      linha.appendChild(luz);
      linha.appendChild(pilha);
      lista.appendChild(linha);
    });
  }

  function etapa(id, texto, estadoEtapa) {
    var linha = document.getElementById('etapa-' + id);
    if (!linha) return;
    linha.querySelector('.luz').className = 'luz ' + (estadoEtapa === 'andamento' ? 'andamento' : estadoEtapa);
    var p = linha.querySelector('.st-etapa');
    p.textContent = texto;
    p.className = 'body-sm st-etapa ' + (CLASSES[estadoEtapa] || 'suave');
  }

  function mensagem(texto) {
    var pre = $('txt-mensagens');
    pre.textContent += String(texto).replace(/\s+$/, '') + '\n';
    $('bloco-detalhes').hidden = false;
    pre.scrollTop = pre.scrollHeight;
  }

  function botoes(visivel, abrir) {
    $('bloco-botoes').hidden = !visivel;
    $('btn-abrir').hidden = !abrir;
  }

  // ------------------------------------------------------------------ eventos do Python
  window.traceDraw = {
    evento: function (d) {
      try {
        if (d.tipo === 'etapa') etapa(d.etapa, d.texto, d.estado);
        else if (d.tipo === 'versao') $('txt-versao').textContent = d.texto;
        else if (d.tipo === 'mensagem') mensagem(d.texto);
        else if (d.tipo === 'botoes') botoes(d.visivel, d.abrir);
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
      desenharEtapas(e.etapas);
      chamar('iniciar');
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    ligar('btn-tentar', function () {
      $('txt-mensagens').textContent = '';
      $('bloco-detalhes').hidden = true;
      chamar('tentar_de_novo');
    });
    ligar('btn-abrir', function () { chamar('abrir_mesmo_assim'); });
    ligar('btn-pasta-logs', function () { chamar('abrir_pasta_logs'); });
    ligar('btn-fechar', function () { chamar('fechar'); });
    var ponte = api();
    if (ponte && typeof ponte.estado_inicial === 'function') iniciar();
  });

  window.addEventListener('pywebviewready', iniciar);
})();
