#!/usr/bin/env python3
"""'Fazer tudo' sem janela (servidor Linux), um arquivo por vez, para outro serviço chamar.

    python3 fazer_tudo_servidor.py --tracedraw <binário> --cdr <original.cdr> --catalogo <raiz> --saida <pasta>
                                   [--sem-base] [--previa <arquivo.png>] [--tempo-limite 600]

A lógica é a do botão (tracedraw_fazer_tudo.fazer), rodada sobre uma CÓPIA num catálogo temporário: o original e o
catálogo nunca são escritos. O que ficou pronto vai para --saida (SVG/<código>.svg, SVG/<código>_Images/,
<nome>-pronto.cdr); quem chama decide publicar. A última linha do stdout é o JSON do contrato (ver MAPA.md); o resto vai
para o stderr. Saída do processo: 0 = pronto, 2 = precisa_de_voce, 1 = erro. Só Linux (/proc e fcntl)."""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import sys
import tempfile
import threading
import time
from typing import Any, Dict, List, Optional

import motor_tracedraw as td
import tracedraw_acabamento as tda
import tracedraw_fazer_tudo as tft
from catalogo import caminhos, conferencia as cf, pronto as arq
from vendor.pathtomesh import infos_svg as ptm

VERSAO_CONTRATO = 1
PASTA_PROGRAMA = os.path.dirname(os.path.abspath(__file__))
MIN_LIVRE_MB, MAX_RSS_MB, TEMPO_LIMITE = 1500, 900, 600
DPI_PADRAO = 300               # o mesmo que a tela do botão traz
TIMEOUT_PEDIDO = 180.0         # um pedido ao TraceDraw (o export em 300 dpi passa dos 60 s da janela)
LADO_PREVIA_PX = 800
CODIGOS_SAIDA = {"pronto": 0, "precisa_de_voce": 2, "erro": 1}

MENSAGENS = {
    "sem_base": "Não achei uma base separada neste desenho. Abra no PathDraw e indique a base, ou mande exportar sem "
                "trocar a base.",
    "varios_trofeus": "Há %d troféus lado a lado neste desenho e ainda não escolho qual exportar. Deixe um por "
                      "arquivo, ou mande exportar o desenho inteiro sem trocar a base.",
    "vermelho": "A conferência ficou vermelha: há peça que não vai aparecer no 3D. Abra o arquivo, corrija o que está "
                "nos avisos e rode de novo.",
    "codigo": "Não sei de que troféu é este arquivo. Ele precisa estar em CATÁLOGO/modalidade/código/ com o .cdr "
              "direto na pasta do código.",
    "adesivo": "Um adesivo não virou bitmap. Abra o arquivo, refaça o adesivo indicado e rode de novo.",
    "memoria": "Faltou memória para este arquivo. Tente de novo com o servidor mais livre; se repetir, faça pelo "
               "PathDraw no computador.",
    "tempo": "Passou do tempo limite. Tente de novo; se repetir, faça pelo PathDraw no computador.",
    "abrir": "O TraceDraw não conseguiu abrir este arquivo. Abra no CorelDRAW, salve de novo e tente outra vez.",
    "ocupado": "Já há um arquivo sendo feito. Tente de novo quando ele terminar.",
    "interrompido": "O trabalho foi interrompido antes de terminar. Rode de novo.",
}


class _Falha(Exception):
    def __init__(self, motivo: str, mensagem: str = "", etapa: str = "", resultado: str = "erro") -> None:
        super().__init__(mensagem or MENSAGENS.get(motivo, motivo))
        self.motivo, self.etapa, self.resultado = motivo, etapa, resultado


class _Interrompido(BaseException):
    """SIGTERM/SIGINT: passa pelos `except Exception` e cai na limpeza."""


def _mb(caminho: str, chave: str) -> int:
    with open(caminho) as f:
        return int(next(linha for linha in f if linha.startswith(chave)).split()[1]) // 1024


def livre_mb() -> int:
    return _mb("/proc/meminfo", "MemAvailable")


