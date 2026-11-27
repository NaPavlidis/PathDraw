"""Quantidades por peça, "encher a chapa", peças iguais e uma peça por página.

Em Python puro (o shapely é opcional, só para comparar contornos com nós
diferentes). Usado pelos dois encaixes (encaixe.py e contorno.py) e pelo
servico.py.

- Quantidade de uma peça: quantas vezes ela entra no encaixe, contando a
  original (1 = só a original; 0 = a peça fica de fora, onde está).
  ENCHER ('encher') = o máximo que couber: a peça entra por último e ocupa as
  sobras das chapas já abertas (sem nenhuma outra peça, enche uma chapa).
- Peças iguais: cópias da mesma peça na seleção (mesmo contorno, com
  tolerância, na mesma orientação) podem virar uma peça só com quantidade.
- Uma peça por página: cada peça distinta (com as cópias) é encaixada nas
  suas próprias chapas; os resultados são juntados num só, com as chapas
  nomeadas pela peça.
"""

from __future__ import annotations

import math
import time
from typing import Any, Callable, Dict, Hashable, Iterable, List, Optional, Sequence, Tuple, Union

from .geometria import PoligonoFuros, Ponto, area_poligonos, caixa
from .modelos import Colocacao, Resultado

ENCHER = "encher"
MAX_QUANTIDADE = 10000      # limite de uma quantidade digitada
LIMITE_ENCHER = 2000        # no máximo tantas cópias no "encher a chapa"
TOLERANCIA_IGUAIS = 0.3     # mm: duas peças são iguais se o contorno não difere mais que isto

Quantidade = Union[int, str]


class ErroQuantidade(ValueError):
    """Quantidade inválida; a mensagem é mostrada ao usuário."""


def ler_quantidade(valor: Any) -> Quantidade:
    """Um número inteiro de 0 a MAX_QUANTIDADE, ou ENCHER. Vazio/None = 1."""
    if valor is None:
        return 1
    if isinstance(valor, bool):
        raise ErroQuantidade("Quantidade inválida.")
    if isinstance(valor, (int, float)):
        if valor != valor or float(valor) != int(valor):
            raise ErroQuantidade("A quantidade tem que ser um número inteiro.")
        n = int(valor)
    else:
        t = str(valor).strip().lower()
        if not t:
            return 1
        if t in (ENCHER, "encher a chapa", "max", "máx", "maximo", "máximo", "*"):
            return ENCHER
        try:
            n = int(t)
        except ValueError:
            raise ErroQuantidade("Quantidade: '%s' não é um número inteiro." % str(valor).strip())
    if n < 0:
        raise ErroQuantidade("A quantidade não pode ser negativa.")
    if n > MAX_QUANTIDADE:
        raise ErroQuantidade("Quantidade: no máximo %d de cada peça." % MAX_QUANTIDADE)
    return n


