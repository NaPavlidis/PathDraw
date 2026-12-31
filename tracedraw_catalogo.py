"""'Enviar ao catálogo' e 'Material sugerido' no TraceDraw (Python puro + JS do run_script).

As MESMAS regras e saídas de servico_catalogo.py (Corel): conferência (catalogo/conferencia.py), ficha, destino,
materiais sugeridos/aprendidos (catalogo/materiais.py), base (catalogo/base.py). Só a ponte muda: cada etapa que
escreve é UM run_script (= um Ctrl+Z no TraceDraw). Diferenças, por falta no TraceDraw:
- a preparação (limpeza, gradientes, adesivo em bitmap, base) é um Ctrl+Z POR ETAPA (no Corel é um só);
- o adesivo em bitmap usa as pilhas do ADESIVOS (tracedraw_adesivo.pilhas_em_bitmap: molde + PNG + quadro);
- 'Ignorar seleção': o script não tem MoveToLayer; o objeto é refeito pelo PathData na camada oculta (mesmo
  preenchimento chapado e contorno) e o original sai. Texto, bitmap, PowerClip e símbolo: recusado com o motivo;
- 'Mostrar as opções de SVG do Corel' não existe (o TraceDraw exporta sem janela);
- metades (preenchimento + contorno separados) não são juntadas na limpeza: ficam e saem no log.
O caminho do documento vem da ferramenta `document_info` (campo 'file'); abrir .cdr = ferramenta `open`.
"""
from __future__ import annotations

import json
import os
import tempfile
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import registro_tempo as rt
import servico_catalogo as sc
import tracedraw_acabamento as tda
from catalogo import adesivos as cad, base as bases, caminhos, conferencia as cf, ficha, materiais as mt
from nesting import acabamento as ac

NOME_PREVIA = sc.corel_catalogo.NOME_PREVIA
NOME_CAMADA_FORA = sc.corel_catalogo.NOME_CAMADA_FORA
LARGURA_PREVIA_MM = 0.7
TOLERANCIA_BITMAP_MM = 0.1      # bitmap já com a caixa do recipiente = adesivo pronto (pulado)
MSG_SEM_JANELA = "O TraceDraw exporta sem a janela de opções de SVG (a opção foi ignorada)."
MSG_IGNORAR_TIPO = ("o TraceDraw não move objetos entre camadas pelo script: só curvas e formas simples podem "
                    "ir para a camada oculta (desagrupe ou converta em curvas: %s)")

JS_SELECIONAR = r"""
const IDS = %(ids)s; const ok = [];
IDS.forEach(i => { try { const s = new Shape(i); if (s.Type) ok.push(i); } catch (e) {} });
if (ok.length) new ShapeRange(ok).CreateSelection(); else ActiveDocument.ClearSelection();
print(JSON.stringify({n: ok.length}));
"""

# Limpeza: texto em curvas e apagar (invisíveis, linhas soltas). Um Ctrl+Z.
JS_LIMPAR = r"""
const P = %(p)s; const r = {curvas: [], apagados: [], erros: {}};
P.textos.forEach(i => { try { new Shape(i).ConvertToCurves(); r.curvas.push(i); } catch (e) { r.erros[i] = String(e); } });
P.apagar.forEach(i => { try { new Shape(i).Delete(); r.apagados.push(i); } catch (e) { r.erros[i] = String(e); } });
print(JSON.stringify(r));
"""

# Ignorar seleção: refaz pelo PathData na camada oculta e apaga o original. Um Ctrl+Z.
JS_IGNORAR = r"""
const P = %(p)s; const pg = ActivePage;
let cam = pg.Layers.Find(P.camada); if (!cam) cam = pg.CreateLayer(P.camada);
cam.Visible = true; const feitos = [];
try {
  P.ids.forEach(i => {
    const s = new Shape(i); const n = cam.CreatePath(s.PathData);
    try { if (s.Fill.Type === 'uniform') n.Fill.ApplyUniformFill(new Color(s.Fill.UniformColor.v)); else n.Fill.ApplyNoFill(); } catch (e) {}
    try { const w = s.Outline.Width || 0; if (w > 0) n.Outline.SetProperties(w, new Color(s.Outline.Color.v)); else n.Outline.SetProperties(0, new Color({model: 'rgb', r: 0, g: 0, b: 0})); } catch (e) {}
    n.Name = s.Name || ''; feitos.push(n.id); s.Delete();
  });
} finally { cam.Visible = false; }
print(JSON.stringify({n: feitos.length}));
"""

# Prévia dos materiais: cópias por cima, sem preenchimento, contorno na cor sugerida, nome NOME_PREVIA.
JS_PREVIA = r"""
const P = %(p)s; const erros = {}; let n = 0;
P.ops.forEach(o => {
  let d = null;
  try { d = new Shape(o.id).Duplicate(0, 0); d.Name = P.nome; if (d.Name !== P.nome) throw new Error('não consegui dar nome à cópia');
        d.Fill.ApplyNoFill(); d.Outline.SetProperties(P.largura, new Color(o.cor)); n++; }
  catch (e) { erros[o.id] = String(e); if (d) { try { d.Delete(); } catch (e2) {} } }
});
print(JSON.stringify({n: n, erros: erros}));
"""

JS_APAGAR = r"""
const IDS = %(ids)s; const erros = {}; let n = 0;
IDS.forEach(i => { try { new Shape(i).Delete(); n++; } catch (e) { erros[i] = String(e); } });
print(JSON.stringify({n: n, erros: erros}));
"""

# Aplicar materiais: apaga a prévia e pinta (gradiente achatado = fill chapado). Um Ctrl+Z.
JS_APLICAR = r"""
const P = %(p)s; const erros = {}; let n = 0;
P.apagar.forEach(i => { try { new Shape(i).Delete(); } catch (e) { erros['p' + i] = String(e); } });
P.ops.forEach(o => {
  try { const s = new Shape(o.id);
        if (o.fill) s.Fill.ApplyUniformFill(new Color(o.fill));
        if (o.stroke) s.Outline.SetProperties(Math.max(s.Outline.Width || 0, o.stroke.w), new Color(o.stroke.cor));
        n++; } catch (e) { erros[o.id] = String(e); }
});
print(JSON.stringify({n: n, erros: erros}));
"""


