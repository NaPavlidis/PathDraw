"""'Tirar base em perspectiva' pronto para o PathToMesh, no TraceDraw: depois da prévia confirmada, tudo em sequência.

    1. troca a base                 tracedraw_trocar_base.aplicar
    2. materiais e adesivo          tracedraw_acabamento.preparar_svg(pronto=True): a página nova 'PathDraw SVG' com as
                                    MESMAS regras dos botões SVG e ADESIVOS; o LAYOUT fica só com a base trocada. Nela, a
                                    plaquinha vai para a área livre da frente da base (tracedraw_plaquinha)
    3. SVG leve                     catalogo/pronto.py (imagens ao lado, validação) + a ficha do catálogo
    4. CDR 25 NOVO                  ferramenta `save` com version=25; nunca por cima do original
Os arquivos só são gravados depois de tudo conferido. Uma etapa falhou = ErroPronto com o nome dela, o desenho volta
ao que era (`undo` até as páginas baterem com as de antes) e não sobra arquivo pela metade."""
from __future__ import annotations

import json
import os
import tempfile
from typing import Any, Callable, Dict, List, Optional, Tuple

import registro_tempo as rt
import servico_catalogo as sc
import tracedraw_acabamento as tda
import tracedraw_catalogo as tcat
import tracedraw_trocar_base as ttb
from catalogo import adesivos as cad, caminhos, conferencia as cf, ficha, pronto
from catalogo.pronto import ErroPronto
from nesting.contorno import Cancelado, checar_cancelamento

MAX_DESFAZER = 20          # cada etapa é um run_script; as desta sequência são bem menos que isto
JS_FOTO = r"""
const r = []; ActiveDocument.Pages.forEach(p => { const t = []; p.Layers.forEach(l => t.push([l.id, l.Shapes.ids]));
  r.push([p.id, t]); });
print(JSON.stringify(r));
"""


# A 'PathDraw SVG' de onde saiu a nova (documento que já era um '-pronto'): sai, para não ficar em dobro. Um Ctrl+Z.
JS_TIRAR_PAGINA = r"""
let n = 0; ActiveDocument.Pages.forEach(p => { if (p.id === %(id)s) n = p.Index; });
if (n && ActivePage.Index !== n) ActiveDocument.Pages.Item(n).Delete();
print(JSON.stringify({n: n}));
"""


class ConferenciaVermelha(ErroPronto):
    """Só no exportar para o catálogo: há peça que não aparece no 3D e o usuário ainda não aceitou. Já desfeito."""

    def __init__(self, conferencia: Dict[str, Any]) -> None:
        super().__init__("")
        self.conferencia = conferencia


def documento(cliente: Any, preferencias: str = "") -> Tuple[str, str]:
    """(caminho do arquivo aberto ou '', título). O TraceDraw não diz de onde veio um .cdr aberto (só depois de
    salvo): vale o arquivo RECENTE das preferências dele (settings.json) com o mesmo nome do documento."""
    info = tcat._info(cliente)
    titulo = str(info.get("title") or "")
    caminho = tcat._documento(info)
    if caminho or not titulo or not preferencias:
        return caminho, titulo
    try:
        with open(os.path.join(preferencias, "settings.json"), encoding="utf-8") as f:
            recentes = json.load(f).get("recent_files") or []
    except (OSError, ValueError, AttributeError):
        return "", titulo
    for r in recentes:
        nome = os.path.basename(str(r).replace("\\", "/"))
        if titulo.lower() in (nome.lower(), os.path.splitext(nome)[0].lower()) and os.path.isfile(str(r)):
            return str(r), titulo
    return "", titulo


def _foto(cliente: Any) -> Any:
    with rt.com("MCP ler a página"):
        return cliente.script_json(JS_FOTO)


def _voltar(cliente: Any, antes: Any) -> bool:
    """Desfaz até o desenho ter as mesmas páginas e objetos de antes (para no primeiro ponto igual)."""
    try:
        for _ in range(MAX_DESFAZER):
            if _foto(cliente) == antes:
                return True
            with rt.com("MCP undo"):
                cliente.ferramenta("undo")
        return _foto(cliente) == antes
    except Exception as e:
        rt.nota("EXCEÇÃO: %s: %s" % (type(e).__name__, e))
        return False


def salvar_cdr(cliente: Any, destino: str, original: str) -> None:
    """Grava o CDR versão 25 em `destino`. Falhou: apaga o que saiu e devolve o arquivo que estava lá."""
    if pronto.mesmo_arquivo(destino, original):
        raise ErroPronto("o destino é o próprio arquivo original")
    guardado = destino + ".anterior"
    havia = os.path.exists(destino)
    if havia:
        os.replace(destino, guardado)
    try:
        with rt.com("MCP salvar o CDR"):
            cliente.ferramenta("save", path=destino, version=pronto.VERSAO_CDR)
        with open(destino, "rb") as f:
            inicio = f.read(4)
        if inicio[:2] != b"PK" and inicio != b"RIFF":
            raise ErroPronto("o arquivo gravado não parece um CDR")
    except BaseException:
        if os.path.exists(destino):
            os.remove(destino)
        if havia:
            os.replace(guardado, destino)
        raise
    if havia:
        os.remove(guardado)


