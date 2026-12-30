"""Os arquivos do 'Trocar base' pronto para o PathToMesh: nomes, SVG leve e validação. Python puro.

SVG leve = o do catálogo (exportado pelo Corel): as imagens ficam em arquivos ao lado, em `<nome>_Images/`, e não
embutidas; cada <image> tem x, y, width e height, sem transform. A validação usa a tabela do PathToMesh
(vendor/pathtomesh): só vale a cor de contorno EXATA."""
from __future__ import annotations

import base64
import binascii
import os
import re
from typing import Any, Dict, List, Sequence, Tuple

from catalogo import conferencia as cf
from vendor.pathtomesh import infos_svg as ptm

SUFIXO_CDR = "-pronto"
VERSAO_CDR = 25
BASES_EXIGIDAS = ("#f58634", "#3e4095")
HEX_ADESIVO = "#ec268f"
_RE_IMAGEM = re.compile(r"<image\b[^>]*>")
_RE_DADOS = re.compile(r'(?:xlink:)?href="data:image/(png|jpeg|jpg);base64,([^"]*)"')
_RE_MATRIZ = re.compile(r'\s+transform="matrix\(([^)]*)\)"')


class ErroPronto(ValueError):
    """A etapa falhou; a mensagem diz o motivo."""


# ---------------------------------------------------------------- nomes
def mesmo_arquivo(a: str, b: str) -> bool:
    if not a or not b:
        return False
    try:
        if os.path.samefile(a, b):
            return True
    except OSError:
        pass
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def destinos(documento: str, titulo: str = "", pasta: str = "") -> Dict[str, str]:
    """{'pasta', 'nome', 'cdr', 'svg'}: ao lado do original (`documento`, '' = caminho desconhecido), ou na pasta
    escolhida. O CDR tem sempre nome novo; o SVG vai para a subpasta SVG com o nome do troféu, como no catálogo."""
    pasta = (pasta or "").strip() or (os.path.dirname(documento) if documento else "")
    if not pasta:
        raise ErroPronto("não sei em que pasta está o arquivo aberto: escolha a pasta em 'Salvar em'")
    if not os.path.isdir(pasta):
        raise ErroPronto("a pasta não existe: %s" % pasta)
    aberto = os.path.splitext(os.path.basename(documento.replace("\\", "/")))[0].strip() or titulo.strip()
    nome = re.sub(r"\.cdr$", "", aberto, flags=re.I)
    if nome.lower().endswith(SUFIXO_CDR):
        nome = nome[:-len(SUFIXO_CDR)]
    nome = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", nome) or "trofeu"
    d = {"pasta": pasta, "nome": nome, "cdr": os.path.join(pasta, nome + SUFIXO_CDR + ".cdr"),
         "svg": os.path.join(pasta, "SVG", nome + ".svg")}
    # o aberto já é um '-pronto': nunca por cima dele
    return outro_nome(d) if (nome + SUFIXO_CDR).lower() == aberto.lower() and os.path.exists(d["cdr"]) else d


def existentes(d: Dict[str, str]) -> List[str]:
    return [d[k] for k in ("cdr", "svg") if os.path.exists(d[k])]


def outro_nome(d: Dict[str, str]) -> Dict[str, str]:
    """Os mesmos destinos com ' (2)', ' (3)'... até nenhum dos dois existir."""
    for n in range(2, 1000):
        nome = "%s (%d)" % (d["nome"], n)
        novo = dict(d, nome=nome, cdr=os.path.join(d["pasta"], nome + SUFIXO_CDR + ".cdr"),
                    svg=os.path.join(d["pasta"], "SVG", nome + ".svg"))
        if not existentes(novo):
            return novo
    raise ErroPronto("há arquivos demais com este nome na pasta")


# ---------------------------------------------------------------- SVG leve
def _numeros(texto: str) -> List[float]:
    return [float(v) for v in re.split(r"[\s,]+", texto.strip()) if v]