def _hash(caminho: str) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _dentro(caminho: str, pasta: str) -> bool:
    c, p = os.path.realpath(caminho), os.path.realpath(pasta)
    return c == p or c.startswith(p.rstrip(os.sep) + os.sep)


def identificar(cdr: str, catalogo: str) -> tuple:
    """(modalidade, código) do caminho dentro do catálogo; ('', '') se não for CATÁLOGO/modalidade/código/x.cdr."""
    partes = os.path.relpath(os.path.abspath(cdr), os.path.abspath(catalogo)).split(os.sep)
    if len(partes) != 3 or partes[0] == os.pardir:
        return "", ""
    return partes[0], partes[1]


def versao_pathdraw() -> str:
    try:
        import registro_erros
        return str(registro_erros.versao_atual(PASTA_PROGRAMA).get("curto", ""))
    except Exception:
        return ""


def pedido_do_botao(dpi: int, sem_base: bool) -> Dict[str, Any]:
    """O que a tela manda no primeiro clique; das perguntas, só a da base pode vir respondida."""
    d: Dict[str, Any] = {"dpi": str(dpi), "modo_cor": "auto", "cartao": {}, "troca": {
        "forma": "auto", "proporcao": "auto", "usar_3d": True, "pronto": True, "pasta": "",
        "cores": {"interna": "", "externa": ""}}}
    if sem_base:
        d["sem_base"] = True
    return d


class Tracedraw:
    """O TraceDraw sem janela que ESTE comando abriu, vigiado (memória e prazo)."""

    def __init__(self, binario: str, max_rss_mb: int, prazo: float) -> None:
        self.pico, self.morto_por = 0, ""
        self.max_rss, self.prazo = max_rss_mb, prazo
        try:
            self.t = td.TransporteStdio([binario, "--mcp"], timeout=TIMEOUT_PEDIDO)
        except OSError as e:
            raise _Falha("outro", "Não consegui abrir o TraceDraw no servidor (%s)." % e)
        self._vigia_thread = threading.Thread(target=self._vigia, daemon=True)
        self._vigia_thread.start()
        self.cliente = td.ClienteMcp(self.t)

    def _vigia(self) -> None:
        while self.t.p.poll() is None:
            try:
                rss = _mb("/proc/%d/status" % self.t.p.pid, "VmRSS")
            except Exception:
                rss = 0
            self.pico = max(self.pico, rss)
            if rss > self.max_rss or time.monotonic() > self.prazo:
                self.morto_por = "memoria" if rss > self.max_rss else "tempo"
                self.t.p.kill()
                return
            time.sleep(.03)

    def fechar(self) -> None:
        self.t.fechar()
        with contextlib.suppress(Exception):
            self.t.p.wait(timeout=5)


def gerar_previa(cliente: Any, destino: str, temp: str) -> None:
    """PNG pequeno do desenho pronto (a página 'PathDraw SVG' mais nova, senão a aberta)."""
    paginas = cliente.script_json(tft.JS_PAGINAS)
    prontas = [p["indice"] for p in paginas["paginas"] if p["nome"] == tda.NOME_PAGINA_SVG]
    if prontas:
        cliente.script_json(tft.JS_ATIVAR % {"n": int(prontas[-1])})
    arv = tda.ler(cliente)
    ids = [i for i in arv.topo if arv.visivel(i)]
    if not ids:
        raise ValueError("a página está vazia")
    caixas = [tda.caixa(arv.obj(i)) for i in ids]                # (esquerda, topo, direita, base), y para cima
    lado = max(max(c[2] for c in caixas) - min(c[0] for c in caixas),
               max(c[1] for c in caixas) - min(c[3] for c in caixas))
    if lado <= 0:
        raise ValueError("desenho sem tamanho")
    cliente.script_json("new ShapeRange(%s).CreateSelection(); print('{}');" % json.dumps([int(i) for i in ids]))
    png = os.path.join(temp, "previa.png")
    cliente.ferramenta("export", path=png, selection=True, dpi=max(5.0, min(150.0, LADO_PREVIA_PX * 25.4 / lado)))
    with open(png, "rb") as f:
        if f.read(8) != b"\x89PNG\r\n\x1a\n":
            raise ValueError("o arquivo não é um PNG")
    os.makedirs(os.path.dirname(os.path.abspath(destino)), exist_ok=True)
    shutil.move(png, destino)


