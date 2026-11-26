"""Trace-Draw: encaixa (nesting) as peças selecionadas no CorelDRAW.

Uso rápido (com o CorelDRAW aberto e as peças selecionadas):
    py trace_draw.py --chapa 600x400 --espaco 3 --margem 5
Sem argumentos, o programa pergunta as opções uma a uma.
Veja todas as opções com:  py trace_draw.py --help
"""

from __future__ import annotations

import argparse
import re
import sys
from typing import Callable, List, Optional, Tuple

from nesting import ErroEncaixe

VERSAO = "2.0"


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
        prog="trace_draw",
        description="Encaixa as peças selecionadas no CorelDRAW no menor espaço possível "
        "(pelo contorno real de cada peça ou pelo retângulo envolvente). Medidas em mm.",
    )
    p.add_argument("--chapa", type=chapa, metavar="LxA",
                   help="tamanho da chapa em mm, ex.: 600x400 (padrão: tamanho da página atual)")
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
    p.add_argument("--separar-grupos", action="store_true",
                   help="cada parte de um grupo vira uma peça (padrão: o grupo é uma peça só)")
    p.add_argument("--pagina-inteira", action="store_true",
                   help="usa todas as formas da página atual, não só a seleção")
    p.add_argument("--mesma-pagina", action="store_true",
                   help="quando precisar de várias chapas, põe as chapas lado a lado na "
                   "mesma página em vez de criar páginas novas")
    p.add_argument("--manter-pagina", action="store_true",
                   help="não muda o tamanho da página atual para o da chapa")
    p.add_argument("--simular", action="store_true",
                   help="só calcula e mostra o relatório, sem mexer no desenho")
    p.add_argument("--perguntar", action="store_true",
                   help="pergunta as opções uma a uma (é o que acontece sem argumentos)")
    p.add_argument("--version", action="version", version="Trace-Draw " + VERSAO)
    return p


def perguntar(args: argparse.Namespace, entrada: Callable[[str], str] = input) -> argparse.Namespace:
    """Modo simples: pergunta cada opção; Enter aceita o valor entre colchetes."""
    print("Trace-Draw %s - encaixe de peças no CorelDRAW" % VERSAO)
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

    args.chapa = pedir("Tamanho da chapa em mm (LxA; vazio = tamanho da página)",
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
def executar(args: argparse.Namespace, conectar: Optional[Callable] = None) -> int:
    import corel
    import servico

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
            op = {"espaco": args.espaco, "margem": args.margem, "rotacao": args.rotacao,
                  "modo": getattr(args, "modo", "contorno"), "precisao": getattr(args, "precisao", "equilibrado"),
                  "limite_tempo": getattr(args, "limite_tempo", 60.0)}
            print("Encaixando %d peça(s) %s..." % (len(formas), "pelo contorno" if servico.modo_efetivo(op) ==
                                                    "contorno" else "por retângulo"))
            avisos_antes = len(ponte.avisos)
            resultado, problemas, avisos = servico.calcular(ponte, formas, op, largura, altura,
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
            )
            print("\nPronto. Para desfazer tudo, use Ctrl+Z uma vez no CorelDRAW.")
            return 0
    except (corel.ErroCorel, ErroEncaixe) as erro:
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