def _js(modelo: str, **valores: Any) -> str:
    return tda._js(modelo, **valores)


# ---------------------------------------------------------------- junção com o motor
def _com_td(acao: Callable[[Any], Dict[str, Any]], motor: Any) -> Dict[str, Any]:
    """Conecta na janela do TraceDraw e roda `acao(cliente)`. Todo erro vira mensagem clara (nunca exceção)."""
    try:
        with motor.na_thread():
            with rt.etapa("conectar ao TraceDraw"):
                ponte = motor.conectar()
            motor.cliente_recente = ponte.cliente      # a verificação da base, logo depois, não procura a conexão de novo
            return acao(ponte.cliente)
    except caminhos.ErroCatalogo as e:
        return {"ok": False, "mensagem": str(e)}
    except motor.Erro as e:
        return {"ok": False, "mensagem": str(e)}
    except Exception as e:       # nada sobe sem mensagem: o tipo vai ao log de tempo e ao log de erro (linha ERRO)
        rt.nota("EXCEÇÃO: %s: %s" % (type(e).__name__, e))
        return {"ok": False, "linhas": ["ERRO: %s: %s" % (type(e).__name__, e)],
                "mensagem": "O TraceDraw respondeu com erro (%s): %s. Se algo já tinha mudado no desenho, use Ctrl+Z "
                            "no TraceDraw (uma vez por etapa)." % (type(e).__name__, e)}


def _info(cliente: Any) -> Dict[str, Any]:
    with rt.com("MCP document_info"):
        try:
            return json.loads(cliente.ferramenta("document_info") or "{}")
        except ValueError:
            return {}


def _documento(info: Dict[str, Any]) -> str:
    nome = str(info.get("file") or "")
    return nome if os.path.dirname(nome.replace("\\", "/")) else ""


def _ler(cliente: Any) -> tda.Arvore:
    return tda.ler(cliente)


def _itens(arv: tda.Arvore) -> List[Any]:
    """Os itens da conferência, com 'linha' (segmento solto: sem altura ou sem largura, sem preenchimento)."""
    saida = []
    for it in tda.itens_conferencia(arv):
        o = arv.obj(it.ident)
        if not it.preenchido and min(float(o.get("w") or 0), float(o.get("h") or 0)) < 0.01:
            it.linha = True
        saida.append(it)
    return saida


def _previas(arv: tda.Arvore) -> List[int]:
    return [o["id"] for o in arv.folhas_da_pagina() if (o.get("nome") or "") == NOME_PREVIA]


def _sem_previas(arv: tda.Arvore) -> tda.Arvore:
    """A árvore sem as cópias de prévia (como `formas_da_pagina` no Corel)."""
    tirar = set(_previas(arv))
    if tirar:
        arv.topo = [i for i in arv.topo if i not in tirar]
    return arv


# ---------------------------------------------------------------- cartão, conferência, seleção
def cartao(pasta_programa: str, motor: Any) -> Dict[str, Any]:
    def acao(cliente: Any) -> Dict[str, Any]:
        with rt.etapa("catálogo: ler o documento"):
            info = _info(cliente)
            doc = _documento(info)
            d = caminhos.do_documento(doc)
            corpo = cf.corpo(_itens(_sem_previas(_ler(cliente))))
        avisos = []
        if not doc:
            avisos.append("O documento ainda não foi salvo: salve o .cdr na pasta do troféu.")
        elif caminhos.e_copia_de_seguranca(os.path.basename(doc.replace("\\", "/"))):
            avisos.append("Atenção: o documento aberto é uma cópia de segurança.")
        if doc and not caminhos.raiz_do_caminho(doc):
            avisos.append("O documento não está dentro de uma pasta CATALOGO.")
        if len(info.get("pages") or [1]) > 1:
            avisos.append("O documento tem várias páginas: só a página atual é conferida e exportada.")
        return {"ok": True, "mensagem": " ".join(avisos), "documento": doc, "titulo": str(info.get("title") or ""),
                "codigo": d["codigo"],
                "modalidade": d["modalidade"],
                "largura_mm": round(corpo.largura_mm, 1) if corpo else 0,
                "altura_mm": round(corpo.altura_mm, 1) if corpo else 0}
    return _com_td(acao, motor)


def conferir(motor: Any, base: Any = None) -> Dict[str, Any]:
    def acao(cliente: Any) -> Dict[str, Any]:
        with rt.etapa("catálogo: ler a página"):
            arv = _sem_previas(_ler(cliente))
        conf = cad.acrescentar(cf.conferir(_itens(arv), base_nome=base[0] if base else ""),
                               tda.avisos_de_adesivos(cliente, arv, fora=NOME_CAMADA_FORA))
        return dict(conf, ok=True, mensagem="")
    return _com_td(acao, motor)


def selecionar(ids: Any, motor: Any) -> Dict[str, Any]:
    def acao(cliente: Any) -> Dict[str, Any]:
        lista = []
        for i in ids or []:
            try:
                lista.append(int(i))
            except (TypeError, ValueError):
                pass
        with rt.etapa("catálogo: selecionar"):
            n = int((cliente.script_json(_js(JS_SELECIONAR, ids=lista)) or {}).get("n") or 0)
        return {"ok": n > 0, "mensagem": "%d peça(s) selecionada(s) no TraceDraw." % n if n else
                "Não achei a peça na página atual: confira de novo."}
    return _com_td(acao, motor)