def materiais_do_svg(svg: str) -> List[Dict[str, Any]]:
    with open(svg, encoding="utf-8") as f:
        cores = arq.validar(f.read(), {}, 0, exigir_base=False)["materiais"]
    return [{"cor": c, "nome": ptm.MAPA_MATERIAIS[c]["nome_material"], "quantas": n} for c, n in sorted(cores.items())]


def _nada_aberto(resposta_do_open: str) -> bool:
    """Arquivo ilegível o TraceDraw não recusa: fica um documento novo, sem nenhum objeto."""
    try:
        paginas = json.loads(resposta_do_open)["pages"]
        return not any(camada["objects"] for p in paginas for camada in p["layers"])
    except (ValueError, KeyError, TypeError):
        return False


def publicar(trofeu: str, svg: str, cdr: str, saida: str) -> List[str]:
    """Leva o que ficou pronto para `saida` (mesma estrutura). Devolve os caminhos relativos."""
    feitos = [os.path.relpath(a, trofeu) for a in (svg, cdr)]
    imagens = os.path.splitext(svg)[0] + "_Images"
    os.makedirs(os.path.join(saida, "SVG"), exist_ok=True)
    velhas = os.path.join(saida, os.path.relpath(imagens, trofeu))
    shutil.rmtree(velhas, ignore_errors=True)
    if os.path.isdir(imagens):
        feitos += sorted(os.path.relpath(os.path.join(imagens, n), trofeu) for n in os.listdir(imagens))
        shutil.copytree(imagens, velhas)
    for rel in feitos[:2][::-1]:                    # o SVG por último: ele é o sinal de que está tudo lá
        shutil.copyfile(os.path.join(trofeu, rel), os.path.join(saida, rel) + ".novo")
        os.replace(os.path.join(saida, rel) + ".novo", os.path.join(saida, rel))
    return feitos


def _avisos(r: Dict[str, Any], sem_base: bool) -> List[str]:
    """O que o usuário deve conferir: os 'Confira:' do botão, os 'ATENÇÃO' das peças e os da conferência."""
    avisos = [x[len("Confira: "):] for x in r.get("resumo") or [] if x.startswith("Confira: ")]
    for linha in r.get("detalhes") or []:           # os das peças (ex.: transparente que ficou em MDF)
        if "ATENÇÃO: " in linha and not linha.startswith("ATENÇÃO: "):
            avisos.append(linha.replace("ATENÇÃO: ", ""))
    avisos += [a for a in r.get("avisos") or [] if not a.startswith("base criada automaticamente")]
    if sem_base and not r.get("tem_base"):
        avisos.insert(0, "Exportado sem trocar a base: não há base de verdade")
    saida: List[str] = []
    for a in (a.rstrip(".") + "." for a in avisos):
        if a not in saida:
            saida.append(a)
    return saida


def _traduzir(r: Dict[str, Any]) -> _Falha:
    """A resposta do botão que não deu certo, no contrato."""
    pergunta = r.get("confirmar")
    texto = str(r.get("mensagem") or "")
    achado = re.search(r"Parei na etapa '([^']+)'", texto)
    etapa = achado.group(1) if achado else ""
    if pergunta == "varios_trofeus":
        return _Falha(pergunta, MENSAGENS[pergunta] % len(r["trofeus"]), resultado="precisa_de_voce")
    if pergunta in ("sem_base", "codigo", "vermelho"):
        return _Falha(pergunta, etapa="conferir o SVG" if pergunta == "vermelho" else "", resultado="precisa_de_voce")
    if "bitmap" in texto and "materiais e adesivo" in texto:
        detalhe = texto.split("materiais e adesivo': ", 1)[-1].split(". O desenho")[0]
        return _Falha("adesivo", "%s (%s)" % (MENSAGENS["adesivo"], detalhe), etapa, "precisa_de_voce")
    return _Falha("outro", "Não deu para fazer este arquivo. %s Abra no PathDraw para ver o que houve." % texto, etapa)


