"""PathDraw: encaixa (nesting) as peças selecionadas no CorelDRAW.

Uso rápido (com o CorelDRAW aberto e as peças selecionadas):
    py pathdraw.py --chapa 600x400 --espaco 3 --margem 5
Sem argumentos, o programa pergunta as opções uma a uma.
Veja todas as opções com:  py pathdraw.py --help
"""

from __future__ import annotations

import argparse
import re
import sys
from typing import Any, Callable, List, Optional, Tuple

from nesting import ErroEncaixe
from nesting.quantidades import ErroQuantidade

VERSAO = "2.1"


# ------------------------------------------------------------- conversões
def numero(texto: str) -> float:
    """Aceita vírgula ou ponto como decimal: '2,5' -> 2.5."""
    try:
        return float(str(texto).strip().replace(",", "."))
    except ValueError:
        raise argparse.ArgumentTypeError("número inválido: %r" % texto)


def medida(texto: str) -> float:
    v = numero(texto)
    if v < 0:
        raise argparse.ArgumentTypeError("a medida não pode ser negativa: %r" % texto)
    return v


def chapa(texto: str) -> Tuple[float, float]:
    """'600x400', '600 X 400', '600*400' ou '1220,5x2440' -> (largura, altura) em mm."""
    partes = re.split(r"\s*[xX*×]\s*", str(texto).strip())
    if len(partes) != 2:
        raise argparse.ArgumentTypeError("use LARGURAxALTURA em mm, ex.: 600x400")
    largura, altura = numero(partes[0]), numero(partes[1])
    if largura <= 0 or altura <= 0:
        raise argparse.ArgumentTypeError("a chapa precisa ter largura e altura maiores que zero")
    return largura, altura


def quantidade(texto: str) -> Tuple[Any, Any]:
    """'5' (todas as peças) ou '2=5' (a peça 2 da seleção, contando de 1) -> (chave, quantidade)."""
    from nesting.quantidades import ErroQuantidade, ler_quantidade
    t = str(texto).strip()
    if "=" in t:
        p, q = t.split("=", 1)
        try:
            n = int(p.strip())
        except ValueError:
            raise argparse.ArgumentTypeError("use P=N (P = número da peça na seleção, a partir de 1): %r" % texto)
        if n < 1:
            raise argparse.ArgumentTypeError("o número da peça começa em 1: %r" % texto)
        chave: Any = n - 1
    else:
        chave, q = "*", t
    try:
        return chave, ler_quantidade(q)
    except ErroQuantidade as erro:
        raise argparse.ArgumentTypeError(str(erro))


def quantidade_todas(texto: str) -> int:
    """Para --quantidade-todas: inteiro de 1 a 10000 (0, negativo, texto e 'encher' são recusados)."""
    from nesting.quantidades import ErroQuantidade, ler_quantidade_todas
    try:
        return ler_quantidade_todas(texto)
    except ErroQuantidade as erro:
        raise argparse.ArgumentTypeError(str(erro))


def numero_peca(texto: str) -> int:
    try:
        n = int(str(texto).strip())
    except ValueError:
        raise argparse.ArgumentTypeError("número da peça inválido: %r" % texto)
    if n < 1:
        raise argparse.ArgumentTypeError("o número da peça começa em 1: %r" % texto)
    return n - 1


def inteiro(texto: str) -> int:
    try:
        n = int(str(texto).strip())
    except ValueError:
        raise argparse.ArgumentTypeError("número inteiro inválido: %r" % texto)
    if n < 0:
        raise argparse.ArgumentTypeError("não pode ser negativo: %r" % texto)
    return n


def rotacao(texto: str) -> bool:
    """'0' / 'nao' = nunca girar; '90', '0,90', 'sim' = pode girar 90 graus."""
    t = str(texto).strip().lower().replace(" ", "")
    if t in ("0", "nao", "não", "n", "no", "off"):
        return False
    if t in ("90", "0,90", "0/90", "sim", "s", "yes", "on"):
        return True
    raise argparse.ArgumentTypeError("use --rotacao 0 (não girar) ou --rotacao 90 (pode girar)")