def executar(cliente: Any, plano: Optional[Dict[str, Any]], destino: Dict[str, str], original: str, dpi: int, modo_cor: str,
             versao: str = "", catalogo: Any = None, sem_troca: Optional[Dict[str, Any]] = None,
             cancelar: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    """{'linhas', 'cdr', 'svg', 'arvore', 'materiais', 'duvidas', 'sem_material', 'conferencia', 'semaforo', 'avisos'}.
    ErroPronto se parou. `catalogo` (o pedido do exportar): código, modalidade e medidas da ficha vêm dele, e a
    conferência vermelha para tudo (ConferenciaVermelha) se não houver aceitar_vermelho. `plano` None ('Fazer tudo' sem
    trocar a base): vale a página aberta, com `sem_troca` = {'altura', 'placa', 'adesivo', 'pagina_velha'}. `cancelar()`: só
    entre as etapas e nunca depois de começar a gravar; levanta Cancelado com o desenho já desfeito."""
    antes = _foto(cliente)
    nome_svg = os.path.splitext(os.path.basename(destino["svg"]))[0]
    gravados: List[str] = []
    linhas: List[str] = []
    detalhes: List[str] = []

    def etapa(nome: str, fazer: Callable[[], Any]) -> Any:
        try:
            if not gravados:
                checar_cancelamento(cancelar)
            return fazer()
        except Exception as e:
            rt.nota("EXCEÇÃO: %s: %s" % (type(e).__name__, e))
            voltou = _voltar(cliente, antes)
            if plano:                               # a prévia abriu a primeira página e selecionou a base
                ttb.restaurar_depois_de_falhar(cliente, plano["voltar"])
            if isinstance(e, (ConferenciaVermelha, Cancelado)) and voltou:
                raise
            erro = ErroPronto("Parei na etapa '%s': %s. %s %s" % (
                nome, str(e).rstrip(".") or ("cancelado" if isinstance(e, Cancelado) else type(e).__name__),
                "O desenho voltou ao que era." if voltou else
                "Não consegui desfazer tudo sozinho: use Ctrl+Z no TraceDraw até voltar.",
                "Já estava gravado, completo: %s." % ", ".join(gravados) if gravados else "Nenhum arquivo foi gravado."))
            erro.linhas = detalhes                  # type: ignore[attr-defined]  # o relatório, recolhido na tela
            raise erro

    with tempfile.TemporaryDirectory(prefix="pathdraw-pronto-") as temp:
        def tratar() -> Dict[str, Any]:
            if plano:
                placa = [(x + plano["dx"], y + plano["dy"] + o["h"], x + plano["dx"] + o["w"], y + plano["dy"])
                         for o in plano["movem"] for x, y in ((o["x"], o["y"]),)]
            else:
                placa = sem_troca["placa"]
            r = tda.preparar_svg(cliente, pagina_inteira=True, pasta_saida=temp,
                                 adesivo_no_svg=bool(plano or sem_troca["adesivo"]), dpi=dpi, modo_cor=modo_cor, pronto=True,
                                 altura=float((plano or sem_troca)["altura"]), placa=placa, cancelar=cancelar)
            if r.get("falhas_adesivo"):
                detalhes.extend("ERRO: " + x if not x.startswith("ERRO") else x for x in r["linhas"] if "ERRO" in x)
                raise ErroPronto("%s não %s bitmap; refaça no desenho e tente de novo" % (
                    tcat.quais_adesivos(r.get("adesivos_ruins") or []) or "%d adesivo(s)" % r["falhas_adesivo"],
                    "virou" if len(r.get("adesivos_ruins") or []) == 1 else "viraram"))
            if not r["ok"] or not r["arquivo"] or not r["cores_exatas"]:
                raise ErroPronto("; ".join(r["avisos"] + [x for x in r["linhas"] if x.startswith("ERRO")])
                                 or "o SVG não saiu com as cores de material")
            if not plano and sem_troca["pagina_velha"]:
                r["fundo"] = []                 # o fundo já estava decidido na página pronta: não foi medido de novo
                with rt.com("MCP tirar a página antiga"):
                    cliente.script_json(tda._js(JS_TIRAR_PAGINA, id=sem_troca["pagina_velha"]))
            return r

        def conferir(r: Dict[str, Any]) -> Dict[str, Any]:
            with open(r["arquivo"], encoding="utf-8") as f:
                texto = f.read()
            os.remove(r["arquivo"])
            texto, imagens = pronto.separar_imagens(texto, nome_svg)
            ruins = ficha.problemas_do_formato(texto)
            v = pronto.validar(texto, imagens, int(r.get("adesivos") or 0), exigir_base=bool(plano))
            if ruins + v["erros"]:
                raise ErroPronto("; ".join(ruins + v["erros"]))
            arv = tda.ler(cliente)
            conf = cad.acrescentar(cf.conferir(tda.itens_conferencia(arv)),
                                   tda.avisos_de_adesivos(cliente, arv, texto, fora=tcat.NOME_CAMADA_FORA))
            if plano and plano.get("conferir"):     # no começo: também vai para a ficha e para o semáforo
                conf["avisos"][:0] = [{"nivel": cf.AMARELO, "codigo": "base_duvida", "texto": t}
                                      for t in plano["conferir"]]
                conf["semaforo"] = cf.pior(conf["semaforo"], cf.AMARELO)
            do_svg = cf.conferir(cf.itens_do_svg(texto), medir=False)
            corpo = cf.corpo(tda.itens_conferencia(arv))
            semaforo, avisos = cf.pior(conf["semaforo"], do_svg["semaforo"]), [a["texto"] for a in conf["avisos"]]
            if catalogo:
                if conf["semaforo"] == cf.VERMELHO and not catalogo.get("aceitar_vermelho"):
                    raise ConferenciaVermelha(conf)
                if semaforo != conf["semaforo"]:
                    avisos += ["No SVG: " + a["texto"] for a in do_svg["avisos"] if a["nivel"] == semaforo]
                codigo, modalidade = catalogo["codigo"], caminhos.validar_nome(catalogo.get("modalidade"), "Modalidade")
                altura, largura = tcat.medidas_da_ficha(catalogo, tda.itens_conferencia(arv))
            else:
                dados = caminhos.do_documento(original)
                codigo, modalidade = dados["codigo"] or destino["nome"], dados["modalidade"]
                altura, largura = (corpo.altura_mm, corpo.largura_mm) if corpo else (0, 0)
            f_ = ficha.montar(codigo, modalidade, altura, largura, do_svg["materiais"], do_svg["resina"], semaforo, avisos,
                              "PathDraw %s" % (versao or "?"))
            return dict(v, texto=ficha.inserir(texto, f_), imagens=imagens, arvore=arv, conferencia=conf,
                        semaforo=semaforo, avisos=avisos, medidas={"altura_mm": altura, "largura_mm": largura})

        def gravar_svg(v: Dict[str, Any]) -> None:
            nome = nome_svg + ".svg"
            if v["imagens"]:
                pasta = os.path.join(temp, nome_svg + "_Images")
                os.makedirs(pasta)
                for arquivo, dados in v["imagens"].items():
                    with open(os.path.join(pasta, arquivo), "wb") as f:
                        f.write(dados)
            sc._publicar(temp, nome, v["texto"], destino["svg"])

        if plano:
            troca = etapa("tirar a base em perspectiva" if plano["saem"] else "criar a base",
                          lambda: ttb.aplicar(cliente, plano))
            linhas += troca["linhas"]
        r = etapa("materiais e adesivo", tratar)
        with rt.etapa("pronto: conferir o SVG"):
            v = etapa("conferir o SVG", lambda: conferir(r))
        with rt.etapa("pronto: gravar o SVG"):
            etapa("gravar o SVG", lambda: gravar_svg(v))
        gravados.append(destino["svg"])
        with rt.etapa("pronto: salvar o CDR"):
            etapa("salvar o CDR 25", lambda: salvar_cdr(cliente, destino["cdr"], original))
    if catalogo:        # o CDR novo pode estar na pasta do troféu: o SVG não pode parecer mais antigo que ele
        try:
            os.utime(destino["svg"])
        except OSError:
            pass
    linhas += v["linhas"] + (r.get("fundo") or []) + (r.get("plaquinha") or [])
    if v["sem_material"]:
        linhas.append("ATENÇÃO: %d peça(s) SEM material reconhecido: o PathToMesh não as usa. Na página 'PathDraw SVG', "
                      "use Sugerir materiais e Aplicar, e exporte de novo" % len(v["sem_material"]))
    if r.get("duvidas"):
        linhas.append("Foram para MDF 3 mm porque o contorno não é de um material conhecido (%d), confira:"
                      % len(r["duvidas"]))
        linhas += ["- " + d for d in r["duvidas"][:30]]
    if r.get("imagens_soltas"):
        linhas.append("Imagem solta, sem contorno: não tem material e o PathToMesh não a usa. Confira:")
        linhas += ["- " + d for d in r["imagens_soltas"][:30]]
    linhas += ["SVG: " + destino["svg"], "CDR 25: " + destino["cdr"], r.get("resumo_adesivo") or ""]
    return {"linhas": [x for x in linhas if x] + r["avisos"], "cdr": destino["cdr"], "svg": destino["svg"],
            "arvore": v["arvore"], "materiais": v["materiais"], "duvidas": r.get("duvidas") or [],
            "sem_material": v["sem_material"], "detalhes": r["linhas"], "conferencia": v["conferencia"],
            "semaforo": v["semaforo"], "avisos": v["avisos"], "medidas": v["medidas"]}
