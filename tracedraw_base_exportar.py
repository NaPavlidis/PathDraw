"""'Exportar para o catálogo' no TraceDraw com a base ainda desenhada em perspectiva.

O exportar procura a base (só lê). Achou: mostra a MESMA prévia do botão 'Tirar base em perspectiva' e o usuário escolhe:
    'tirar'    troca a base (com os ajustes atuais) e exporta; com 'Deixar pronto', o SVG da página pronta vai direto
               para CATALOGO/modalidade/código/SVG (um SVG só) e sai também o CDR 25 novo
    'manter'   exporta como está (volta antes a seleção que o usuário tinha)
    cancelar   volta a seleção; nada muda
Não achou, ou a primeira página (ou a página aberta) já tem base de verdade: exporta como sempre, sem pergunta.
`dados` do pedido: os de tracedraw_catalogo.exportar + troca ({forma, proporcao, usar_3d, pronto, pasta, cores}; é ela que
pede a procura), base_perspectiva ('tirar' | 'manter' | 'feita'), existente ('substituir' | 'outro_nome', para o CDR)."""
from __future__ import annotations

import os
from typing import Any, Callable, Dict, Optional

import registro_tempo as rt
import servico_catalogo as sc
import tracedraw_catalogo as tcat
import tracedraw_pronto as tp
import tracedraw_trocar_base as ttb
from catalogo import caminhos, pronto as arq

ErroTroca = ttb.tb.ErroTroca
MSG_SEM_PREDEFINICAO = ("Escolha uma predefinição de base (está em 'Não criar base') ou use a proporção automática.")
MSG_SEM_PLANO = "Clique em 'Exportar para o catálogo' de novo para ver a prévia da base."


def _frase(e: Exception) -> str:
    texto = str(e)
    return texto[:1].upper() + texto[1:].rstrip(".") + "."


def destinos_prontos(dados: Dict[str, Any], original: str, titulo: str, svg: str = "") -> Dict[str, str]:
    """Onde gravar o CDR 25 e o SVG do 'Deixar pronto'; `svg` = o destino no catálogo, se for exportar."""
    pasta = str(dados.get("pasta") or "").strip()
    if svg and not pasta and not original:
        pasta = os.path.dirname(os.path.dirname(svg))        # a pasta do troféu no catálogo
    destino = arq.destinos(original, titulo, pasta)
    return dict(destino, svg=svg) if svg else destino


def montar_previa(cliente: Any, dados: Dict[str, Any], base: Any, preferencias: str = "", svg: str = "") -> Dict[str, Any]:
    """A prévia do botão (ttb.previa) + onde vai gravar; o plano sai completo em r['plano']. `base`: (nome, valores) da
    predefinição, só usada com proporcao = 'predefinicao'. `svg`: o destino no catálogo (só no exportar: a seleção
    do usuário NÃO vale como base, porque ali ele não a escolheu para isso)."""
    automatica = dados.get("proporcao") != "predefinicao"
    if not automatica and not base:
        raise ErroTroca(MSG_SEM_PREDEFINICAO)
    nome, valores = ("", None) if automatica else base
    r = ttb.previa(cliente, nome, valores, usar_3d=bool(dados.get("usar_3d", automatica)),
                   forma=str(dados.get("forma") or "auto"), cores=dados.get("cores"), usar_selecao=not svg)
    try:
        if dados.get("pronto"):
            opcoes = sc.opcoes_bitmap(dict(dados, adesivo_bitmap=True))
            original, titulo = tp.documento(cliente, preferencias)
            destino = destinos_prontos(dados, original, titulo, svg)
            r["plano"]["pronto"] = dict(opcoes, destino=destino, original=original)
            r["texto"] += ("\n\nDepois, numa página nova 'PathDraw SVG': materiais e adesivo prontos para o PathToMesh. "
                           "Grava:\n- %s (CorelDRAW 25)\n- %s\nO arquivo original não é alterado."
                           % (destino["cdr"], destino["svg"]))
        elif svg:
            r["texto"] += "\n\nDepois exporta para:\n- %s\nO CDR não é salvo; Ctrl+Z no TraceDraw desfaz." % svg
        else:
            r["texto"] += "\n\nUm Ctrl+Z no TraceDraw desfaz tudo. O arquivo não é salvo."
    except Exception:
        ttb.restaurar(cliente, r["plano"]["voltar"])
        raise
    return r