# -------------------------------------------------------------- argumentos
def criar_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pathdraw",
        description="Encaixa as peças selecionadas no CorelDRAW no menor espaço possível "
        "(pelo contorno real de cada peça ou pelo retângulo envolvente). Medidas em mm.",
    )
    p.add_argument("--chapa", type=chapa, metavar="LxA",
                   help="tamanho da página em mm, ex.: 600x400 (padrão: tamanho da página atual)")
    p.add_argument("--espaco", type=medida, default=3.0, metavar="MM",
                   help="espaço mínimo entre as peças, em mm (padrão: 3)")
    p.add_argument("--margem", type=medida, default=5.0, metavar="MM",
                   help="margem livre na borda da chapa, em mm (padrão: 5)")
    p.add_argument("--rotacao", type=rotacao, default=True, metavar="0|90",
                   help="90 = pode girar as peças (padrão; pelo contorno: 0/90/180/270, ou de 45 em "
                   "45 na precisão máxima); 0 = nunca girar")
    p.add_argument("--modo", choices=("contorno", "retangulo"), default="contorno",
                   help="contorno = pelo desenho real, peças entram nos furos e vãos (padrão; "
                   "precisa do shapely); retangulo = pela caixa de cada peça (v1, rápido)")
    p.add_argument("--precisao", choices=("rapido", "equilibrado", "maximo"), default="equilibrado",
                   help="precisão do encaixe pelo contorno (padrão: equilibrado)")
    p.add_argument("--limite-tempo", type=numero, default=60.0, metavar="S",
                   help="segundos para o encaixe pelo contorno procurar algo melhor (padrão: 60)")
    p.add_argument("--sobra", choices=("retangular", "maximo"), default="retangular",
                   help="retangular = o conjunto encaixado o mais retangular possível, para a sobra da "
                   "chapa ser um retângulo inteiro, fácil de reaproveitar (padrão); maximo = só o "
                   "aproveitamento conta")
    p.add_argument("--lado-sobra", choices=("direita", "embaixo", "esquerda", "cima"), default="direita",
                   help="onde fica a sobra retangular (padrão: direita)")
    p.add_argument("--marcar-sobra", action="store_true",
                   help="ao encaixar, desenha um retângulo de contorno fino na sobra, numa camada "
                   "'Sobra' (que não imprime)")
    p.add_argument("--separar-grupos", action="store_true",
                   help="cada parte de um grupo vira uma peça (padrão: o grupo é uma peça só)")
    p.add_argument("--quantidade", type=quantidade, action="append", default=[], metavar="N|P=N",
                   help="quantas de cada peça, contando a original: N vale para todas; P=N só para a peça P "
                   "(a ordem da seleção, a partir de 1). Pode repetir. As cópias são criadas no Corel")
    p.add_argument("--quantidade-todas", type=quantidade_todas, default=None, metavar="N",
                   help="a mesma quantidade N (1 ou mais) em todas as peças da seleção de uma vez; depois "
                   "--quantidade P=N e --encher P ajustam peças individuais (e valem mais que esta)")
    p.add_argument("--encher", type=numero_peca, action="append", default=[], metavar="P",
                   help="encher a chapa com a peça P (o máximo que couber nas sobras). Pode repetir")
    p.add_argument("--agrupar-iguais", action="store_true",
                   help="peças iguais da seleção viram uma peça só, com a quantidade = quantas existem")
    p.add_argument("--separar-paginas", action="store_true",
                   help="cada peça distinta (com as cópias) nas suas próprias páginas novas, com o nome da peça")
    p.add_argument("--max-chapas", type=inteiro, default=0, metavar="N",
                   help="no máximo N chapas (0 = sem limite; o que não couber é avisado)")
    p.add_argument("--pagina-inteira", action="store_true",
                   help="usa todas as formas da página atual, não só a seleção")
    p.add_argument("--mesma-pagina", action="store_true",
                   help="quando precisar de várias chapas, põe as chapas lado a lado na "
                   "mesma página em vez de criar páginas novas")
    p.add_argument("--manter-pagina", action="store_true",
                   help="não muda o tamanho da página atual para o da chapa")
    p.add_argument("--adesivo", action="store_true",
                   help="em vez de encaixar: agrupa os objetos em pilhas (um em cima do outro); cada pilha "
                   "vira um bitmap em PowerClip dentro da cópia do objeto de baixo (sem mudar de lugar)")
    p.add_argument("--dpi", default=None, metavar="N",
                   help="resolução do bitmap do --adesivo (padrão: 300)")
    p.add_argument("--modo-cor", choices=("auto", "cmyk", "rgb"), default="auto",
                   help="cor do bitmap do --adesivo (auto = a do documento; padrão: auto)")
    p.add_argument("--pronto-svg", action="store_true",
                   help="em vez de encaixar: deixa as peças com as cores do PathToMesh (PowerClip = contorno "
                   "magenta; sem contorno = branco; sem preenchimento = preto; cores existentes ficam)")
    p.add_argument("--regras-antigas", action="store_true",
                   help="no --pronto-svg: liga também as regras antigas (maior lado acima do limite = 10%% "
                   "preto; gradiente = chapada + contorno vermelho). Desligadas por padrão")
    p.add_argument("--limite-mdf6", default=None, metavar="MM",
                   help="no --pronto-svg com --regras-antigas: maior lado acima disso = MDF 6 mm (padrão: 320)")
    p.add_argument("--simular", action="store_true",
                   help="só calcula e mostra o relatório, sem mexer no desenho")
    p.add_argument("--perguntar", action="store_true",
                   help="pergunta as opções uma a uma (é o que acontece sem argumentos)")
    p.add_argument("--version", action="version", version="PathDraw " + VERSAO)
    return p