def _fazer(a: argparse.Namespace, resposta: Dict[str, Any], temp: str, abertos: List[Tracedraw], prazo: float) -> None:
    modalidade, codigo = identificar(a.cdr, a.catalogo)
    resposta.update(codigo=codigo, modalidade=modalidade)
    if not os.path.isfile(a.cdr):
        raise _Falha("abrir", "O arquivo não existe: %s." % a.cdr)
    if not (modalidade and codigo):
        raise _Falha("codigo", resultado="precisa_de_voce")
    for caminho in [a.saida] + ([a.previa] if a.previa else []):
        if _dentro(caminho, a.catalogo):
            raise _Falha("outro", "A saída não pode ficar dentro do catálogo: %s." % caminho)
    if not (os.path.isfile(a.tracedraw) and os.access(a.tracedraw, os.X_OK)):
        raise _Falha("outro", "Não achei o TraceDraw do servidor em %s." % a.tracedraw)
    livre = livre_mb()
    if livre < a.min_livre_mb:
        raise _Falha("memoria", "O servidor está com pouca memória livre (%d MB de %d necessários): não comecei. Tente "
                     "de novo mais tarde." % (livre, a.min_livre_mb))

    original = _hash(a.cdr)
    raiz = os.path.join(temp, "CATALOGO")
    trofeu = os.path.join(raiz, modalidade, codigo)
    os.makedirs(trofeu)
    copia = os.path.join(trofeu, os.path.basename(a.cdr))
    shutil.copyfile(a.cdr, copia)
    prefs = os.path.join(temp, "prefs")             # é por aqui que o botão sabe de onde veio o arquivo aberto
    os.makedirs(prefs)
    with open(os.path.join(prefs, "settings.json"), "w", encoding="utf-8") as f:
        json.dump({"recent_files": [copia]}, f)

    # preferências e temporários do TraceDraw também dentro da pasta que some no fim
    antes = {k: os.environ.get(k) for k in ("TMPDIR", "TRACEDRAW_CONFIG_DIR")}
    os.environ.update(TMPDIR=temp, TRACEDRAW_CONFIG_DIR=os.path.join(temp, "config"))
    try:
        tracedraw = Tracedraw(a.tracedraw, a.max_rss_mb, prazo)
    finally:
        for k, v in antes.items():
            os.environ.pop(k, None) if v is None else os.environ.update({k: v})
    abertos.append(tracedraw)
    try:
        cliente = tracedraw.cliente
        try:
            cliente.iniciar()
            aberto = cliente.ferramenta("open", path=copia)
        except td.ErroTraceDraw as e:
            raise _Falha("abrir", "%s (%s)" % (MENSAGENS["abrir"], str(e).rstrip(".")), "abrir")
        if _nada_aberto(aberto):
            raise _Falha("abrir", etapa="abrir")
        m = td.MotorTraceDraw(fabrica=lambda: cliente)
        m.pasta = prefs
        r = tft.fazer(pedido_do_botao(a.dpi, a.sem_base), PASTA_PROGRAMA, resposta["versao_pathdraw"], m, None,
                      lambda: prefs)
        if r.get("conferencia"):
            resposta["conferencia"] = r["conferencia"].get("semaforo")
            resposta["avisos"] = [x["texto"] for x in r["conferencia"].get("avisos") or []]
        if not r.get("ok"):
            if r.get("trofeus"):
                resposta["trofeus"] = r["trofeus"]
            raise _traduzir(r)
        cartao = r["cartao"]
        svg, cdr = r["destino"], r["documento"] or arq.destinos(copia)["cdr"]
        if _hash(a.cdr) != original:
            raise _Falha("outro", "O arquivo original mudou enquanto eu trabalhava: não publiquei nada. Rode de novo.")
        resposta.update(conferencia=r["semaforo"], avisos=_avisos(r, a.sem_base), materiais=materiais_do_svg(svg),
                        base_criada=bool(r.get("base_criada")),
                        medidas={k: cartao.get(k) for k in ("altura_mm", "largura_mm")})
        if a.previa:
            try:
                gerar_previa(cliente, a.previa, temp)
            except Exception as e:
                resposta["avisos"].append("Não consegui gerar a prévia (%s)." % str(e).rstrip("."))
        resposta["arquivos"] = publicar(trofeu, svg, cdr, a.saida)
        resposta.update(resultado="pronto", motivo="", etapa="pronto",
                        mensagem="Pronto: %s feito (conferência %s).%s" % (
                            codigo, r["semaforo"], " Veja os avisos." if resposta["avisos"] else ""))
    finally:
        tracedraw.fechar()
        resposta["pico_mb"] = tracedraw.pico
        if _hash(a.cdr) != original:
            resposta["avisos"].append("ATENÇÃO: o arquivo original mudou durante o trabalho.")