def _posicao_direta(tag: str) -> str:
    """matrix(a 0 0 d e f) vira x/y/width/height (como no SVG do Corel); girada ou espelhada fica como está."""
    m = _RE_MATRIZ.search(tag)
    w, h = (re.search(r'\s%s="([-\d.eE+]+)"' % n, tag) for n in ("width", "height"))
    if not m or not w or not h or re.search(r'\s[xy]="', tag):
        return tag
    v = _numeros(m.group(1))
    if len(v) != 6 or abs(v[1]) > 1e-9 or abs(v[2]) > 1e-9 or v[0] <= 0 or v[3] <= 0:
        return tag
    caixa = ' x="%.4f" y="%.4f" width="%.4f" height="%.4f"' % (
        v[4], v[5], float(w.group(1)) * v[0], float(h.group(1)) * v[3])
    tag = _RE_MATRIZ.sub("", tag, count=1)
    tag = re.sub(r'\s(?:width|height)="[-\d.eE+]+"', "", tag)
    return tag.replace("<image", "<image" + caixa, 1)


def separar_imagens(svg: str, nome: str) -> Tuple[str, Dict[str, bytes]]:
    """(SVG sem imagem embutida, {arquivo: bytes}). Os arquivos vão em `<nome>_Images/`."""
    arquivos: Dict[str, bytes] = {}
    por_dados: Dict[bytes, str] = {}

    def trocar(m: Any) -> str:
        tag = m.group(0)
        d = _RE_DADOS.search(tag)
        if not d:
            return tag
        try:
            dados = base64.b64decode(d.group(2), validate=True)
        except (binascii.Error, ValueError):
            raise ErroPronto("uma imagem do SVG saiu ilegível")
        if dados not in por_dados:
            por_dados[dados] = "%s_ImgID%d.%s" % (nome, len(por_dados) + 1, d.group(1).replace("jpeg", "jpg"))
            arquivos[por_dados[dados]] = dados
        href = "%s_Images\\%s" % (nome, por_dados[dados])          # a barra do Corel, que o PathToMesh já lê
        href = href.replace("&", "&amp;")
        return _posicao_direta(tag[:d.start()] + 'xlink:href="%s"' % href + tag[d.end():])

    saida = _RE_IMAGEM.sub(trocar, svg)
    if arquivos and "xmlns:xlink" not in saida:
        saida = saida.replace("<svg ", '<svg xmlns:xlink="http://www.w3.org/1999/xlink" ', 1)
    return saida, arquivos


# ---------------------------------------------------------------- validação
def validar(svg: str, arquivos: Dict[str, bytes], adesivos: int, exigir_base: bool = True) -> Dict[str, Any]:
    """`exigir_base`: as duas chapas têm de estar lá (só quando foi o PathDraw que pôs a base). {'erros' (impedem gravar), 'materiais' {cor: quantas}, 'sem_material' [rótulo e cor], 'linhas'}."""
    itens = cf.itens_do_svg(svg)
    com_material = {i.chave for i in itens if ptm.identificar_material(i.cor)} - {None}
    cores: Dict[str, int] = {}
    sem: List[str] = []
    for i in itens:
        if ptm.identificar_material(i.cor):
            cores[i.cor] = cores.get(i.cor, 0) + 1
        elif i.cor:
            sem.append("%s (contorno %s)" % (i.rotulo, i.cor))
        elif cf.classificar(i, com_material) == "solto":
            sem.append("%s (sem contorno)" % i.rotulo)
    erros = ["falta a chapa %s (contorno %s)" % (ptm.MAPA_MATERIAIS[c]["nome_material"], c)
             for c in BASES_EXIGIDAS if exigir_base and cores.get(c) != 1]
    if cores.get(HEX_ADESIVO, 0) < adesivos:
        erros.append("só %d de %d adesivo(s) com o contorno %s" % (cores.get(HEX_ADESIVO, 0), adesivos, HEX_ADESIVO))
    tags = _RE_IMAGEM.findall(svg)
    if any("data:" in t for t in tags):
        erros.append("sobrou imagem embutida")
    if len(tags) < adesivos:
        erros.append("só %d imagem(ns) para %d adesivo(s)" % (len(tags), adesivos))
    if any(not dados for dados in arquivos.values()):
        erros.append("uma imagem saiu vazia")
    linhas = ["SVG pelo leitor do PathToMesh: " + ", ".join(
        "%d %s" % (n, ptm.MAPA_MATERIAIS[c]["nome_material"]) for c, n in sorted(cores.items()))
        + "; %d imagem(ns)" % len(tags)]
    return {"erros": erros, "materiais": cores, "sem_material": sem, "linhas": linhas}


def resumir(nomes: Sequence[str], maximo: int = 8) -> str:
    return "; ".join(nomes[:maximo]) + (" e mais %d" % (len(nomes) - maximo) if len(nomes) > maximo else "")