def perguntar(args: argparse.Namespace, entrada: Callable[[str], str] = input) -> argparse.Namespace:
    """Modo simples: pergunta cada opção; Enter aceita o valor entre colchetes."""
    print("PathDraw %s - encaixe de peças no CorelDRAW" % VERSAO)
    print("Aperte Enter para aceitar o valor entre [colchetes].\n")

    def pedir(texto, conversor, padrao, padrao_txt):
        while True:
            r = entrada("%s [%s]: " % (texto, padrao_txt)).strip()
            if not r:
                return padrao
            try:
                return conversor(r)
            except argparse.ArgumentTypeError as erro:
                print("  -> %s" % erro)

    def sim_nao(r: str) -> bool:
        t = r.strip().lower()
        if t in ("s", "sim", "y", "yes"):
            return True
        if t in ("n", "nao", "não", "no"):
            return False
        raise argparse.ArgumentTypeError("responda s ou n")

    args.chapa = pedir("Tamanho da página em mm (LxA; vazio = tamanho da página atual)",
                       chapa, args.chapa, "página" if args.chapa is None else "%gx%g" % args.chapa)
    args.espaco = pedir("Espaço entre as peças (mm)", medida, args.espaco, "%g" % args.espaco)
    args.margem = pedir("Margem da chapa (mm)", medida, args.margem, "%g" % args.margem)
    args.rotacao = pedir("Pode girar as peças 90 graus? (s/n)", sim_nao, args.rotacao,
                         "s" if args.rotacao else "n")
    args.pagina_inteira = pedir("Usar a página inteira em vez da seleção? (s/n)", sim_nao,
                                args.pagina_inteira, "s" if args.pagina_inteira else "n")
    print()
    return args


# -------------------------------------------------------------- programa
def executar_acabamento(args: argparse.Namespace, conectar: Optional[Callable] = None) -> int:
    """--adesivo / --pronto-svg: roda a função na seleção e imprime o relatório (uma linha por peça)."""
    import corel
    import servico

    funcao = "adesivo" if args.adesivo else "svg"
    dados = {"modo_cor": args.modo_cor, "pagina_inteira": args.pagina_inteira,
             "regras_antigas": bool(getattr(args, "regras_antigas", False))}
    if args.dpi is not None:
        dados["dpi"] = args.dpi
    if args.limite_mdf6 is not None:
        dados["limite_mdf6"] = args.limite_mdf6
    r = servico.acabamento(funcao, dados, conectar=conectar or corel.conectar)
    for aviso in r["avisos"]:
        print("Aviso: " + aviso)
    for linha in r["linhas"]:
        print(linha)
    print(("" if r["ok"] else "Erro: ") + r["mensagem"])
    return 0 if r["ok"] else 2