def ignorar_selecao(motor: Any) -> Dict[str, Any]:
    def acao(cliente: Any) -> Dict[str, Any]:
        with rt.etapa("catálogo: ler a página"):
            arv = _ler(cliente)
        sel = [i for i in arv.selecao if i in arv.camada_de]
        if not sel:
            return {"ok": False, "mensagem": "Selecione no TraceDraw a base desenhada em perspectiva e clique de novo."}
        ruins = sorted({o.get("tipo") for o in (arv.obj(i) for i in sel)
                        if o.get("tipo") in (tda.TIPO_TEXTO, tda.TIPO_BITMAP, tda.TIPO_GRUPO, tda.TIPO_QUADRO, "Symbol",
                                             "Table") or o.get("quadro")})
        if ruins:
            return {"ok": False, "mensagem": "Não consegui tirar a seleção do SVG: " + MSG_IGNORAR_TIPO
                    % ", ".join(str(t) for t in ruins) + "."}
        with rt.etapa("catálogo: mover para a camada oculta"):
            n = int((cliente.script_json(_js(JS_IGNORAR, p={"ids": sel, "camada": NOME_CAMADA_FORA})) or {})
                    .get("n") or 0)
        return {"ok": n > 0, "mensagem": "%d objeto(s) movidos para a camada oculta '%s' (fora do SVG). Um Ctrl+Z "
                "desfaz." % (n, NOME_CAMADA_FORA)}
    return _com_td(acao, motor)


def abrir_cdr(caminho: str, pasta_programa: str, motor: Any) -> Dict[str, Any]:
    raiz = caminhos.detectar_raiz(caminhos.ler_config(pasta_programa))
    real = os.path.realpath(caminho or "")
    if not (os.path.isfile(real) and real.lower().endswith(".cdr")
            and (not raiz or real.startswith(os.path.realpath(raiz) + os.sep))):
        return {"ok": False, "mensagem": "Arquivo não encontrado na pasta CATALOGO: %s" % caminho}

    def acao(cliente: Any) -> Dict[str, Any]:
        try:
            with rt.etapa("catálogo: abrir o arquivo"):
                cliente.ferramenta("open", path=caminho)
        except Exception as e:
            return {"ok": False, "mensagem": "O TraceDraw não abriu o arquivo: %s" % e}
        return {"ok": True, "mensagem": "Aberto no TraceDraw: %s" % os.path.basename(caminho)}
    return _com_td(acao, motor)


# ---------------------------------------------------------------- gradientes
def _paradas(cliente: Any, arv: tda.Arvore, avisos: List[str]) -> Dict[int, Any]:
    if not arv.tem_gradiente(arv.topo):
        return {}
    pasta = tempfile.mkdtemp(prefix="pathdraw-grad-")
    try:
        with rt.com("MCP export (paradas)"):
            return tda.paradas_do_svg(tda._exportar(cliente, os.path.join(pasta, "paradas.svg"),
                                                    int(arv.pagina.get("indice") or 1) - 1))
    except Exception as e:
        avisos.append("Não deu para ler as cores dos gradientes (%s)." % e)
        return {}
    finally:
        import shutil
        shutil.rmtree(pasta, ignore_errors=True)


def _ops_gradientes(arv: tda.Arvore, paradas: Dict[int, Any], log: List[str]) -> Tuple[List[Dict[str, Any]], int]:
    """A regra do Corel (`_a_achatar` + `gradiente_em_acrilico`): gradiente (fora texto, adesivo e PowerClip) vira
    a cor média chapada com contorno de acrílico (dourado ou padrão; contornos mantidos ficam)."""
    ops, falhas = [], 0
    transparentes = arv.transparentes()[0]
    for n, o in enumerate(arv.folhas_da_pagina(), start=1):
        if o.get("ft") != "fountain" or o.get("tipo") == tda.TIPO_TEXTO or o.get("quadro"):
            continue
        atual = tda.cor_contorno(o)
        if atual == ac.HEX_ADESIVO or (arv.camada_de.get(o["id"]) or {}).get("travada"):
            continue
        rotulo = o.get("nome") or "objeto %d" % n
        p = paradas.get(int(o["id"]))
        if not p:
            falhas += 1
            log.append("ERRO: o gradiente de %s não foi convertido (paradas ilegíveis)" % rotulo)
            continue
        media = ac.cor_media_gradiente(p)
        transp = int(o["id"]) in transparentes
        contorno = ac.contorno_do_gradiente(media, atual, transp)
        if transp and ac.contorno_do_transparente(atual):
            log.append("%s: %s" % (rotulo, ac.TEXTO_TRANSPARENTE))
        elif transp and ac.aviso_transparente(atual):
            log.append("%s: %s" % (rotulo, ac.aviso_transparente(atual)))
        op = {"id": o["id"], "fill": tda.cor_rgb(media), "stroke": None}
        if contorno and contorno != atual:
            op["stroke"] = {"w": ac.LARGURA_CONTORNO_MM, "cor": tda.cor_rgb(ac.hex_para_rgb(contorno))}
        ops.append(op)
        log.append("%s: gradiente virou cor chapada %s (média), contorno %s" % (rotulo, ac.rgb_para_hex(media),
                                                                             contorno or atual))
    return ops, falhas


def _ops_transparentes(arv: tda.Arvore, feitos: Sequence[int], log: List[str]) -> List[Dict[str, Any]]:
    """Peças transparentes sem material (ou com o branco de MDF 3 mm) ganham o contorno de acrílico transparente.
    Ficam de fora texto, imagem, PowerClip, linha solta, objeto invisível, camada travada e `feitos`."""
    transparentes = arv.transparentes()[0]
    itens = {it.ident: it for it in _itens(arv)}
    ops, ja = [], set(feitos)
    for n, o in enumerate(arv.folhas_da_pagina(), start=1):
        it = itens.get(o["id"])
        if (it is None or int(o["id"]) not in transparentes or o["id"] in ja or o.get("quadro") or it.texto
                or it.linha or (not it.cor and not it.preenchido) or arv.camada(o["id"]).get("travada")):
            continue
        atual, rotulo = tda.cor_contorno(o), o.get("nome") or "objeto %d" % n
        alvo = ac.contorno_do_transparente(atual)
        if alvo:
            largura = max(float(o.get("ow") or 0.0), ac.LARGURA_CONTORNO_MM)
            ops.append({"id": o["id"], "fill": None,
                        "stroke": {"w": largura, "cor": tda.cor_rgb(ac.hex_para_rgb(alvo))}})
            log.append("%s: %s" % (rotulo, ac.TEXTO_TRANSPARENTE))
        elif ac.aviso_transparente(atual):
            log.append("%s: %s" % (rotulo, ac.aviso_transparente(atual)))
    return ops