def _procurar(cliente: Any, dados: Dict[str, Any], pasta: str, base: Any, preferencias: Callable[[], str]) -> Any:
    """A prévia, se houver base em perspectiva; None = exportar como sempre."""
    destino = tcat.ler_pedido(cliente, dados, pasta)["destino"]
    v = ttb.verificar(cliente)
    if v["estado"] != ttb.ENCONTRADA:
        return None
    outra = "" if v["pagina_ativa"] == 1 else (
        "Atenção: está aberta a página %d, e a base em perspectiva está na primeira. 'Tirar a base e exportar' usa a "
        "primeira página; 'Exportar como está' usa a página aberta.\n\n" % v["pagina_ativa"])
    saida = {"ok": False, "confirmar": "base_perspectiva", "mensagem": "Base em perspectiva encontrada: veja a prévia.",
             "pedido": dados}
    try:
        r = montar_previa(cliente, dict(dados["troca"], dpi=dados.get("dpi"), modo_cor=dados.get("modo_cor")), base,
                          preferencias(), destino)
    except (ErroTroca, arq.ErroPronto, caminhos.ErroCatalogo) as e:
        return dict(saida, sem_troca=True, texto=outra + "Achei a base em perspectiva, mas não consigo tirar agora: "
                    + str(e).rstrip(".") + ".")
    r["plano"]["exportar"] = destino
    return dict(saida, texto=outra + r["texto"], linhas=r["linhas"], forma=r["forma"], cores=r["cores"], plano=r["plano"])


def _tirar(cliente: Any, dados: Dict[str, Any], pasta: str, versao: str, plano: Any) -> Dict[str, Any]:
    """Tira a base. Com 'Deixar pronto', já grava o SVG no catálogo; sem ele devolve 'feita' (falta exportar)."""
    ped = tcat.ler_pedido(cliente, dados, pasta)
    if not plano or plano.get("exportar") != ped["destino"]:
        return {"ok": False, "mensagem": MSG_SEM_PLANO}
    if os.path.exists(ped["destino"]) and not dados.get("sobrescrever"):
        return dict(tcat.pergunta_sobrescrever(ped["destino"]), plano=plano)
    p = plano.get("pronto")
    try:
        if not p:
            antes = tcat._foto(cliente)
            try:
                r = ttb.aplicar(cliente, plano)
            except ErroTroca:
                ttb.restaurar_depois_de_falhar(cliente, plano["voltar"])
                raise
            # se a exportação falhar logo depois, tracedraw_catalogo.exportar desfaz também esta troca (um Ctrl+Z)
            return {"ok": True, "feita": True, "linhas": r["linhas"], "aberta": {
                "antes": antes, "depois": tcat._foto(cliente, r["arvore"]), "passos": 1, "voltar": plano["voltar"],
                "base_tirada": True}}
        if os.path.exists(p["destino"]["cdr"]):
            if dados.get("existente") == "outro_nome":
                p["destino"] = dict(arq.outro_nome(p["destino"]), svg=ped["destino"])
            elif dados.get("existente") != "substituir":
                return {"ok": False, "confirmar": "existe", "plano": plano,
                        "mensagem": "Já existe:\n%s\n\nO que fazer com o CDR novo?" % p["destino"]["cdr"]}
        r = tp.executar(cliente, plano, p["destino"], p["original"], p["dpi"], p["modo_cor"], versao,
                        catalogo=dict(dados, codigo=ped["codigo"]))
    except tp.ConferenciaVermelha as e:
        return {"ok": False, "confirmar": "vermelho", "conferencia": e.conferencia, "plano": plano, "mensagem":
                "A conferência está VERMELHA (há peça que não vai aparecer no 3D). O desenho voltou ao que era e nada foi gravado. Tirar a base e "
                "exportar mesmo assim?"}
    except (ErroTroca, arq.ErroPronto) as e:
        return {"ok": False, "mensagem": _frase(e), "linhas": getattr(e, "linhas", [])}
    extra = (" ATENÇÃO: %d peça(s) sem material reconhecido, veja a lista." % len(r["sem_material"])
             if r["sem_material"] else "")
    return {"ok": True, "destino": ped["destino"], "semaforo": r["semaforo"], "avisos": r["avisos"],
            "conferencia": r["conferencia"], "linhas": r["linhas"] + [tcat.linha_medidas(**{
                k[:-3]: v for k, v in r["medidas"].items()})], "documento": tcat.documento_aberto(cliente),
            "base_tirada": True, "mensagem": "Base em perspectiva tirada e SVG enviado ao catálogo (%s): %s. CDR 25 novo "
            "(é ele que está aberto agora): %s.%s" % (r["semaforo"], ped["destino"], r["cdr"], extra)}


