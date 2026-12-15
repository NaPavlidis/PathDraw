#!/usr/bin/env python3
"""Balanço de tempo do PathDraw (Python puro, sem Corel): lê os logs `tempo-*.log` e gera um relatório em markdown.

Uso:
    python3 ferramentas/balanco_tempo.py --logs <pasta com tempo-*.log> --desde AAAA-MM-DD --ate AAAA-MM-DD --saida balanco.md

Lê tanto os logs gravados pelo programa (`registro_tempo.py`) quanto os higienizados da branch 'logs' e logs
resumidos (linhas `HH:MM:SS.mmm [+tempo] TIPO texto`; o que não tem esse formato é ignorado). Log incompleto
não quebra: execução sem RESUMO conta como 'interrompida', com a última etapa vista.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import statistics
import sys
from typing import Dict, List, Optional

TIPOS = ("EXECUÇÃO", "INÍCIO", "FIM", "OBJETO", "COM", "LENTO", "BATIMENTO", "RESUMO", "INFO", "EXCEÇÃO")
_DUR = r"\d+ min [\d.]+ s|[\d.]+ s|\d+ ms"
_RE_LINHA = re.compile(r"^(?P<h>\d{2}:\d{2}:\d{2}(?:\.\d+)?)\s+(?:\+\s*(?P<off>%s)\s+)?(?P<tipo>%s)\s+(?P<txt>.*?)\s*$"
                       % (_DUR, "|".join(TIPOS)))
_RE_FIM = re.compile(r"^(?P<nome>.*): (?P<dur>%s)(?: \((?P<nota>[^)]*)\))?(?P<lento>\s+LENTO)?\s*$" % _DUR)
_RE_TOTAL_ETAPA = re.compile(r"^(?P<nome>.*?)\s*\((?P<n>\d+) objetos?\)\s*$")
_RE_BAT = re.compile(r"etapa '(?P<e>[^']*)' há (?P<d>%s)" % _DUR)
_RE_CONCLUIDA = re.compile(r"conclu[ií]da em (?P<d>%s)" % _DUR)
ACOES = ("encaixe", "adesivos", "svg")


def duracao(texto: str) -> float:
    """'574 ms' / '1.98 s' / '1 min 37.5 s' -> segundos."""
    t = texto.strip()
    m = re.fullmatch(r"(\d+) min ([\d.]+) s", t)
    if m:
        return int(m.group(1)) * 60 + float(m.group(2))
    m = re.fullmatch(r"([\d.]+) (ms|s)", t)
    if not m:
        return 0.0
    v = float(m.group(1))
    return v / 1000.0 if m.group(2) == "ms" else v


def fmt(seg: Optional[float]) -> str:
    if seg is None:
        return "-"
    if seg >= 60:
        return "%d min %02.0f s" % (int(seg // 60), seg % 60)
    if seg >= 1:
        return "%.2f s" % seg
    return "%d ms" % round(seg * 1000)


def _hms(h: str) -> float:
    p = h.split(":")
    return int(p[0]) * 3600 + int(p[1]) * 60 + float(p[2])


def normalizar_acao(texto: str) -> str:
    t = (texto or "").lower()
    if t.startswith("svg") or t.strip("- ") == "svg":
        return "svg"
    if t.startswith("adesivo"):
        return "adesivos"
    if t.startswith(("encaixar", "simular", "encaixe")):
        return "encaixe"
    for chave, acao in (("svg", "svg"), ("adesivo", "adesivos"), ("encaix", "encaixe")):
        if chave in t:
            return acao
    return "outras"


class Execucao:
    def __init__(self, nome: str, data: dt.date) -> None:
        self.nome, self.data = nome, data
        self.acao = ""
        self.etapas: List[tuple] = []        # (caminho, segundos, objetos|None, lento)
        self.com: List[tuple] = []           # (rótulo normalizado, segundos)
        self.lentos = 0
        self.resumo = False
        self.total: Optional[float] = None
        self.abertas: Dict[str, Optional[int]] = {}
        self.ultima: Optional[str] = None
        self.parada_ha: Optional[float] = None
        self.objetos: Optional[int] = None
        self.linhas = 0
        self.max_off = 0.0
        self.h_ini: Optional[float] = None
        self.h_fim: Optional[float] = None

    @property
    def interrompida(self) -> bool:
        return not self.resumo

    def duracao_total(self) -> float:
        if self.total is not None:
            return self.total
        span = 0.0
        if self.h_ini is not None and self.h_fim is not None:
            span = self.h_fim - self.h_ini
            if span < 0:
                span += 86400
        raiz = sum(s for c, s, _n, _l in self.etapas if " > " not in c)
        return max(self.max_off, span, raiz)


def data_do_arquivo(caminho: str) -> dt.date:
    base = os.path.basename(caminho)
    for m in re.finditer(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)", base):
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
    try:
        return dt.date.fromtimestamp(os.path.getmtime(caminho))
    except OSError:
        return dt.date.today()


def rotulo_com(r: str) -> str:
    return re.sub(r"\d+", "N", r.strip())


def ler_execucao(caminho: str) -> Optional[Execucao]:
    try:
        with open(caminho, "r", encoding="utf-8-sig", errors="replace") as f:
            linhas = f.read().splitlines()
    except OSError:
        return None
    ex = Execucao(os.path.basename(caminho), data_do_arquivo(caminho))
    slug = ""
    m = re.match(r"tempo-\d{8}-\d{6}-(.+?)(?:-\d+)?\.log$", ex.nome)
    if m:
        slug = m.group(1)
    primeira_etapa = ""
    for bruto in linhas:
        m = _RE_LINHA.match(bruto.strip())
        if not m:
            continue
        ex.linhas += 1
        tipo, txt = m.group("tipo"), m.group("txt")
        if m.group("off"):
            ex.max_off = max(ex.max_off, duracao(m.group("off")))
        h = _hms(m.group("h"))
        if ex.h_ini is None:
            ex.h_ini = h
        ex.h_fim = h
        if tipo == "EXECUÇÃO":
            slug = slug or txt.split(" (")[0]
        elif tipo == "INÍCIO":
            mt = _RE_TOTAL_ETAPA.match(txt)
            nome, n = (mt.group("nome"), int(mt.group("n"))) if mt else (txt, None)
            ex.abertas[nome] = n
            ex.ultima = nome
            primeira_etapa = primeira_etapa or nome
        elif tipo == "FIM":
            mf = _RE_FIM.match(txt)
            if mf:
                nome = mf.group("nome")
                n = ex.abertas.pop(nome, None)
                lento = bool(mf.group("lento"))
                ex.etapas.append((nome, duracao(mf.group("dur")), n, lento))
                if lento:
                    ex.lentos += 1
        elif tipo in ("COM", "LENTO"):
            if tipo == "LENTO":
                ex.lentos += 1
                if not txt.startswith("COM "):
                    continue
                txt = txt[4:]
            if ": " in txt:
                rot, d = txt.rsplit(": ", 1)
                ex.com.append((rotulo_com(rot), duracao(d)))
        elif tipo == "BATIMENTO":
            mb = _RE_BAT.search(txt)
            if mb:
                ex.parada_ha = duracao(mb.group("d"))
                ex.ultima = mb.group("e")
        elif tipo == "RESUMO":
            mc = _RE_CONCLUIDA.search(txt)
            if mc:
                ex.resumo = True
                ex.total = duracao(mc.group("d"))
    if ex.linhas == 0:
        return None
    ex.acao = normalizar_acao(slug) if slug else normalizar_acao(primeira_etapa)
    totais = [n for _c, _s, n, _l in ex.etapas if n] + [n for n in ex.abertas.values() if n]
    ex.objetos = max(totais) if totais else None
    return ex


def achar_arquivos(logs: str) -> List[str]:
    if os.path.isfile(logs):
        return [logs]
    achados = []
    for raiz, _d, nomes in os.walk(logs):
        for n in sorted(nomes):
            if n.startswith(("erro-", ".")) or not n.lower().endswith((".log", ".txt")):
                continue
            achados.append(os.path.join(raiz, n))
    return achados


def carregar(logs: str, desde: Optional[dt.date], ate: Optional[dt.date]) -> List[Execucao]:
    execs = []
    for caminho in achar_arquivos(logs):
        ex = ler_execucao(caminho)
        if ex is None:
            continue
        if (desde and ex.data < desde) or (ate and ex.data > ate):
            continue
        execs.append(ex)
    return sorted(execs, key=lambda e: (e.data, e.nome))


# ------------------------------------------------------------------ relatório

def _mediana(v: List[float]) -> Optional[float]:
    return statistics.median(v) if v else None


def _tabela(cab: List[str], linhas: List[List[str]]) -> List[str]:
    if not linhas:
        return ["_(sem dados)_", ""]
    out = ["| " + " | ".join(cab) + " |", "|" + "|".join("---" for _ in cab) + "|"]
    out += ["| " + " | ".join(l) + " |" for l in linhas]
    return out + [""]


def _esc(t: str) -> str:
    return t.replace("|", "\\|")


def agregar_etapas(execs: List[Execucao]) -> Dict[str, dict]:
    ag: Dict[str, dict] = {}
    for ex in execs:
        for caminho, seg, n, _l in ex.etapas:
            a = ag.setdefault(caminho, {"durs": [], "objs": 0, "dur_com_obj": 0.0, "lentos": 0})
            a["durs"].append(seg)
            if n:
                a["objs"] += n
                a["dur_com_obj"] += seg
            if _l:
                a["lentos"] += 1
    return ag


def agregar_com(execs: List[Execucao]) -> Dict[str, List[float]]:
    ag: Dict[str, List[float]] = {}
    for ex in execs:
        for r, s in ex.com:
            ag.setdefault(r, []).append(s)
    return ag


def sugestoes(execs: List[Execucao], etapas: Dict[str, dict], com: Dict[str, List[float]]) -> List[str]:
    total = sum(e.duracao_total() for e in execs) or 0.0
    out: List[str] = []
    if total > 0 and etapas:
        pais = {c for c in etapas for o in etapas if o.startswith(c + " > ")}
        folhas = [(sum(a["durs"]), c, len(a["durs"])) for c, a in etapas.items() if c not in pais]
        if folhas:
            s, c, k = max(folhas)
            pct = 100.0 * s / total
            if pct >= 30:
                out.append("A etapa `%s` = %.0f%% do tempo total (%s em %d execução(ões)): é por ela que vale começar a otimizar."
                           % (c, pct, fmt(s), k))
    if total > 0 and com:
        r, v = max(com.items(), key=lambda kv: sum(kv[1]))
        pct = 100.0 * sum(v) / total
        if pct >= 15:
            out.append("A chamada COM `%s` soma %s (%.0f%% do tempo total, %d chamadas, pior %s): reduzir o nº de chamadas ou agrupar."
                       % (r, fmt(sum(v)), pct, len(v), fmt(max(v))))
    interr = [e for e in execs if e.interrompida]
    if interr:
        ult = max(interr, key=lambda e: e.data)
        out.append("%d execução(ões) interrompida(s) (sem RESUMO); a última parou em `%s`: investigar travamento/fechamento antes de otimizar."
                   % (len(interr), ult.ultima or "?"))
    com_lento = [e for e in execs if e.lentos]
    if execs and len(com_lento) * 5 >= len(execs) and com_lento:
        out.append("%d de %d execuções tiveram LENTO (>= 2 s): olhe a seção de chamadas COM mais lentas."
                   % (len(com_lento), len(execs)))
    por_obj = [(a["dur_com_obj"] / a["objs"], c) for c, a in etapas.items() if a["objs"] >= 5]
    if por_obj:
        v, c = max(por_obj)
        if v >= 1.0:
            out.append("A etapa `%s` gasta %s por objeto: custo cresce com o nº de peças, teste com lotes grandes." % (c, fmt(v)))
    base = ["Colete mais execuções (uma semana inteira) para o ranking ficar estável.",
            "Compare com o balanço da próxima semana para confirmar o efeito de cada ajuste.",
            "Use o nível 'detalhado' do log para ver o tempo de cada objeto."]
    for b in base:
        if len(out) >= 3:
            break
        out.append(b)
    return out[:3]


def relatorio(execs: List[Execucao], anteriores: List[Execucao], desde: Optional[dt.date], ate: Optional[dt.date]) -> str:
    L: List[str] = ["# Balanço de tempo do PathDraw", ""]
    per = "%s a %s" % (desde or "início", ate or "hoje")
    L += ["Período: **%s** · %d execução(ões)." % (per, len(execs)), ""]
    if not execs:
        return "\n".join(L + ["Nenhuma execução com log de tempo no período."]) + "\n"

    L += ["## Execuções por ação", ""]
    linhas = []
    acoes = [a for a in ACOES if any(e.acao == a for e in execs)]
    acoes += sorted({e.acao for e in execs} - set(ACOES))
    for a in ACOES + tuple(x for x in acoes if x not in ACOES):
        es = [e for e in execs if e.acao == a]
        if not es and a not in ACOES:
            continue
        durs = [e.duracao_total() for e in es]
        linhas.append([a, str(len(es)), str(sum(1 for e in es if e.interrompida)), fmt(sum(durs)) if es else "-",
                       fmt(_mediana(durs)), fmt(max(durs)) if durs else "-"])
    L += _tabela(["Ação", "Execuções", "Interrompidas", "Tempo total", "Mediana/execução", "Pior"], linhas)

    interr = [e for e in execs if e.interrompida]
    if interr:
        L += ["## Execuções interrompidas (sem RESUMO)", ""]
        L += _tabela(["Data", "Ação", "Última etapa vista", "Parada há", "Tempo visto"],
                     [[str(e.data), e.acao, "`%s`" % _esc(e.ultima or "?"), fmt(e.parada_ha) if e.parada_ha else "-",
                       fmt(e.duracao_total())] for e in interr])

    etapas = agregar_etapas(execs)
    L += ["## Etapas e subetapas por tempo total", ""]
    rank = sorted(etapas.items(), key=lambda kv: -sum(kv[1]["durs"]))[:15]
    total_geral = sum(e.duracao_total() for e in execs) or 1.0
    L += _tabela(["Etapa", "Vezes", "Total", "% do tempo", "Mediana", "Pior caso"],
                 [["`%s`" % _esc(c), str(len(a["durs"])), fmt(sum(a["durs"])), "%.0f%%" % (100 * sum(a["durs"]) / total_geral),
                   fmt(_mediana(a["durs"])), fmt(max(a["durs"]))] for c, a in rank])
    L += ["_(etapas pai incluem o tempo das subetapas; % sobre o tempo total das execuções)_", ""]

    com = agregar_com(execs)
    L += ["## Chamadas COM mais lentas", ""]
    top = sorted(com.items(), key=lambda kv: -max(kv[1]))[:10]
    L += _tabela(["Chamada", "Vezes", "Total", "Mediana", "Pior"],
                 [["`%s`" % _esc(r), str(len(v)), fmt(sum(v)), fmt(_mediana(v)), fmt(max(v))] for r, v in top])
    L += ["## Frequência de LENTO (>= 2 s)", ""]
    linhas = []
    for a in acoes:
        es = [e for e in execs if e.acao == a]
        com_l = sum(1 for e in es if e.lentos)
        linhas.append([a, str(len(es)), str(com_l), "%.0f%%" % (100 * com_l / len(es)), str(sum(e.lentos for e in es))])
    L += _tabela(["Ação", "Execuções", "Com LENTO", "% das execuções", "Ocorrências"], linhas)

    L += ["## Tempo por objeto", ""]
    linhas = []
    for a in acoes:
        es = [e for e in execs if e.acao == a and e.objetos]
        if es:
            v = [e.duracao_total() / e.objetos for e in es]
            linhas.append([a, str(len(es)), str(sum(e.objetos for e in es)), fmt(_mediana(v)), fmt(max(v))])
    L += _tabela(["Ação", "Execuções com contagem", "Objetos", "Mediana s/objeto", "Pior s/objeto"], linhas)
    por_obj = [(a["dur_com_obj"] / a["objs"], c, a["objs"]) for c, a in etapas.items() if a["objs"]]
    L += _tabela(["Etapa (com contagem)", "Objetos", "Tempo por objeto"],
                 [["`%s`" % _esc(c), str(n), fmt(v)] for v, c, n in sorted(por_obj, reverse=True)[:10]])

    L += ["## Tendência vs. semana anterior", ""]
    if anteriores:
        linhas = []
        for a in acoes:
            atual = [e.duracao_total() for e in execs if e.acao == a]
            antes = [e.duracao_total() for e in anteriores if e.acao == a]
            if not atual or not antes:
                continue
            ma, mb = _mediana(atual), _mediana(antes)
            var = "%+.0f%%" % (100 * (ma - mb) / mb) if mb else "-"
            linhas.append([a, "%d → %d" % (len(antes), len(atual)), fmt(mb), fmt(ma), var])
        L += _tabela(["Ação", "Execuções (antes → agora)", "Mediana antes", "Mediana agora", "Variação"], linhas)
    else:
        L += ["_Sem logs da semana anterior para comparar._", ""]

    L += ["## Sugestões automáticas", ""]
    for i, s in enumerate(sugestoes(execs, etapas, com), 1):
        L.append("%d. %s" % (i, s))
    L.append("")
    return "\n".join(L)


def _data(txt: str) -> dt.date:
    return dt.datetime.strptime(txt, "%Y-%m-%d").date()


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Balanço de tempo do PathDraw a partir dos tempo-*.log.")
    p.add_argument("--logs", required=True, help="pasta com os tempo-*.log (ou um arquivo)")
    p.add_argument("--desde", type=_data, help="AAAA-MM-DD (inclusive)")
    p.add_argument("--ate", type=_data, help="AAAA-MM-DD (inclusive)")
    p.add_argument("--saida", required=True, help="arquivo .md de saída")
    a = p.parse_args(argv)
    if a.desde and a.ate and a.desde > a.ate:
        p.error("--desde é depois de --ate")
    execs = carregar(a.logs, a.desde, a.ate)
    anteriores: List[Execucao] = []
    if a.desde:
        tam = ((a.ate - a.desde).days + 1) if a.ate else 7
        fim_ant = a.desde - dt.timedelta(days=1)
        anteriores = carregar(a.logs, fim_ant - dt.timedelta(days=tam - 1), fim_ant)
    texto = relatorio(execs, anteriores, a.desde, a.ate)
    with open(a.saida, "w", encoding="utf-8", newline="\n") as f:
        f.write(texto)
    print("balanço: %d execução(ões) -> %s" % (len(execs), a.saida))
    return 0


if __name__ == "__main__":
    sys.exit(main())