# ---------------------------------------------------------------- preparação
def _pendentes(arv: tda.Arvore) -> List[Dict[str, Any]]:
    """PowerClips (quadros) que ainda não são um bitmap só com a caixa do recipiente (a regra do Corel)."""
    saida = []
    for n, o in enumerate(arv.folhas_da_pagina(), start=1):
        if not o.get("quadro") or arv.camada(o["id"]).get("travada"):
            continue
        if min(float(o.get("w") or 0), float(o.get("h") or 0)) < 0.5:     # sem tamanho: não dá para montar
            continue
        filhos = [arv.objetos.get(int(i)) for i in o.get("filhos") or []]
        if (len(filhos) == 1 and filhos[0] and filhos[0].get("tipo") == tda.TIPO_BITMAP
                and all(abs(a - b) <= TOLERANCIA_BITMAP_MM for a, b in zip(tda.caixa(filhos[0]), tda.caixa(o)))):
            continue
        saida.append({"ids": [o["id"]], "nome": o.get("nome") or None, "rotulo": o.get("nome") or "PowerClip %d" % n})
    return saida


def _limpeza(cliente: Any, arv: tda.Arvore, log: List[str]) -> None:
    folhas = arv.folhas_da_pagina()
    livres = [o for o in folhas if not (arv.camada_de.get(o["id"]) or {}).get("travada")
              and not (arv.camada_de.get(o["id"]) or {}).get("travada")]
    textos = [o["id"] for o in livres if o.get("tipo") == tda.TIPO_TEXTO]
    itens = {it.ident: it for it in _itens(arv)}
    com_material = {i.chave for i in itens.values() if cf.ptm.identificar_material(i.cor)} - {None}
    apagar, rotulos = [], {}
    for o in livres:
        it = itens.get(o["id"])
        if it is None or it.texto or o.get("tipo") not in ("Rectangle", "Ellipse", "Curve", "Polygon", "Star",
                                                            "ComplexStar"):
            continue
        invisivel = not it.cor and not it.preenchido
        linha = cf.classificar(it, com_material) == "linha" and it.cor != "?"
        if invisivel or linha:
            apagar.append(o["id"])
            rotulos[o["id"]] = "%s: %s (%.1f x %.1f mm)" % ("objeto invisível" if invisivel else "linha solta",
                                                           it.rotulo, it.largura_mm, it.altura_mm)
    if not (textos or apagar):
        return
    with rt.com("MCP limpeza (%d texto(s), %d a apagar)" % (len(textos), len(apagar))):
        r = cliente.script_json(_js(JS_LIMPAR, p={"textos": textos, "apagar": apagar})) or {}
    erros = {int(k): v for k, v in (r.get("erros") or {}).items()}
    for i in textos:
        nome = arv.obj(i).get("nome") or "objeto %d" % i
        log.append("ERRO: não converti o texto %s (%s)" % (nome, erros[i]) if i in erros else "Texto em curvas: %s" % nome)
    for i in apagar:
        log.append("ERRO: não apaguei %s (%s)" % (rotulos[i], erros[i]) if i in erros else "Apaguei " + rotulos[i])


def preparar(cliente: Any, bitmap: Any = None, base: Any = None, limpeza: bool = False) -> Dict[str, Any]:
    """A preparação do Corel (limpeza, gradientes, adesivo em bitmap, base automática), um Ctrl+Z POR ETAPA. Adesivo que
    não virou bitmap = a base não é criada. 'passos' = quantos Ctrl+Z ela deu; 'adesivos_ruins' = os que falharam. Uma
    exceção sai com `.passos_dados`."""
    saida = {"linhas": [], "diagnostico": [], "falhas": 0, "gradientes": 0, "base": "", "erro": "", "passos": 0,
             "adesivos_ruins": []}
    try:
        return _preparar(cliente, saida, bitmap, base, limpeza)
    except Exception as e:
        e.passos_dados = saida["passos"]            # type: ignore[attr-defined]
        raise