def rodar(a: argparse.Namespace) -> Dict[str, Any]:
    inicio = time.monotonic()
    resposta: Dict[str, Any] = {
        "versao": VERSAO_CONTRATO, "resultado": "erro", "codigo": "", "modalidade": "", "motivo": "outro",
        "mensagem": "", "conferencia": None, "avisos": [], "etapa": "", "arquivos": [], "medidas": {},
        "materiais": [], "base_criada": False, "segundos": 0.0, "pico_mb": 0, "versao_pathdraw": versao_pathdraw()}
    abertos: List[Tracedraw] = []
    temp, temp_antes, trava = "", tempfile.tempdir, None

    def falhou(f: _Falha) -> None:
        # o que o vigia matou aparece como um erro qualquer do MCP: vale o motivo dele
        morto = abertos[0].morto_por if abertos else ""
        resposta.update(resultado="erro" if morto else f.resultado, motivo=morto or f.motivo,
                        mensagem=MENSAGENS[morto] if morto else str(f), etapa=f.etapa, arquivos=[])

    try:
        trava = open(a.trava, "a")
        try:
            fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise _Falha("ocupado")
        temp = tempfile.mkdtemp(prefix="pathdraw-servidor-")
        tempfile.tempdir = temp                     # os temporários de dentro do botão também somem juntos
        with contextlib.redirect_stdout(sys.stderr):
            _fazer(a, resposta, temp, abertos, inicio + a.tempo_limite)
    except _Falha as f:
        falhou(f)
    except _Interrompido:
        falhou(_Falha("interrompido"))
    except Exception as e:
        falhou(_Falha("outro", "Erro inesperado (%s: %s). Rode de novo; se repetir, faça pelo PathDraw." % (
            type(e).__name__, e)))
    finally:
        for t in abertos:
            t.fechar()
        tempfile.tempdir = temp_antes
        if temp:
            shutil.rmtree(temp, ignore_errors=True)
        if trava:
            trava.close()
    resposta["segundos"] = round(time.monotonic() - inicio, 1)
    return resposta


def argumentos(argv: Optional[List[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="'Fazer tudo' sem janela, um arquivo por vez.")
    for nome in ("--tracedraw", "--cdr", "--catalogo", "--saida"):
        p.add_argument(nome, required=True)
    p.add_argument("--sem-base", action="store_true", help="sem base separada, exportar sem base nenhuma (o padrão é criar)")
    p.add_argument("--previa", help="PNG pequeno do desenho pronto")
    p.add_argument("--dpi", type=int, default=DPI_PADRAO)
    p.add_argument("--tempo-limite", type=float, default=TEMPO_LIMITE, help="segundos")
    p.add_argument("--min-livre-mb", type=int, default=MIN_LIVRE_MB)
    p.add_argument("--max-rss-mb", type=int, default=MAX_RSS_MB)
    p.add_argument("--trava", default=os.path.join(tempfile.gettempdir(), "pathdraw-tracedraw.lock"))
    return p.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    a = argumentos(argv)

    def parar(*_: Any) -> None:
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, signal.SIG_IGN)        # a limpeza não se interrompe
        raise _Interrompido()

    signal.signal(signal.SIGTERM, parar)
    signal.signal(signal.SIGINT, parar)
    r = rodar(a)
    print(json.dumps(r, ensure_ascii=False), flush=True)
    return CODIGOS_SAIDA[r["resultado"]]


if __name__ == "__main__":
    sys.exit(main())