def exportar(dados: Dict[str, Any], pasta: str, versao: str, motor: Any, base: Any, plano: Optional[Dict[str, Any]],
             preferencias: Callable[[], str]) -> Dict[str, Any]:
    """tracedraw_catalogo.exportar com a etapa da base antes. Resposta com 'plano' = guardar para o próximo pedido."""
    escolha = dados.get("base_perspectiva") or ("procurar" if isinstance(dados.get("troca"), dict) else "")
    feita = None
    if escolha == "procurar":
        r = tcat._com_td(lambda c: _procurar(c, dados, pasta, base, preferencias), motor)
        if r is not None:
            return r
    elif escolha == "manter" and plano:
        r = tcat._com_td(lambda c: ttb.restaurar(c, plano["voltar"]), motor)
        if not r["ok"]:
            return r
    elif escolha == "tirar":
        r = tcat._com_td(lambda c: _tirar(c, dados, pasta, versao, plano), motor)
        if not r.get("feita"):
            return r
        feita, motor.exportacao_aberta = r, r["aberta"]
        dados["base_perspectiva"] = "feita"          # as próximas confirmações não tiram a base de novo
    r = tcat.exportar(dados, pasta, versao, motor, base=None if escolha in ("tirar", "feita") else base)
    if escolha == "manter" and r["ok"]:
        r["linhas"] = list(r.get("linhas") or []) + [
            "Aviso: confira as medidas da ficha: a base desenhada ficou e pode ter entrado na conta"]
    if feita:
        r["linhas"] = feita["linhas"] + list(r.get("linhas") or [])
        r["base_tirada"] = bool(r["ok"] or r.get("confirmar"))      # falhou: a base antiga já voltou
    return r


def cancelar(motor: Any, plano: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """O usuário desistiu na prévia: a seleção e a página voltam ao que eram."""
    texto = "Exportação cancelada: nada foi mudado nem gravado."
    if not plano:
        return {"ok": True, "mensagem": texto}
    r = tcat._com_td(lambda c: ttb.restaurar(c, plano["voltar"]), motor)
    return dict(r, mensagem=texto) if r["ok"] else r


def verificar(motor: Any) -> Dict[str, Any]:
    """Só leitura, para o aviso da etapa Preparar. Nunca levanta erro: {'estado': ... | 'erro'}."""
    try:
        with motor.na_thread():
            cliente = getattr(motor, "cliente_recente", None) or motor.conectar().cliente
            return ttb.verificar(cliente)
    except Exception as e:
        rt.nota("EXCEÇÃO: %s: %s" % (type(e).__name__, e))
        return {"estado": "erro", "pagina_ativa": 1}
