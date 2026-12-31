"""Material sugerido por peça (sem COM). A cor é sempre uma da tabela do PathToMesh (contorno).

Ordem: 1) regras aprendidas (correções do usuário, materiais.local.json); 2) gradiente = acrílico (dourado se
a cor média for amarelada; ver ac.contorno_do_gradiente, que também diz quais contornos ficam);
3) contorno já da tabela = mantém (menos o branco de MDF 3 mm em peça transparente); 4) PowerClip = adesivo;
5) transparência sem outro material = acrílico transparente (ac.contorno_do_transparente); preenchimento
dourado = acrílico dourado; 6) a maior peça que está por trás = base MDF (3 ou 6 mm por LIMITE_MDF_6_PADRAO); 7) sem sugestão.
No Aplicar, o gradiente também vira cor chapada (a média)."""
from __future__ import annotations

import colorsys
import json
import os
import re
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Sequence, Tuple

from nesting import acabamento as ac
from vendor.pathtomesh import infos_svg as ptm

ARQUIVO_REGRAS = "materiais.local.json"
TIPO_NOME, TIPO_FILL = "nome", "preenchimento"
MIN_NOME = 3                 # nome mais curto que isso casaria com quase tudo
HEX_ACRILICO_TRANSPARENTE = ac.HEX_ACRILICO_TRANSPARENTE
HEX_ACRILICO_DOURADO = ac.HEX_ACRILICO_DOURADO


@dataclass
class Peca:
    ident: Any                       # StaticID
    rotulo: str
    nome: str = ""                   # Shape.Name ("" = sem nome)
    cor: str = ""                    # contorno "#rrggbb"; "" = sem contorno
    caixa: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)   # esq, topo, dir, base
    profundidade: int = 0            # maior = mais atrás
    powerclip: bool = False
    transparente: bool = False
    preenchimento: str = ""          # "", "uniforme", "gradiente" ou "outro"
    cor_fill: str = ""               # só do preenchimento uniforme
    paradas: Tuple[str, ...] = ()    # cores do gradiente, na ordem
    chave: Any = None                # geometria: igual = metades do mesmo objeto
    media: str = ""                  # cor média do gradiente ('' = não deu para ler)
    achatar: Tuple[Any, ...] = ()    # StaticIDs com gradiente a virar cor chapada no Aplicar

    @property
    def largura(self) -> float:
        return self.caixa[2] - self.caixa[0]

    @property
    def altura(self) -> float:
        return self.caixa[1] - self.caixa[3]


def tabela() -> List[Dict[str, str]]:
    """Os materiais da lista suspensa."""
    return [{"cor": c, "nome": m["nome_material"], "tipo": m["tipo"]} for c, m in ptm.MAPA_MATERIAIS.items()]


def nome_material(cor: str) -> str:
    return ptm.MAPA_MATERIAIS[cor]["nome_material"] if cor in ptm.MAPA_MATERIAIS else ""