def _preparar(cliente: Any, saida: Dict[str, Any], bitmap: Any, base: Any, limpeza: bool) -> Dict[str, Any]:
    log: List[str] = saida["linhas"]
    with rt.etapa("preparação: conferir base e ler preenchimentos"):
        arv = _ler(cliente)
        rt.nota("%d objeto(s) lido(s)" % len(arv.objetos))
    saida["diagnostico"] = ["peça %s (Type %s): preenchimento %s" % (o.get("nome") or o["id"], o.get("tipo"), o.get("ft"))
                            for o in arv.folhas_da_pagina() if o.get("tipo") != tda.TIPO_BITMAP]
    sem_leitura = len(arv.transparentes()[1])
    if sem_leitura:
        saida["diagnostico"].append("Aviso: em %d peça(s) %s" % (sem_leitura, ac.TEXTO_SEM_TRANSPARENCIA))
    if limpeza:
        with rt.etapa("preparação: limpeza"):
            _limpeza(cliente, arv, log)
            saida["passos"] += 1 if log else 0
            arv = _ler(cliente)
    with rt.etapa("preparação: achatar gradientes"):
        avisos: List[str] = []
        ops, saida["gradientes"] = _ops_gradientes(arv, _paradas(cliente, arv, avisos), log)
        log.extend(avisos)
        ops += _ops_transparentes(arv, [op["id"] for op in ops], log)     # no mesmo run_script (um Ctrl+Z)
        if ops:
            with rt.com("MCP achatar gradientes e contornos (%d)" % len(ops)):
                r = cliente.script_json(_js(tda.JS_PINTAR, ops=ops)) or {}
            saida["passos"] += 1
            for k, v in (r.get("erros") or {}).items():
                saida["gradientes"] += 1
                log.append("ERRO: o gradiente ou o contorno do objeto %s não foi aplicado (%s)" % (k, v))
            arv = _ler(cliente)
    if bitmap:
        pend = _pendentes(arv)
        with rt.etapa("preparação: adesivo/PowerClip em bitmap", total=len(pend)):
            if pend:
                import tracedraw_adesivo as tad
                arv, passos = tad.abrir_grupos_transformados(cliente, arv, log.append)
                if passos:
                    saida["passos"] += passos
                    pend = _pendentes(arv)
                if bitmap.get("modo_cor") == "cmyk":
                    log.append("Aviso: no TraceDraw o bitmap do adesivo sai em RGB.")
                res = tad.pilhas_em_bitmap(cliente, arv, pend, int(bitmap["dpi"]), log.append)
                saida["passos"] += 1 if any(r.get("ok") or r.get("virou_quadro") for r in res) else 0
                for p, r in zip(pend, res):
                    if r.get("ok"):
                        log.append("%s: adesivo em bitmap (%d dpi)" % (p["rotulo"], int(bitmap["dpi"])))
                    else:
                        saida["falhas"] += 1
                        log.append("ERRO: %s não virou bitmap (%s)" % (p["rotulo"], r.get("erro") or "?"))
                        if r.get("culpada", True):
                            o = arv.obj(p["ids"][0])
                            saida["adesivos_ruins"].append("%s (%.0f x %.0f mm)" % (p["rotulo"], o["w"], o["h"]))
                arv = _ler(cliente)
    if base is not None and not saida["falhas"] and not tda.tem_base(arv):
        nome, valores = base
        with rt.etapa("preparação: base automática"):
            trofeu = tda.caixa_do_trofeu(arv)
            if trofeu is None:
                log.append("Base automática não criada: não há peça com material na página.")
            else:
                try:
                    retangulos = bases.calcular(trofeu, valores)
                    tda.criar_base(cliente, retangulos, nome, tda.rgb_para_cmyk(bases.COR_FUNDO_PADRAO))
                    saida["base"] = nome
                    saida["passos"] += 1
                    log.extend(tda.linhas_base(nome, retangulos))
                except Exception as e:
                    saida["erro"] = str(e)
                    log.append("ERRO: não criei a base (%s)" % e)
    return saida