def ler_quantidade_todas(valor: Any) -> int:
    """A quantidade do campo 'Quantidade para todas': um inteiro de 1 a MAX_QUANTIDADE.
    Vazio, 0, negativo, decimal, texto e 'encher' são recusados (ErroQuantidade com a mensagem)."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        raise ErroQuantidade("Digite a quantidade para todas as peças (um número inteiro, 1 ou mais).")
    try:
        n = ler_quantidade(valor)
    except ErroQuantidade as erro:
        raise ErroQuantidade("Quantidade para todas: " + str(erro))
    if n == ENCHER:
        raise ErroQuantidade("Quantidade para todas: use um número. 'Encher a chapa' se escolhe em cada peça.")
    if n < 1:
        raise ErroQuantidade("Quantidade para todas: use 1 ou mais (0 não coloca nenhuma peça).")
    return int(n)


def aplicar_a_todas(chaves: Iterable[Hashable], atuais: Optional[Dict[Hashable, Any]],
                    valor: Any) -> Tuple[Dict[Hashable, Any], List[Hashable]]:
    """Põe a mesma quantidade em todas as peças da lista. As que estão em 'encher a chapa' são
    MANTIDAS assim (não são trocadas por um número sem o usuário pedir). Devolve (novas, mantidas_encher):
    as quantidades (uma por chave) e as chaves que ficaram em 'encher'. ErroQuantidade se o valor for
    inválido (nada muda). Com as peças iguais agrupadas, cada linha (grupo) recebe o valor."""
    n = ler_quantidade_todas(valor)
    atuais = atuais or {}
    novas: Dict[Hashable, Any] = {}
    mantidas: List[Hashable] = []
    for chave in chaves:
        if str(atuais.get(chave, "")).strip().lower() == ENCHER:
            novas[chave] = ENCHER
            mantidas.append(chave)
        else:
            novas[chave] = n
    return novas, mantidas


def normalizar(ids: Iterable[Hashable], quantidades: Optional[Dict[Hashable, Any]]) -> Dict[Hashable, Quantidade]:
    """id -> quantidade (as que faltam valem 1). ErroQuantidade se alguma for inválida."""
    quantidades = quantidades or {}
    return {pid: ler_quantidade(quantidades.get(pid, 1)) for pid in ids}


def teto_encher(area_livre: float, area_peca: float, limite: int = LIMITE_ENCHER) -> int:
    """Quantas cópias, no máximo, podem caber: as peças (já com o espaço em volta) não se
    sobrepõem e ficam dentro da área livre, então n <= área livre / área da peça."""
    if area_peca <= 1e-9:
        return limite
    return max(0, min(limite, int(math.floor(area_livre / area_peca + 1e-9))))


def numerar_copias(res: Resultado) -> None:
    """Numera as colocações de cada peça na ordem em que foram postas: a primeira é a original
    (copia=0), as outras são as cópias 1, 2..."""
    vistos: Dict[Hashable, int] = {}
    novas: List[Colocacao] = []
    for c in res.colocacoes:
        k = vistos.get(c.peca_id, 0)
        vistos[c.peca_id] = k + 1
        if c.copia != k:
            c = _com_copia(c, k)
        novas.append(c)
    res.colocacoes = novas


def _com_copia(c: Colocacao, k: int) -> Colocacao:
    from dataclasses import replace
    return replace(c, copia=k)


# ---------------------------------------------------------------- peças iguais

class Assinatura:
    """O contorno de uma peça relativo ao canto da caixa, para comparar com outras."""

    __slots__ = ("indice", "largura", "altura", "area", "aneis", "linhas", "forma")

    def __init__(self, indice: int, poligonos: Sequence[PoligonoFuros], linhas: Sequence[Sequence[Ponto]] = ()):
        self.indice = indice
        todos = [e for e, _f in poligonos] + [list(l) for l in linhas]
        x0, y0, x1, y1 = caixa(todos)
        self.largura, self.altura = x1 - x0, y1 - y0
        self.area = area_poligonos(poligonos)
        self.aneis = [[(x - x0, y - y0) for x, y in anel]
                      for externo, furos in poligonos for anel in [externo] + list(furos)]
        self.linhas = [[(x - x0, y - y0) for x, y in l] for l in linhas]
        self.forma = (len(poligonos), tuple(len(f) for _e, f in poligonos), len(linhas))


def _pontos_iguais(a: Sequence[Ponto], b: Sequence[Ponto], tol: float) -> bool:
    if len(a) != len(b):
        return False
    return all(abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol for p, q in zip(a, b))


def iguais(a: Assinatura, b: Assinatura, tol: float = TOLERANCIA_IGUAIS) -> bool:
    """Mesma peça na mesma orientação (a não ser pela posição), com tolerância em mm."""
    if abs(a.largura - b.largura) > tol or abs(a.altura - b.altura) > tol:
        return False
    perimetro = 2 * (a.largura + a.altura)
    if abs(a.area - b.area) > max(tol * perimetro, 1e-6):
        return False
    if a.forma != b.forma or len(a.aneis) != len(b.aneis) or len(a.linhas) != len(b.linhas):
        return _iguais_shapely(a, b, tol)
    # cópias feitas no Corel (Ctrl+D, copiar e colar) têm os mesmos nós, na mesma ordem
    if all(_pontos_iguais(p, q, tol) for p, q in zip(a.aneis, b.aneis)) and \
            all(_pontos_iguais(p, q, tol) for p, q in zip(a.linhas, b.linhas)):
        return True
    return _iguais_shapely(a, b, tol)


def _iguais_shapely(a: Assinatura, b: Assinatura, tol: float) -> bool:
    """Contornos com nós diferentes: compara os desenhos (precisa do shapely)."""
    if a.linhas or b.linhas:
        return False
    try:
        from shapely.geometry import Polygon
    except ImportError:
        return False

    def geometria(s: Assinatura):
        partes = [Polygon(anel) for anel in s.aneis if len(anel) >= 3]
        g = None
        for p in sorted(partes, key=lambda p: -abs(p.area)):
            p = p if p.is_valid else p.buffer(0)
            g = p if g is None else g.symmetric_difference(p)
        return g

    try:
        ga, gb = geometria(a), geometria(b)
        if ga is None or gb is None:
            return False
        diferenca = ga.symmetric_difference(gb).area
        return diferenca <= max(tol * max(ga.length, 1e-6) * 0.5, 1e-6)
    except Exception:  # noqa: BLE001 - geometria estranha: considera diferente
        return False


def agrupar_iguais(assinaturas: Sequence[Assinatura], tol: float = TOLERANCIA_IGUAIS) -> List[List[int]]:
    """Grupos de peças iguais (índices de `assinaturas`, na ordem em que aparecem). Cada peça
    está em exatamente um grupo; o primeiro de cada grupo é o representante."""
    ordem = sorted(range(len(assinaturas)), key=lambda i: (assinaturas[i].largura, assinaturas[i].altura))
    grupo_de: Dict[int, int] = {}
    representantes: List[int] = []
    # comparação só com as peças de largura parecida (a lista está ordenada pela largura)
    for pos, i in enumerate(ordem):
        a = assinaturas[i]
        achou = None
        for r in representantes:
            b = assinaturas[r]
            if abs(a.largura - b.largura) > tol or abs(a.altura - b.altura) > tol:
                continue
            if iguais(b, a, tol):
                achou = r
                break
        if achou is None:
            representantes.append(i)
            grupo_de[i] = i
        else:
            grupo_de[i] = achou
    grupos: Dict[int, List[int]] = {}
    for i in range(len(assinaturas)):
        grupos.setdefault(grupo_de[i], []).append(i)
    saida = [sorted(g) for g in grupos.values()]
    saida.sort(key=lambda g: g[0])
    return saida


# ---------------------------------------------------------------- uma peça por página

def nome_chapa(nome: str, k: int, n: int) -> str:
    """'Peça A' (uma chapa só) ou 'Peça A (2/3)'."""
    return nome if n <= 1 else "%s (%d/%d)" % (nome, k + 1, n)


def juntar(partes: Sequence[Tuple[str, Resultado]], chapa_largura: float, chapa_altura: float,
           margem: float, espaco: float) -> Resultado:
    """Junta os resultados de cada peça (cada um com as suas chapas) num só: as chapas de cada
    parte vêm depois das da anterior e ganham o nome da peça."""
    final = Resultado(chapa_largura, chapa_altura, margem, espaco, separado=True)
    base = 0
    modos = set()
    heuristicas = []
    for nome, r in partes:
        modos.add(r.modo)
        heuristicas.append(r.heuristica)
        if r.sobra and not final.sobra:
            final.sobra, final.lado_sobra = r.sobra, r.lado_sobra
        for c in r.colocacoes:
            final.colocacoes.append(_na_chapa(c, base + c.chapa))
        final.nomes_chapas += [nome_chapa(nome, k, r.n_chapas) for k in range(r.n_chapas)]
        final.nao_couberam += list(r.nao_couberam)
        final.pedidas.update(r.pedidas)
        final.encher += [p for p in r.encher if p not in final.encher]
        final.nomes_pecas.update(r.nomes_pecas)
        for a in r.avisos:
            if a not in final.avisos:
                final.avisos.append(a)
        final.segundos += r.segundos
        base += r.n_chapas
    final.n_chapas = base
    final.modo = modos.pop() if len(modos) == 1 else ("contorno" if "contorno" in modos else "retangulo")
    final.heuristica = "separado: " + ", ".join(h for h in heuristicas if h)
    return final


def _na_chapa(c: Colocacao, chapa: int) -> Colocacao:
    from dataclasses import replace
    return replace(c, chapa=chapa)


def encaixar_separado(funcao: Callable[..., Resultado], pecas: Sequence[Any], chapa_largura: float,
                      chapa_altura: float, quantidades: Optional[Dict[Hashable, Any]] = None,
                      nomes: Optional[Dict[Hashable, str]] = None, espaco: float = 0.0, margem: float = 0.0,
                      progresso: Optional[Callable[[int, int], None]] = None,
                      limite_tempo: Optional[float] = None, **kw: Any) -> Resultado:
    """Cada peça distinta (com as suas cópias) nas suas próprias chapas.

    funcao: encaixe.encaixar ou contorno.encaixar_contorno (chamada uma vez por peça, com
    quantidades={id: q}). limite_tempo: o total, repartido entre as peças (só no contorno).
    O progresso vai de 0 ao total de peças distintas (cada peça avança a sua fatia).
    """
    qtd = normalizar([p.id for p in pecas], quantidades)
    nomes = nomes or {}
    ativas = [p for p in pecas if qtd[p.id] != 0]
    n = max(1, len(ativas))
    inicio = time.monotonic()
    partes: List[Tuple[str, Resultado]] = []
    escala = 1000
    total = n * escala
    pedidas_zero = {p.id: 0 for p in pecas if qtd[p.id] == 0}
    for k, p in enumerate(ativas):
        def sub(feitas: int, tot: int, k=k) -> None:
            if progresso is not None:
                progresso(min(total - 1, k * escala + int(escala * feitas / max(1, tot))), total)

        extra = dict(kw)
        if limite_tempo is not None:
            restante = max(0.0, float(limite_tempo) - (time.monotonic() - inicio))
            extra["limite_tempo"] = max(1.0, restante / (n - k))
        r = funcao([p], chapa_largura, chapa_altura, espaco=espaco, margem=margem,
                   quantidades={p.id: qtd[p.id]}, progresso=sub, **extra)
        nome = nomes.get(p.id) or ("Peça %d" % (p.id + 1) if isinstance(p.id, int) else str(p.id))
        r.nomes_pecas.setdefault(p.id, nome)
        partes.append((nome, r))
    final = juntar(partes, chapa_largura, chapa_altura, margem, espaco)
    final.pedidas.update(pedidas_zero)
    final.nomes_pecas.update({pid: nm for pid, nm in nomes.items() if pid not in final.nomes_pecas})
    final.segundos = time.monotonic() - inicio
    if progresso is not None:
        progresso(total, total)
    return final


__all__ = ["ENCHER", "LIMITE_ENCHER", "MAX_QUANTIDADE", "TOLERANCIA_IGUAIS", "ErroQuantidade", "ler_quantidade",
           "ler_quantidade_todas", "aplicar_a_todas", "normalizar", "teto_encher", "numerar_copias", "Assinatura", "iguais", "agrupar_iguais",
           "nome_chapa", "juntar", "encaixar_separado"]