def executar(args: argparse.Namespace, conectar: Optional[Callable] = None) -> int:
    import corel
    import servico

    if getattr(args, "adesivo", False) or getattr(args, "pronto_svg", False):
        if getattr(args, "adesivo", False) and getattr(args, "pronto_svg", False):
            print("Erro: use --adesivo ou --pronto-svg, um de cada vez (rode o adesivo primeiro).")
            return 2
        return executar_acabamento(args, conectar)
    conectar = conectar or corel.conectar
    try:
        ponte = corel.PonteCorel(conectar())
        with ponte.em_milimetros():
            formas = ponte.ler_formas(pagina_inteira=args.pagina_inteira)
            if getattr(args, "separar_grupos", False):
                formas = ponte.separar_grupos(formas)
            for aviso in ponte.avisos:
                print("Aviso: " + aviso)
            if not formas:
                print("Nenhuma peça para encaixar. Selecione as peças no CorelDRAW "
                      "(ou use --pagina-inteira) e rode de novo.")
                return 1
            largura, altura = corel.tamanho_chapa(ponte, args.chapa)
            por_indice = {}
            if getattr(args, "quantidade_todas", None):
                por_indice["*"] = args.quantidade_todas      # as individuais (abaixo) valem mais
            for chave, q in getattr(args, "quantidade", []) or []:
                por_indice[chave] = q
            for indice in getattr(args, "encher", []) or []:
                por_indice[indice] = "encher"
            op = {"espaco": args.espaco, "margem": args.margem, "rotacao": args.rotacao,
                  "modo": getattr(args, "modo", "contorno"), "precisao": getattr(args, "precisao", "equilibrado"),
                  "limite_tempo": getattr(args, "limite_tempo", 60.0),
                  "agrupar_iguais": getattr(args, "agrupar_iguais", False),
                  "separar_paginas": getattr(args, "separar_paginas", False),
                  "max_chapas": getattr(args, "max_chapas", 0), "quantidades_por_indice": por_indice,
                  "sobra": getattr(args, "sobra", "retangular"), "lado_sobra": getattr(args, "lado_sobra", "direita")}
            print("Encaixando %d peça(s) %s..." % (len(formas), "pelo contorno" if servico.modo_efetivo(op) ==
                                                    "contorno" else "por retângulo"))
            avisos_antes = len(ponte.avisos)
            resultado, problemas, avisos, lote = servico.calcular(ponte, formas, op, largura, altura,
                                                                  lambda fracao, texto: None, 0.0, 1.0)
            for aviso in ponte.avisos[avisos_antes:] + avisos:
                print("Aviso: " + aviso)
            if problemas:  # não deveria acontecer; protege o desenho
                print("Erro interno no encaixe, nada foi movido:")
                for linha in problemas[:10]:
                    print("  - " + linha)
                return 3
            print(resultado.relatorio())
            if args.simular:
                print("\n(simulação: nada foi movido)")
                return 0
            if not resultado.colocacoes:
                return 1
            ponte.aplicar(
                resultado, formas,
                ajustar_pagina=bool(args.chapa) and not args.manter_pagina,
                mesma_pagina=args.mesma_pagina,
                exemplares=lote.exemplares, paginas_por_peca=bool(op["separar_paginas"]),
                marcar_sobra=bool(getattr(args, "marcar_sobra", False)),
            )
            print("\nPronto. Para desfazer tudo, use Ctrl+Z uma vez no CorelDRAW.")
            return 0
    except (corel.ErroCorel, ErroEncaixe, ErroQuantidade) as erro:
        print("Erro: %s" % erro)
        diagnostico = getattr(erro, "diagnostico_texto", "")
        if diagnostico:
            print("\n" + diagnostico)
        return 2


def main(argv: Optional[List[str]] = None, conectar: Optional[Callable] = None,
         entrada: Callable[[str], str] = input) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    args = criar_parser().parse_args(argv)
    if not argv or args.perguntar:
        args = perguntar(args, entrada)
    return executar(args, conectar)


if __name__ == "__main__":
    sys.exit(main())