def limpar(motor: Any, dados: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    def acao(cliente: Any) -> Dict[str, Any]:
        with rt.etapa("catálogo: ler a página"):
            previas = _previas(_ler(cliente))
        if previas:
            return {"ok": False, "mensagem": PREVIA_PENDENTE}
        prep = preparar(cliente, sc.opcoes_bitmap(dados or {}), limpeza=True)
        linhas = prep["linhas"]
        return {"ok": True, "linhas": linhas, "diagnostico": prep["diagnostico"], "mensagem": (
            "Limpeza: %d ação(ões). Um Ctrl+Z por etapa desfaz (no TraceDraw cada etapa é um passo)." % len(linhas)
            if linhas else "Nada para limpar.")}
    return _com_td(acao, motor)


PREVIA_PENDENTE = sc.PREVIA_PENDENTE.replace("Corel", "TraceDraw")


def documento_aberto(cliente: Any) -> str:
    return _documento(_info(cliente))


def pergunta_sobrescrever(destino: str) -> Dict[str, Any]:
    return {"ok": False, "confirmar": "sobrescrever", "mensagem": "Já existe: %s. Sobrescrever?" % destino}


def ler_pedido(cliente: Any, dados: Dict[str, Any], pasta_programa: str) -> Dict[str, str]:
    """{'destino', 'codigo'} do pedido de exportação; caminhos.ErroCatalogo se ele não pode seguir. Só lê."""
    with rt.etapa("catálogo: ler a página"):
        documento = documento_aberto(cliente)
        if "documento" in dados and dados["documento"] != documento:
            raise caminhos.ErroCatalogo("O documento ativo mudou: clique em 'Ler documento' de novo.")
        arv = _ler(cliente)
    if _previas(arv):
        raise caminhos.ErroCatalogo(PREVIA_PENDENTE)
    destino = caminhos.destino_svg(sc._raiz(documento, pasta_programa), dados.get("modalidade"), dados.get("codigo"))
    return {"destino": destino, "codigo": caminhos.validar_nome(dados.get("codigo"), "Código")}


def _foto(cliente: Any, arv: Optional[tda.Arvore] = None) -> Dict[str, Any]:
    """Tudo o que o script lê da página aberta (objetos, medidas, cores, conteúdo dos PowerClips), menos a seleção."""
    return {k: v for k, v in (arv or _ler(cliente)).dados.items() if k != "selecao"}


def _desfazer_exportacao(cliente: Any, antes: Dict[str, Any], passos: int) -> bool:
    """Ctrl+Z até a página ficar como na foto `antes`; no máximo os `passos` desta exportação: nunca chega ao que o
    usuário fez. Devolve se voltou."""
    try:
        for n in range(passos + 1):
            if _foto(cliente) == antes:
                return True
            if n < passos:
                with rt.com("MCP undo (exportação que falhou)"):
                    cliente.ferramenta("undo")
    except Exception as e:
        rt.nota("EXCEÇÃO: %s: %s" % (type(e).__name__, e))
    return False


def quais_adesivos(ruins: Sequence[str]) -> str:
    return ", ".join(ruins[:3]) + (" e mais %d" % (len(ruins) - 3) if len(ruins) > 3 else "")


def _mensagem_adesivo(ruins: Sequence[str]) -> str:
    quais = quais_adesivos(ruins)
    um = len(ruins) < 2
    return ("Nada foi exportado: %s %s não %s bitmap. Refaça-%s no desenho ou desmarque 'Adesivo sempre em bitmap', e "
            "exporte de novo."
            % ("o adesivo" if um else "os adesivos", quais, "virou" if um else "viraram", "o" if um else "os"))


def exportar(dados: Dict[str, Any], pasta_programa: str, versao: str, motor: Any, base: Any = None) -> Dict[str, Any]:
    """As mesmas etapas e confirmações de servico_catalogo.exportar; o SVG sai pela ferramenta `export`. Falhou (sem ser
    uma pergunta) = tudo o que a exportação mudou no desenho é desfeito, inclusive a base automática que ela criou no
    pedido anterior, o da pergunta, e a base que tracedraw_base_exportar acabou de tirar (`motor.exportacao_aberta`: só se
    o desenho não mudou desde então). A página aberta e a seleção também voltam."""
    import tracedraw_trocar_base as ttb

    def acao(cliente: Any) -> Dict[str, Any]:
        aberta, motor.exportacao_aberta = getattr(motor, "exportacao_aberta", None), None
        pedido = ler_pedido(cliente, dados, pasta_programa)
        if os.path.exists(pedido["destino"]) and not dados.get("sobrescrever"):
            return pergunta_sobrescrever(pedido["destino"])
        arv = _ler(cliente)
        antes, passos = _foto(cliente, arv), 0
        voltar = {"documento": arv.dados.get("documento"), "pagina": int(arv.pagina.get("indice") or 1),
                  "selecao": arv.selecao}
        if aberta and aberta["depois"] == antes and (aberta.get("base_tirada") or dados.get("aceitar_base")
                                                     or dados.get("aceitar_vermelho")):
            antes, passos, voltar = aberta["antes"], aberta["passos"], aberta["voltar"]
        conta = {"passos": 0}
        try:
            r = _exportar_pedido(cliente, dados, pedido, versao, base, conta)
        except Exception as e:
            # o + 1 é o script que pode ter parado no meio
            passos += max(conta["passos"], getattr(e, "passos_dados", 0)) + 1
            if not _desfazer_exportacao(cliente, antes, passos):
                raise
            ttb.restaurar_depois_de_falhar(cliente, voltar)
            rt.nota("EXCEÇÃO: %s: %s" % (type(e).__name__, e))
            return {"ok": False, "linhas": ["ERRO: %s: %s" % (type(e).__name__, e)],
                    "mensagem": "Nada foi exportado: o TraceDraw respondeu com erro. O desenho voltou ao original. Tente de "
                                "novo."}
        passos += conta["passos"]
        if r["ok"]:
            return r
        if r.get("confirmar"):
            motor.exportacao_aberta = {"antes": antes, "depois": _foto(cliente), "passos": passos, "voltar": voltar}
            return r
        with rt.etapa("catálogo: desfazer a exportação"):
            voltou = _desfazer_exportacao(cliente, antes, passos)
            if voltou:
                ttb.restaurar_depois_de_falhar(cliente, voltar)
        r["mensagem"] = r["mensagem"].rstrip(". ") + (". O desenho voltou ao original." if voltou else
            ". Não consegui desfazer tudo: use Ctrl+Z no TraceDraw até o desenho voltar.")
        return r
    return _com_td(acao, motor)


def medidas_da_ficha(pedido: Dict[str, Any], itens: Sequence[Any]) -> Tuple[Any, Any]:
    """(altura, largura) em mm: o que o usuário digitou no cartão; em branco = as do corpo, lidas AGORA (depois dos
    materiais: antes deles o corpo pode não ser reconhecido, ou só uma parte dele); 0 = não achei o corpo."""
    corpo = cf.corpo(itens)
    return tuple(pedido.get(k) or (round(getattr(corpo, k), 1) if corpo else 0)      # type: ignore[return-value]
                 for k in ("altura_mm", "largura_mm"))


def linha_medidas(altura: Any, largura: Any) -> str:
    if not (altura and largura):
        return "Aviso: não achei a peça do corpo para medir o troféu: a ficha foi sem altura e largura completas"
    return "Medidas na ficha: altura %s, largura %s mm" % tuple(str(x).replace(".", ",") for x in (altura, largura))


def _exportar_pedido(cliente: Any, dados: Dict[str, Any], pedido: Dict[str, str], versao: str, base: Any,
                     conta: Dict[str, int]) -> Dict[str, Any]:
    """A exportação em si; `conta['passos']` = quantos Ctrl+Z ela deu até aqui."""
    destino, codigo = pedido["destino"], pedido["codigo"]
    prep = preparar(cliente, sc.opcoes_bitmap(dados), base)
    conta["passos"] = prep["passos"]
    linhas = prep["linhas"]
    if prep["falhas"]:
        return {"ok": False, "linhas": linhas, "diagnostico": prep["diagnostico"],
                "mensagem": _mensagem_adesivo(prep["adesivos_ruins"])}
    if dados.get("janela_corel"):
        linhas.append(MSG_SEM_JANELA)
    if prep["erro"]:
        return {"ok": False, "linhas": linhas, "mensagem": "Nada foi gravado: não consegui criar a base (%s). "
                "Para exportar sem ela, escolha 'Não criar base'." % prep["erro"]}
    with rt.etapa("catálogo: conferir"):
        arv = _ler(cliente)
        itens = _itens(arv)
        conf = cad.acrescentar(cf.conferir(itens), tda.avisos_de_adesivos(cliente, arv, fora=NOME_CAMADA_FORA))
        altura, largura = medidas_da_ficha(dados, itens)
    if prep["gradientes"]:
        conf["avisos"].append({"nivel": cf.AMARELO, "tipo": "gradiente", "ids": [],
                               "texto": "%d gradiente(s) não viraram cor chapada (veja o log)." % prep["gradientes"]})
        conf["semaforo"] = cf.pior(conf["semaforo"], cf.AMARELO)
    if prep["base"] and not dados.get("aceitar_base"):
        return {"ok": False, "confirmar": "base", "conferencia": conf, "linhas": linhas,
                "diagnostico": prep["diagnostico"],
                "mensagem": "Criei a base automática '%s': veja no TraceDraw. Exportar com ela? "
                            "(Ctrl+Z no TraceDraw desfaz a preparação, uma etapa por vez.)" % prep["base"]}
    if conf["semaforo"] == cf.VERMELHO and not dados.get("aceitar_vermelho"):
        return {"ok": False, "confirmar": "vermelho", "conferencia": conf, "linhas": linhas,
                "diagnostico": prep["diagnostico"],
                "mensagem": "A conferência está VERMELHA (há peça que não vai aparecer no 3D). "
                            "Exportar mesmo assim?"}
    with tempfile.TemporaryDirectory(prefix="pathdraw-svg-") as temp:
        nome = codigo + ".svg"
        try:
            with rt.etapa("exportação do SVG"):
                with rt.com("MCP export (SVG da página)"):
                    texto = tda._exportar(cliente, os.path.join(temp, nome), int(arv.pagina.get("indice") or 1) - 1)
        except Exception as e:
            return {"ok": False, "mensagem": "O TraceDraw não exportou o SVG: %s" % e}
        ruins = ficha.problemas_do_formato(texto)
        if ruins:
            return {"ok": False, "mensagem": "Nada foi gravado: %s." % "; ".join(ruins)}
        antes_do_svg = len(conf["avisos"])
        cad.acrescentar(conf, tda.avisos_de_adesivos(cliente, arv, texto, fora=NOME_CAMADA_FORA))
        if len(conf["avisos"]) > antes_do_svg and not dados.get("aceitar_vermelho"):
            return {"ok": False, "confirmar": "vermelho", "conferencia": conf, "linhas": linhas,
                    "diagnostico": prep["diagnostico"],
                    "mensagem": "Falta adesivo no SVG (%s). Exportar mesmo assim?" % conf["avisos"][0]["texto"]}
        do_svg = cf.conferir(cf.itens_do_svg(texto), medir=False)
        semaforo = cf.pior(conf["semaforo"], do_svg["semaforo"])
        avisos = [a["texto"] for a in conf["avisos"]]
        if semaforo != conf["semaforo"]:
            avisos += ["No SVG: " + a["texto"] for a in do_svg["avisos"] if a["nivel"] == semaforo]
        d = ficha.montar(codigo, caminhos.validar_nome(dados.get("modalidade"), "Modalidade"),
                         altura, largura, do_svg["materiais"],
                         do_svg["resina"], semaforo, avisos, "PathDraw %s" % (versao or "?"))
        try:
            sc._publicar(temp, nome, ficha.inserir(texto, d), destino)
        except (OSError, ValueError) as e:
            return {"ok": False, "mensagem": "Não consegui gravar %s: %s" % (destino, e)}
    return {"ok": True, "destino": destino, "semaforo": semaforo, "avisos": avisos, "conferencia": conf,
            "linhas": linhas + [linha_medidas(altura, largura)], "diagnostico": prep["diagnostico"],
            "mensagem": "SVG enviado ao catálogo (%s): %s" % (semaforo, destino)}


# ---------------------------------------------------------------- materiais
def ler_pecas(cliente: Any, arv: tda.Arvore, diagnostico: Optional[List[str]] = None) -> Tuple[List[Any], int]:
    """A regra de corel_materiais.ler_pecas: (peças, quantos ficaram de fora)."""
    folhas = [o for o in arv.folhas_da_pagina() if o.get("tipo") != tda.TIPO_BITMAP]
    itens = {it.ident: it for it in _itens(arv)}
    transparentes, ilegiveis = arv.transparentes()        # lida junto com a árvore (uma chamada só)
    paradas = _paradas(cliente, arv, diagnostico if diagnostico is not None else [])
    pecas, fora = [], 0
    for n, o in enumerate(folhas, start=1):
        rt.item(n, len(folhas), "peça")
        item = itens[o["id"]]
        travado = bool((arv.camada_de.get(o["id"]) or {}).get("travada"))
        invisivel = not item.cor and not item.preenchido
        solta = item.linha and item.cor not in cf.ptm.MAPA_MATERIAIS
        de_fora = item.texto or invisivel or solta or item.cor == "?" or travado
        if diagnostico is not None:
            diagnostico.append("peça %s (Type %s)%s: preenchimento %s" % (item.rotulo, o.get("tipo"),
                                                                          " [de fora]" if de_fora else "", o.get("ft")))
        if de_fora:
            fora += 1
            continue
        esq, topo, dir_, baixo = tda.caixa(o)
        peca = mt.Peca(o["id"], item.rotulo, nome=o.get("nome") or "", cor=item.cor, caixa=(esq, topo, dir_, baixo),
                       profundidade=len(folhas) - n, powerclip=bool(o.get("quadro")),
                       transparente=int(o["id"]) in transparentes, chave=item.chave)
        if int(o["id"]) in ilegiveis and diagnostico is not None:
            diagnostico.append("peça %s: %s" % (item.rotulo, ac.TEXTO_SEM_TRANSPARENCIA))
        if o.get("ft") == "fountain":
            peca.preenchimento = "gradiente"
            p = paradas.get(int(o["id"])) or []
            peca.paradas = tuple(ac.rgb_para_hex(rgb) for _, rgb in p)
            if p:
                peca.media = ac.rgb_para_hex(ac.cor_media_gradiente(p))
                peca.achatar = (o["id"],)
        elif o.get("ft") == "uniform":
            peca.preenchimento = "uniforme"
            peca.cor_fill = tda.hex_normalizado(o.get("fc")) if o.get("fc") else ""
        elif o.get("ft") not in (None, "none"):
            peca.preenchimento = "outro"
        pecas.append(peca)
    return pecas, fora


def _apagar_previas(cliente: Any, ids: Sequence[int], log: List[str]) -> int:
    if not ids:
        return 0
    with rt.com("MCP apagar %d prévia(s)" % len(ids)):
        r = cliente.script_json(_js(JS_APAGAR, ids=list(ids))) or {}
    for k, v in (r.get("erros") or {}).items():
        log.append("ERRO: não apaguei uma cópia de prévia (%s)" % v)
    return int(r.get("n") or 0)


def _identidade(info: Dict[str, Any], arv: tda.Arvore) -> str:
    return _documento(info) or str(arv.dados.get("documento") or info.get("title") or "")


def sugerir_materiais(pasta_programa: str, motor: Any) -> Dict[str, Any]:
    def acao(cliente: Any) -> Dict[str, Any]:
        log: List[str] = []
        with rt.etapa("materiais: ler a página"):
            arv = _ler(cliente)
            if _previas(arv):                       # prévia anterior não entra na conta (um Ctrl+Z)
                _apagar_previas(cliente, _previas(arv), log)
                arv = _ler(cliente)
        diagnostico: List[str] = []
        with rt.etapa("materiais: ler as peças"):
            pecas, fora = ler_pecas(cliente, arv, diagnostico)
        linhas = mt.sugerir(pecas, mt.ler_regras(pasta_programa))
        mudar = [x for x in linhas if x["sugerido"] and x["sugerido"] != x["atual"]]
        if mudar:
            with rt.etapa("materiais: prévia", total=len(mudar)):
                ops = [{"id": int(x["id"]), "cor": tda.cor_rgb(ac.hex_para_rgb(x["sugerido"]))} for x in mudar]
                r = cliente.script_json(_js(JS_PREVIA, p={"ops": ops, "nome": NOME_PREVIA,
                                                          "largura": LARGURA_PREVIA_MM})) or {}
            rot = {str(x["id"]): x["rotulo"] for x in mudar}
            for k, v in (r.get("erros") or {}).items():
                log.append("ERRO: sem prévia em %s (%s)" % (rot.get(str(k), k), v))
        mensagem = ("%d peça(s). Corrija na lista e clique em 'Aplicar'; as peças ainda não mudaram."
                    % len(linhas) if linhas else "Não achei peças na página atual.")
        if fora:
            mensagem += " %d objeto(s) de fora (texto, linha solta, invisível ou travado)." % fora
        return {"ok": True, "materiais_pecas": linhas, "tabela": mt.tabela(), "linhas": log,
                "diagnostico": diagnostico, "documento": _identidade(_info(cliente), arv), "mensagem": mensagem}
    return _com_td(acao, motor)


def aplicar_materiais(pasta_programa: str, sugestao: Optional[Dict[str, Any]], escolhas: Any,
                      motor: Any) -> Dict[str, Any]:
    if not sugestao or not sugestao.get("materiais_pecas"):
        return {"ok": False, "mensagem": "Clique em 'Sugerir materiais' antes de aplicar."}
    if not isinstance(escolhas, dict) or any(c and c not in cf.ptm.MAPA_MATERIAIS for c in escolhas.values()):
        return {"ok": False, "mensagem": "Escolha de material inválida."}
    tabela = sugestao["materiais_pecas"]

    def acao(cliente: Any) -> Dict[str, Any]:
        log: List[str] = []
        with rt.etapa("materiais: ler a página"):
            arv = _ler(cliente)
            copias = _previas(arv)                  # antes de _sem_previas (que tira as cópias da árvore)
            presentes = {str(o["id"]) for o in _sem_previas(arv).folhas_da_pagina()}
            if (_identidade(_info(cliente), arv) != sugestao.get("documento")
                    or any(str(x["id"]) not in presentes for x in tabela)):
                return {"ok": False, "mensagem": "O documento ou a página mudou: clique em 'Sugerir materiais' de novo."}
            paradas = _paradas(cliente, arv, log) if any(x.get("achatar") for x in tabela) else {}
        ops, rotulo_op = [], {}
        for x in tabela:
            cor = escolhas.get(str(x["id"]), "")
            if not cor:
                continue
            fill = None
            if cor != ac.HEX_ADESIVO:
                for ident in x.get("achatar") or []:
                    p = paradas.get(int(ident))
                    if p:
                        media = ac.cor_media_gradiente(p)
                        if int(ident) == int(x["id"]):
                            fill = tda.cor_rgb(media)
                        else:
                            ops.append({"id": int(ident), "fill": tda.cor_rgb(media), "stroke": None})
                        log.append("%s: gradiente virou cor chapada %s (média)" % (x["rotulo"], ac.rgb_para_hex(media)))
            stroke = None if cor == x["atual"] else {"w": ac.LARGURA_CONTORNO_MM, "cor": tda.cor_rgb(ac.hex_para_rgb(cor))}
            if fill or stroke:
                ops.append({"id": int(x["id"]), "fill": fill, "stroke": stroke})
                rotulo_op[str(x["id"])] = x
            if stroke:
                log.append("%s: %s" % (x["rotulo"], mt.nome_material(cor)))
        with rt.etapa("materiais: aplicar", total=len(ops)):
            r = cliente.script_json(_js(JS_APLICAR, p={"apagar": copias, "ops": ops})) or {}
        erros = set()
        for k, v in (r.get("erros") or {}).items():
            if str(k).startswith("p"):
                log.append("ERRO: não apaguei uma cópia de prévia (%s)" % v)
                continue
            erros.add(str(k))
            x = rotulo_op.get(str(k))
            log.append("ERRO: não apliquei em %s (%s)" % (x["rotulo"] if x else k, v))
        certas = [x for x in tabela if str(x["id"]) not in erros]
        regras, aprendi = mt.aprender(mt.ler_regras(pasta_programa), certas, escolhas)
        if aprendi:
            try:
                mt.gravar_regras(pasta_programa, regras)
            except OSError as e:
                aprendi = ["ERRO: não gravei as regras aprendidas (%s)" % e]
        with rt.etapa("catálogo: conferir"):
            conferencia = cf.conferir(_itens(_ler(cliente)))
        return {"ok": True, "linhas": log + aprendi, "mensagem": (
            "Materiais aplicados%s. Um Ctrl+Z volta à prévia; outro tira a prévia."
            % (" com %d erro(s)" % len(erros) if erros else "")),
            "conferencia": conferencia}
    return _com_td(acao, motor)


def descartar_previa(motor: Any) -> Dict[str, Any]:
    def acao(cliente: Any) -> Dict[str, Any]:
        log: List[str] = []
        with rt.etapa("materiais: ler a página"):
            previas = _previas(_ler(cliente))
        with rt.etapa("materiais: apagar a prévia", total=len(previas)):
            n = _apagar_previas(cliente, previas, log)
        return {"ok": True, "linhas": log, "mensagem": "Prévia descartada: nada mudou nas peças." if n else
                "Não havia prévia na página atual."}
    return _com_td(acao, motor)