def _rgb01(cor: str):
    if not re.fullmatch(r"#[0-9a-f]{6}", cor or ""):
        return None
    return tuple(int(cor[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def eh_dourado(cor: str) -> bool:
    """Amarelo-ocre: matiz de 35 a 52 graus, com cor e luz suficientes (laranja e amarelo puro não)."""
    rgb = _rgb01(cor)
    if rgb is None:
        return False
    matiz, sat, valor = colorsys.rgb_to_hsv(*rgb)
    return 35.0 <= matiz * 360.0 <= 52.0 and sat >= 0.30 and valor >= 0.40


def juntar_metades(pecas: Sequence[Peca]) -> List[Peca]:
    """Mesma geometria = preenchimento e contorno separados: uma linha só (a do contorno)."""
    grupos: Dict[Any, List[Peca]] = {}
    for n, p in enumerate(pecas):
        grupos.setdefault(p.chave if p.chave is not None else ("sem", n), []).append(p)
    saida = []
    for metades in grupos.values():
        base = max(metades, key=lambda p: (p.cor in ptm.MAPA_MATERIAIS, bool(p.cor)))
        cheia = next((p for p in [base] + metades if p.preenchimento), base)
        saida.append(replace(base, preenchimento=cheia.preenchimento, cor_fill=cheia.cor_fill,
                             paradas=cheia.paradas, media=cheia.media,
                             achatar=tuple(i for p in metades for i in p.achatar), nome=base.nome or next((p.nome for p in metades if p.nome), ""),
                             powerclip=any(p.powerclip for p in metades),
                             transparente=any(p.transparente for p in metades),
                             profundidade=max(p.profundidade for p in metades)))
    return saida


def peca_de_fundo(pecas: Sequence[Peca]) -> Any:
    """Id da maior peça (área da caixa) sem nenhuma outra por trás dela; PowerClip é adesivo, não conta."""
    atras = [p for p in pecas if not p.powerclip and not any(
        o is not p and not o.powerclip and o.profundidade > p.profundidade
        and ac.caixas_se_cruzam(p.caixa, o.caixa) for o in pecas)]
    maior = max(atras, key=lambda p: p.largura * p.altura, default=None)
    return None if maior is None else maior.ident


def regra_que_casa(peca: Peca, regras: Sequence[Dict[str, str]]) -> Any:
    """Regras de nome primeiro (a mais específica = mais longa), depois as de cor de preenchimento."""
    nome = peca.nome.casefold()
    por_nome = [r for r in regras if r["tipo"] == TIPO_NOME and r["valor"].casefold() in nome]
    if por_nome:
        return max(por_nome, key=lambda r: len(r["valor"]))
    return next((r for r in regras if r["tipo"] == TIPO_FILL and peca.preenchimento == "uniforme"
                 and r["valor"] == peca.cor_fill), None)


def descrever_regra(regra: Dict[str, str]) -> str:
    texto = ('nome do objeto contém "%s"' if regra["tipo"] == TIPO_NOME else
             "cor de preenchimento %s") % regra["valor"]
    return "%s -> %s" % (texto, nome_material(regra["material"]))


def _vira_chapada(p: Peca) -> bool:
    """Peça com gradiente legível que não é adesivo."""
    return (p.preenchimento == "gradiente" and not p.powerclip and bool(p.media)
            and p.cor != ac.HEX_ADESIVO)


def _fixa(p: Peca, fundo: Any) -> Tuple[str, str]:
    transparente = p.transparente and not p.powerclip
    novo = ac.contorno_do_transparente(p.cor) if transparente else None
    if _vira_chapada(p):
        cor = ac.contorno_do_gradiente(ac.hex_para_rgb(p.media), p.cor, transparente)
        return cor, "gradiente (%d paradas): vira cor chapada %s ao Aplicar; %s" % (
            len(p.paradas), p.media, ac.TEXTO_TRANSPARENTE if novo else "contorno mantido" if cor == p.cor else
            "média amarelada: acrílico dourado" if cor == HEX_ACRILICO_DOURADO else "acrílico")
    if novo:
        return novo, ac.TEXTO_TRANSPARENTE
    if p.cor in ptm.MAPA_MATERIAIS:
        aviso = ac.aviso_transparente(p.cor) if transparente else ""
        return p.cor, aviso or "já tem contorno de cor da tabela: mantém"
    if p.powerclip:
        return ac.HEX_ADESIVO, "é um PowerClip: adesivo"
    if p.preenchimento == "uniforme" and eh_dourado(p.cor_fill):
        return HEX_ACRILICO_DOURADO, "preenchimento dourado (%s): acrílico" % p.cor_fill
    if p.ident == fundo:
        lado = ac.maior_lado(p.largura, p.altura)
        seis = lado > ac.LIMITE_MDF_6_PADRAO
        return (ac.HEX_MDF_6 if seis else ac.HEX_MDF_3,
                "maior peça por trás, maior lado %.0f mm %s %g mm: base MDF %d mm"
                % (lado, ">" if seis else "<=", ac.LIMITE_MDF_6_PADRAO, 6 if seis else 3))
    return "", "nenhuma regra: escolha, se for uma peça"


def sugerir(pecas: Sequence[Peca], regras: Sequence[Dict[str, str]] = ()) -> List[Dict[str, Any]]:
    """Uma linha por peça: {id, rotulo, nome, atual, preenchimento, sugerido, material, motivo, origem,
    achatar (ids que viram cor chapada no Aplicar)}."""
    unidas = juntar_metades(pecas)
    fundo = peca_de_fundo(unidas)
    linhas = []
    for p in unidas:
        regra = regra_que_casa(p, regras)
        if regra:
            cor, motivo, origem = regra["material"], "regra aprendida: " + descrever_regra(regra), "aprendida"
        else:
            cor, motivo = _fixa(p, fundo)
            origem = "fixa" if cor else ""
        linhas.append({"id": p.ident, "rotulo": p.rotulo, "nome": p.nome, "atual": p.cor,
                       "preenchimento": p.cor_fill if p.preenchimento == "uniforme" else "",
                       "sugerido": cor, "material": nome_material(cor), "motivo": motivo, "origem": origem,
                       "achatar": list(p.achatar) if _vira_chapada(p) else []})
    return linhas


def _chave_da_linha(linha: Dict[str, Any]) -> Any:
    nome = str(linha.get("nome") or "").strip()
    if len(nome) >= MIN_NOME:
        return TIPO_NOME, nome.casefold()
    cor = linha.get("preenchimento") or ""
    return (TIPO_FILL, cor) if _rgb01(cor) else None


def aprender(regras: Sequence[Dict[str, str]], linhas: Sequence[Dict[str, Any]],
             escolhas: Dict[str, str]) -> Tuple[List[Dict[str, str]], List[str]]:
    """Cada correção (escolha diferente da sugestão) vira regra. 'Não mexer' não é aprendido.
    Devolve (regras novas, mensagens)."""
    novas: Dict[tuple, str] = {}
    conflito, mensagens = set(), []
    for linha in linhas:
        cor = escolhas.get(str(linha["id"]), "")
        if cor not in ptm.MAPA_MATERIAIS or cor == linha["sugerido"]:
            continue
        chave = _chave_da_linha(linha)
        if chave is None:
            mensagens.append("Não aprendi com %s: sem nome e sem cor de preenchimento única." % linha["rotulo"])
        elif novas.setdefault(chave, cor) != cor:
            conflito.add(chave)
    saida = [dict(r) for r in regras]
    for chave, cor in novas.items():
        if chave in conflito:
            mensagens.append("Não aprendi '%s': peças iguais nisso receberam materiais diferentes." % chave[1])
            continue
        saida = [r for r in saida if (r["tipo"], r["valor"].casefold()) != chave]
        regra = {"tipo": chave[0], "valor": chave[1], "material": cor}
        saida.insert(0, regra)
        mensagens.append("Regra aprendida: " + descrever_regra(regra))
    return saida, mensagens


def apagar(regras: Sequence[Dict[str, str]], tipo: str, valor: str) -> List[Dict[str, str]]:
    return [dict(r) for r in regras if (r["tipo"], r["valor"]) != (tipo, valor)]


def _valida(regra: Any) -> bool:
    if not isinstance(regra, dict) or regra.get("tipo") not in (TIPO_NOME, TIPO_FILL):
        return False
    valor = regra.get("valor")
    return isinstance(valor, str) and bool(valor.strip()) and regra.get("material") in ptm.MAPA_MATERIAIS


def ler_regras(pasta_programa: str) -> List[Dict[str, str]]:
    try:
        with open(os.path.join(pasta_programa, ARQUIVO_REGRAS), encoding="utf-8-sig") as f:
            return [r for r in json.load(f)["regras"] if _valida(r)]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def gravar_regras(pasta_programa: str, regras: Sequence[Dict[str, str]]) -> None:
    """Troca atômica; um arquivo estragado é guardado como .bak antes. Levanta OSError."""
    caminho = os.path.join(pasta_programa, ARQUIVO_REGRAS)
    if os.path.isfile(caminho):
        try:
            with open(caminho, encoding="utf-8-sig") as f:
                json.load(f)["regras"]
        except (ValueError, KeyError, TypeError):
            os.replace(caminho, caminho + ".bak")
    with open(caminho + ".novo", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"regras": list(regras)}, f, ensure_ascii=False, indent=1)
    os.replace(caminho + ".novo", caminho)
