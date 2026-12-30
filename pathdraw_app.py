"""PathDraw: o programa (a janela de encaixe no CorelDRAW, Windows).

É aberto pelo launcher (launcher.pyw / launcher.py), num processo separado e sem janela de cmd,
depois que o launcher conferiu a atualização e as dependências. Também pode ser aberto direto
(py pathdraw_app.py), sem procurar atualização.

A janela confere o CorelDRAW (aberto? qual versão? documento? quantas peças selecionadas?; se não
conectar, mostra o diagnóstico e o botão "Copiar diagnóstico"), escolhe o tamanho da chapa
(A4, a página atual do Corel ou Personalizado, com os tamanhos próprios salvos no config.local.json),
o espaçamento, a margem, a rotação, seleção ou página inteira e páginas novas ou a mesma página;
"Simular" calcula e mostra a pré-visualização sem mexer no Corel e "ENCAIXAR" move as peças
(Ctrl+Z desfaz tudo de uma vez).

Janela: o visual novo (app_web.py, pywebview); se o pywebview faltar ou a janela web falhar, a
janela Tkinter daqui, com as mesmas funções. Com --tk, abre direto a Tkinter. A lógica fica no
Controlador (sem janela), usado pelas duas, e pode ser testada sem janela.

Com --sinal=<arquivo> (o launcher passa), grava o arquivo quando a janela aparece: é assim que o
launcher sabe que o programa abriu e pode se fechar. Avisos do launcher (ex.: a atualização
falhou) chegam pela variável de ambiente PATHDRAW_AVISOS (ou a antiga TRACE_DRAW_AVISOS, de um
launcher de antes da troca de nome) e aparecem nos detalhes da janela.
"""
import inspect
import os
import queue
import re
import sys
import threading
import traceback

import configuracao
import corel
import motor as motores
import predefinicoes
import progresso_etapas
import registro_erros as reg
import registro_tempo as rt
import servico
import tema_janela
from tema_janela import TEMA

try:
    import tkinter as tk
    from tkinter import messagebox
except ImportError:     # permite importar a lógica sem Tkinter (testes)
    tk = None
    messagebox = None

PASTA = reg.PASTA_PROJETO
VERSAO_APP = "2.1"
FLAG_SINAL = "--sinal"
VAR_AVISOS = "PATHDRAW_AVISOS"
VAR_AVISOS_ANTIGA = "TRACE_DRAW_AVISOS"    # a de um launcher de antes da troca de nome
ARGV = []                       # argumentos com que o programa foi aberto

COR_FUNDO = TEMA['fundo']
COR_BARRA = TEMA['barra']
COR_CARTAO = TEMA['superficie_opaca']
COR_CAMPO = TEMA['campo']
COR_BOTAO = TEMA['elevado']
COR_BOTAO_HOVER = TEMA['elevado_hover']
COR_DESTAQUE = TEMA['destaque']
COR_SOBRE_DESTAQUE = TEMA['sobre_destaque']
COR_MARCA = TEMA['marca']
COR_SOBRE_MARCA = TEMA['sobre_marca']
COR_OK = TEMA['sucesso']
COR_AVISO = TEMA['aviso']
COR_ERRO = TEMA['erro']
COR_TEXTO = TEMA['texto']
COR_SUAVE = TEMA['texto_suave']
COR_APAGADO = TEMA['texto_apagado']
COR_LINHA = TEMA['divisor']


# ---------------------------------------------------------------- sinal para o launcher

def arquivo_sinal(argv=None):
    """O caminho passado em --sinal=<arquivo>, ou None."""
    for a in (ARGV if argv is None else argv):
        if a.startswith(FLAG_SINAL + "="):
            return a.split("=", 1)[1] or None
    return None


def avisar_launcher(argv=None):
    """Grava o arquivo de sinal (a janela apareceu). Só a primeira vez; nunca levanta erro."""
    caminho = arquivo_sinal(argv)
    if not caminho or os.path.exists(caminho):
        return False
    try:
        with open(caminho, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- utilidades

def abrir_pasta(caminho):
    os.makedirs(caminho, exist_ok=True)
    if hasattr(os, "startfile"):
        os.startfile(caminho)


def copiar_texto(texto, janela_tk=None):
    """Põe o texto na área de transferência do Windows (pywin32; se faltar, Tkinter).
    Devolve (ok, mensagem)."""
    try:
        import win32clipboard  # type: ignore
        import win32con  # type: ignore
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, texto)
        finally:
            win32clipboard.CloseClipboard()
        return True, "Diagnóstico copiado. Cole (Ctrl+V) na mensagem para quem está ajudando."
    except Exception:
        pass
    if tk is not None:
        try:
            raiz = janela_tk or tk.Tk()
            if janela_tk is None:
                raiz.withdraw()
            raiz.clipboard_clear()
            raiz.clipboard_append(texto)
            raiz.update()
            if janela_tk is None:
                raiz.destroy()
            return True, "Diagnóstico copiado. Cole (Ctrl+V) na mensagem para quem está ajudando."
        except Exception:
            pass
    return False, "Não deu para copiar sozinho: selecione o texto do diagnóstico e copie com Ctrl+C."


# ---------------------------------------------------------------- controlador (sem janela)

MSG_ESPERE_FECHAR = "Espere o PathDraw terminar de mexer no CorelDRAW antes de fechar a janela."


class Controlador:
    """A lógica da janela, igual na web e na Tkinter. Tudo o que a tela precisa mostrar sai por
    emitir({'tipo': ...}); as tarefas do Corel (estado, simular e encaixar) rodam numa thread,
    uma de cada vez.

    Eventos: versao, mensagem, ocupado (faixa), corel (estado + tamanhos), progresso, resultado,
    erro, aviso.
    """

    FAIXAS = ("corel",)

    def __init__(self, emitir, funcoes=None, pasta=PASTA):
        self._emitir_fn = emitir
        self.pasta = pasta
        # a geometria de cada forma é lida do Corel uma vez por sessão (ler a lista, simular,
        # encaixar e as cópias usam o mesmo cache)
        self.cache = corel.CacheGeometria()
        # o programa de desenho (motor.py): 'corel' (padrão) ou 'tracedraw', lido do config.local.json abaixo
        self._f = dict(estado_corel=lambda: self.motor().estado(),
                       rodar=lambda op, simular, progresso=None, cancelar=None: servico.rodar(
                           op, simular, progresso=progresso, cancelar=cancelar, cache=self.cache,
                           motor=self.motor()),
                       ler_lista=lambda op, progresso=None, cancelar=None: servico.ler_lista(
                           op, progresso=progresso, cancelar=cancelar, cache=self.cache, motor=self.motor()),
                       acabamento=lambda funcao, dados, progresso=None, cancelar=None: servico.acabamento(
                           funcao, dados, progresso=progresso, cancelar=cancelar,
                           motor=None if self.motor_nome == motores.COREL else self.motor()),
                       versao_atual=reg.versao_atual, catalogo=self._catalogo,
                       abrir_pasta=abrir_pasta, copiar=copiar_texto, gravar_log=reg.gravar_log,
                       gravar_excecao=reg.gravar_excecao,
                       enviar_fundo=reg.enviar_em_segundo_plano)
        self._f.update(funcoes or {})
        self._trava = threading.Lock()
        self._ocupado = {f: False for f in self.FAIXAS}
        self._threads = []
        self.cfg, self.aviso_config = configuracao.carregar(pasta)
        self.predef, aviso_predef = predefinicoes.carregar(pasta)
        if aviso_predef:
            self.aviso_config = (self.aviso_config + "\n" if self.aviso_config else "") + aviso_predef
        self.estado_corel = None
        self.fechando = False
        self._ultimo_progresso = (-1.0, "")
        self._diagnostico_gravado = False
        self._cancelar = threading.Event()
        # log de tempo em tempo real (registro_tempo): as linhas vão à tela em lotes pelo evento 'log'
        self.pasta_logs = os.path.join(pasta, "logs")
        rt.REGISTRO.pasta = self.pasta_logs
        rt.REGISTRO.sink = self._enviar_log

    # ------------------------------------------------------------ programa de desenho (Corel / TraceDraw)
    @property
    def motor_nome(self):
        return motores.nome_da_config(getattr(self, "cfg", None))     # sem cfg (montado pela metade): Corel

    def motor(self):
        return motores.obter(self.motor_nome)

    def info_motor(self):
        """O que a tela precisa: o motor escolhido, as opções e, por função, se ela existe nele."""
        m = self.motor()
        return {"motor": m.nome, "rotulo": m.rotulo, "em_breve": motores.EM_BREVE,
                "opcoes": [{"id": n, "rotulo": motores.ROTULOS[n]} for n in motores.NOMES],
                "suporta": {f: m.suporta(f) for f in motores.FUNCOES},
                "sem_igual": dict(getattr(m, "SEM_IGUAL", {}) or {}),
                "indisponivel": dict(getattr(m, "INDISPONIVEL", {}) or {})}

    def escolher_motor(self, nome):
        """Troca o programa de desenho (salvo no config.local.json) e reconfere a conexão."""
        if self.ocupado("corel"):
            return dict(self.info_motor(), ok=False, mensagem="Aguarde a tarefa atual terminar para trocar o programa.")
        novo = motores.ler_nome(nome)
        if novo != self.motor_nome:
            self.cfg[motores.CHAVE_CONFIG] = novo
            erro = configuracao.gravar(self.cfg, self.pasta)
            if erro:
                self._mostrar(erro)
            self.estado_corel = None
        dados = dict(self.info_motor(), tipo="motor")
        self.emitir(dados)
        self.atualizar_corel()
        return dict(self.info_motor(), ok=True)

    def _em_breve(self, funcao):
        """None se o motor faz a função; senão a resposta 'em breve' (hoje o TraceDraw faz todas)."""
        if self.motor().suporta(funcao):
            return None
        return {"ok": False, "em_breve": True, "mensagem": motores.msg_em_breve(funcao)}

    # ------------------------------------------------------------ log de tempo
    def _enviar_log(self, linhas):
        self.emitir({"tipo": "log", "linhas": list(linhas), "arquivo": rt.REGISTRO.caminho or ""})

    def log_estado(self):
        """O que a aba de log mostra ao abrir: nível, arquivo da execução atual/última e as linhas."""
        r = rt.REGISTRO
        return {"ok": True, "nivel": r.nivel, "arquivo": r.caminho or "", "pasta": self.pasta_logs,
                "ativo": r.ativo, "linhas": list(r.linhas)}

    def log_nivel(self, nivel):
        """Liga/desliga o nível 'detalhado' (uma linha por objeto e por chamada COM); 'normal' = só etapas."""
        return {"ok": True, "nivel": rt.definir_nivel(nivel)}

    def log_copiar(self):
        texto = "\n".join(rt.REGISTRO.linhas)
        if not texto:
            return {"ok": False, "mensagem": "O log ainda está vazio: rode alguma ação primeiro."}
        try:
            ok, msg = self._f["copiar"](texto)
        except Exception as e:
            ok, msg = False, f"Não deu para copiar ({e})."
        return {"ok": bool(ok), "mensagem": msg.replace("Diagnóstico copiado", "Log copiado")}

    def log_abrir_pasta(self):
        try:
            self._f["abrir_pasta"](self.pasta_logs)
            return {"ok": True, "pasta": self.pasta_logs}
        except OSError as e:
            return {"ok": False, "mensagem": f"Não deu para abrir a pasta de logs: {e}"}

    # ------------------------------------------------------------ eventos e threads
    def emitir(self, dados):
        try:
            self._emitir_fn(dados)
        except Exception:
            pass

    def _mostrar(self, texto):
        self.emitir({"tipo": "mensagem", "texto": str(texto).rstrip()})

    def _log(self, resumo, detalhes):
        try:
            return self._f["gravar_log"]("janela", resumo, detalhes)
        except Exception:
            return None

    def _registrar_tudo(self):
        """Opção 'registrar tudo' (desligada por padrão): grava log também das execuções sem erro.
        Liga criando o arquivo vazio logs/registrar-tudo (ou com PATHDRAW_REGISTRAR_TUDO=1). Não fica
        no config.local.json porque o configuracao.normalizar descarta chaves que não conhece."""
        return (bool(self.cfg.get("registrar_tudo")) or os.environ.get("PATHDRAW_REGISTRAR_TUDO") == "1"
                or os.path.exists(os.path.join(self.pasta, "logs", "registrar-tudo")))

    def _registrar_acao(self, acao, relatorio, tb="", problema=True):
        """Grava logs/erro-AAAAMMDD-HHMMSS.log com a ação, o relatório completo mostrado ao usuário,
        o traceback (se houver) e a versão do CorelDRAW (a versão do programa e a higienização de
        caminhos/usuário são do gravar_log). Sem problema, só grava com 'registrar tudo'. Gravou:
        dispara o envio silencioso em segundo plano (mesma função do launcher; sem credencial, fica
        para o próximo envio). Nunca levanta erro."""
        try:
            if not problema and not self._registrar_tudo():
                return None
            corel_v = (self.estado_corel or {}).get("versao_nome") or "desconhecida"
            texto = f"Ação: {acao}\n{self.motor().rotulo}: {corel_v}\n\nRelatório:\n{str(relatorio).rstrip()}\n"
            if tb:
                texto += f"\nTraceback:\n{str(tb).rstrip()}\n"
            caminho = self._f["gravar_log"](f"janela ({acao})", f"{acao}: "
                                            + ("ERRO/aviso/exceção" if problema else "sem erro"), texto)
            if caminho:
                self._f["enviar_fundo"]()
            return caminho
        except Exception:
            return None

    def ocupado(self, faixa="corel"):
        return self._ocupado.get(faixa, False)

    def _thread(self, alvo, nome):
        t = threading.Thread(target=alvo, name=nome, daemon=True)
        self._threads.append(t)
        t.start()

    def _em_segundo_plano(self, faixa, tarefa, texto="Trabalhando...", acao="tarefa"):
        with self._trava:
            if self._ocupado[faixa] or self.fechando:
                ocupado = True
            else:
                ocupado = False
                self._ocupado[faixa] = True
        if ocupado:
            self._mostrar("Aguarde: ainda estou terminando a tarefa anterior.")
            return {"ok": False, "ocupado": True}
        self.emitir({"tipo": "ocupado", "faixa": faixa, "ativo": True, "texto": texto})

        def rodar():
            medir = acao != "conferir Corel"       # conferir o Corel é rápido e acontece o tempo todo
            try:
                if medir:
                    rt.iniciar(acao, self.pasta_logs)
                    self.emitir({"tipo": "log_inicio", "acao": acao, "arquivo": rt.REGISTRO.caminho or ""})
                tarefa()
            except Exception as e:
                rt.nota("EXCEÇÃO: %s: %s" % (type(e).__name__, e))
                # log com a ação (e a versão do Corel) na origem, mais o traceback; envio silencioso
                caminho = None
                try:
                    corel_v = (self.estado_corel or {}).get("versao_nome") or "desconhecida"
                    caminho = self._f["gravar_excecao"](f"janela ({acao}; {self.motor().rotulo}: {corel_v})",
                                                        type(e), e, e.__traceback__)
                    if caminho:
                        self._f["enviar_fundo"]()
                except Exception:
                    pass
                detalhe = f"\nDetalhes em {caminho}" if caminho else ""
                self._mostrar(f"Erro inesperado: {e}{detalhe}")
                if self.motor_nome == motores.COREL:        # o texto do Corel fica como era
                    texto = (f"{e}\n\nSe alguma peça já tinha sido movida, aperte Ctrl+Z "
                             f"uma vez no CorelDRAW para desfazer.{detalhe}")
                else:       # no TraceDraw cada etapa (run_script) é um Ctrl+Z; o tipo ajuda quando e vem vazio
                    texto = (f"{type(e).__name__}: {e}\n\nSe alguma peça já tinha sido movida, use Ctrl+Z no "
                             f"{self.motor().rotulo} (uma vez por etapa) para desfazer.{detalhe}")
                self.emitir({"tipo": "erro", "titulo": "Erro inesperado", "mensagem": texto})
            finally:
                if medir:
                    rt.fim()
                    try:        # o log de tempo da execução sobe em segundo plano (sem login, sem travar)
                        self._f["enviar_fundo"]()
                    except Exception:
                        pass
                with self._trava:
                    self._ocupado[faixa] = False
                self.emitir({"tipo": "ocupado", "faixa": faixa, "ativo": False})

        self._thread(rodar, f"tarefa-{faixa}")
        return {"ok": True}

    def esperar(self, timeout=20):
        """Testes: espera as threads terminarem."""
        for _ in range(5):
            for t in list(self._threads):
                t.join(timeout)
            if not any(t.is_alive() for t in self._threads):
                break

    # ------------------------------------------------------------ começo
    def _pagina(self):
        e = self.estado_corel
        return tuple(e["pagina"]) if e and e.get("pagina") else None

    def tamanhos(self):
        """'tamanhos': as 3 opções + os salvos (a Tk mostra numa lista só); 'opcoes_tamanho' e
        'salvos' separados (a web mostra os salvos só dentro de Personalizado); 'pagina': o
        tamanho da página atual lido do Corel ([largura, altura] ou None)."""
        pagina = self._pagina()
        return {"tamanhos": configuracao.lista_tamanhos(self.cfg, pagina),
                "opcoes_tamanho": configuracao.opcoes_tamanho(self.cfg, pagina),
                "salvos": configuracao.salvos(self.cfg),
                "pagina": list(pagina) if pagina else None,
                "selecionado": self.cfg.get("tamanho", configuracao.ID_PAGINA)}

    def _pagina_lida(self, pagina):
        """O tamanho da página lido na hora de simular/encaixar: guarda e avisa a tela."""
        if not pagina:
            return
        if self.estado_corel is None:
            self.estado_corel = {}
        if list(self.estado_corel.get("pagina") or []) == list(pagina):
            return
        self.estado_corel["pagina"] = list(pagina)
        dados = {"tipo": "tamanhos"}
        dados.update(self.tamanhos())
        self.emitir(dados)

    def avisos_launcher(self):
        return (os.environ.get(VAR_AVISOS) or os.environ.get(VAR_AVISOS_ANTIGA) or "").strip()

    def estado_inicial(self):
        dados = {"nome_app": tema_janela.NOME_APP, "versao_app": VERSAO_APP,
                 "icone": tema_janela.icone_data_uri(),
                 "msg_desfazer": servico.MSG_DESFAZER, "opcoes": configuracao.opcoes_da_tela(self.cfg),
                 "cores_pecas": list(tema_janela.CORES_PECAS), "aviso_config": self.aviso_config or "",
                 "avisos_launcher": self.avisos_launcher()}
        dados.update(self.tamanhos())
        dados["predefinicoes"] = predefinicoes.resumo(self.predef)
        dados["bases"] = predefinicoes.bases_resumo(self.predef)
        dados["motor"] = self.info_motor()
        return dados

    def _emitir_versao(self):
        try:
            local = self._f["versao_atual"]()
            texto = f"v{VERSAO_APP} · {reg.texto_versao(local)}"
        except Exception:
            texto = f"v{VERSAO_APP}"
        self.emitir({"tipo": "versao", "texto": texto})

    def verificar_tudo(self):
        """Começo da janela: a versão instalada (sem rede) e o estado do CorelDRAW."""
        self._thread(self._emitir_versao, "versao")
        return self.atualizar_corel()

    def abrir_pasta_logs(self):
        try:
            self._f["abrir_pasta"](reg.PASTA_LOGS)
            return {"ok": True}
        except OSError as e:
            self._mostrar(f"Não deu para abrir a pasta de logs: {e}")
            return {"ok": False}

    # ------------------------------------------------------------ CorelDRAW
    def _ler_corel(self):
        with self.motor().na_thread():      # Corel: corel.com_na_thread (como antes); TraceDraw: nada de COM
            estado = self._f["estado_corel"]()
        self.estado_corel = estado
        dados = {"tipo": "corel", "estado": estado, "motor": self.info_motor()}
        dados.update(self.tamanhos())
        self.emitir(dados)
        # Corel aberto que não responde vai para o log (uma vez por sessão); Corel fechado, não
        if (estado.get("diagnostico") and estado.get("mensagem") != corel.MSG_NAO_ABERTO
                and not self._diagnostico_gravado):
            self._diagnostico_gravado = True
            self._log("%s não conectou" % self.motor().rotulo, estado["diagnostico"])
        return estado

    def atualizar_corel(self):
        return self._em_segundo_plano("corel", self._ler_corel,
                                      motores.trocar_nome("Conferindo o CorelDRAW...", self.motor()),
                                      acao="conferir Corel")

    def diagnostico(self):
        e = self.estado_corel or {}
        return {"texto": e.get("diagnostico", "")}

    def copiar_diagnostico(self, texto=None):
        texto = texto or self.diagnostico()["texto"]
        if not texto:
            return {"ok": False, "mensagem": "Não há diagnóstico: o %s está conectado." % self.motor().rotulo}
        try:
            ok, msg = self._f["copiar"](texto)
        except Exception as e:
            ok, msg = False, f"Não deu para copiar ({e}). Selecione o texto e copie com Ctrl+C."
        return {"ok": bool(ok), "mensagem": msg}

    def _progresso(self, fracao, texto, cancelavel=None):
        """Barra de progresso: manda no máximo um evento a cada 1% (ou quando a etapa muda).
        cancelavel=False: sem o botão Cancelar (ações que não param no meio, como as do catálogo)."""
        fracao = max(0.0, min(1.0, float(fracao)))
        etapa = texto.split(" (")[0]
        ultima, etapa_antes = self._ultimo_progresso
        if fracao < 1.0 and etapa == etapa_antes and abs(fracao - ultima) < 0.01:
            return
        self._ultimo_progresso = (fracao, etapa)
        # movendo as peças no Corel não dá mais para cancelar (o Ctrl+Z desfaz)
        if cancelavel is None:
            cancelavel = fracao < 1.0 and not texto.startswith(servico.TEXTO_MOVENDO)
        self.emitir({"tipo": "progresso", "fracao": round(fracao, 3), "texto": texto,
                     "cancelavel": cancelavel})

    def cancelar(self):
        """Botão Cancelar: interrompe a leitura dos contornos ou o cálculo (nada é movido)."""
        if not self.ocupado("corel"):
            return {"ok": False, "mensagem": "Não há cálculo em andamento."}
        self._cancelar.set()
        self.emitir({"tipo": "progresso", "fracao": max(0.0, self._ultimo_progresso[0]),
                     "texto": "Cancelando...", "cancelavel": False})
        return {"ok": True}

    def _rodar(self, dados, simular):
        try:
            # a margem na 'Página atual' é conferida no servico, com a página lida na hora
            op = configuracao.ler_opcoes(dados, self.cfg)
        except configuracao.ErroValor as e:
            return {"ok": False, "mensagem": str(e)}
        configuracao.lembrar(self.cfg, op)
        erro = configuracao.gravar(self.cfg, self.pasta)
        if erro:
            self._mostrar(erro)

        def tarefa():
            self._ultimo_progresso = (-1.0, "")
            self._cancelar.clear()
            saida = self._f["rodar"](op, simular, progresso=self._progresso, cancelar=self._cancelar.is_set)
            self._pagina_lida(saida.get("pagina"))
            saida["tipo"] = "resultado"
            self.emitir(saida)
            falhou = (not saida["ok"] and saida["mensagem"] and saida.get("n_pecas_lidas", 0)
                      and not saida.get("cancelado"))
            if falhou or (saida.get("avisos") and not saida.get("cancelado")) or self._registrar_tudo():
                relatorio = "\n".join([str(saida.get("mensagem", ""))] + linhas_resultado(saida))
                self._registrar_acao("simular" if simular else "encaixar", relatorio,
                                     problema=bool(falhou or saida.get("avisos")))
            if not simular:
                self._ler_corel()        # o número de peças e o tamanho da página podem ter mudado

        texto = "Simulando..." if simular else "Encaixando..."
        return self._em_segundo_plano("corel", tarefa, texto, acao="simular" if simular else "encaixar")

    def ler_pecas(self, dados=None):
        """Botão "Ler peças": lê a seleção (ou a página), mostra as peças distintas com a
        miniatura, o tamanho e o campo de quantidade (evento 'pecas'). A geometria fica no cache:
        Simular e Encaixar não leem os nós de novo."""
        dados = dict(dados or {})
        dados.pop("quantidades", None)        # as quantidades não importam para ler
        reler = bool(dados.pop("reler", True))  # o botão relê tudo; "Agrupar" usa o que já foi lido
        try:
            op = configuracao.ler_opcoes(dados, self.cfg)
        except configuracao.ErroValor as e:
            return {"ok": False, "mensagem": str(e)}
        configuracao.lembrar(self.cfg, op)
        self._gravar()
        if reler and not self.ocupado("corel"):
            self.cache.limpar()

        def tarefa():
            self._ultimo_progresso = (-1.0, "")
            self._cancelar.clear()
            saida = self._f["ler_lista"](op, progresso=self._progresso, cancelar=self._cancelar.is_set)
            saida["tipo"] = "pecas"
            self.emitir(saida)

        return self._em_segundo_plano("corel", tarefa, "Lendo as peças...", acao="ler peças")

    def aplicar_quantidade_todas(self, valor, atuais=None):
        """'Aplicar a todas': a mesma quantidade em todas as peças da lista (atuais = {chave: quantidade
        que a tela mostra}). As que estão em 'encher' ficam em 'encher' e a mensagem avisa. Valor
        inválido (vazio, 0, negativo, decimal, texto, 'encher') é recusado e nada muda. Com as iguais
        agrupadas, cada linha (grupo) recebe o valor. A tela ainda ajusta cada peça depois."""
        from nesting.quantidades import ErroQuantidade, aplicar_a_todas
        atuais = dict(atuais or {})
        try:
            novas, mantidas = aplicar_a_todas(list(atuais), atuais, valor)
        except ErroQuantidade as e:
            return {"ok": False, "mensagem": str(e), "quantidades": {}, "mantidas": 0}
        n = len(novas) - len(mantidas)
        valor_n = next((v for v in novas.values() if v != "encher"), None)
        if not novas:
            return {"ok": False, "mensagem": "Leia as peças primeiro (botão \"Ler peças\").",
                    "quantidades": {}, "mantidas": 0}
        texto = f"Quantidade {valor_n} aplicada a {n} peça(s)." if n else "Nenhuma peça mudou."
        if mantidas:
            texto += (f" {len(mantidas)} peça(s) em \"Encher\" continuam em \"Encher\" "
                      f"(tire o Encher da peça para dar um número).")
        texto += " Ajuste cada peça se precisar."
        return {"ok": True, "mensagem": texto,
                "quantidades": {str(k): v for k, v in novas.items()}, "mantidas": len(mantidas)}

    def _acabamento(self, funcao, dados, texto):
        """Organizar adesivo / Pronto para SVG: valida as opções, roda no Corel (uma tarefa de cada
        vez) e emite 'acabamento' com {ok, mensagem, linhas}. Erros e 'caso não tratado' vão para o log."""
        from nesting.acabamento import ErroAcabamento
        import servico as _s
        breve = self._em_breve("adesivo" if funcao == "adesivo" else "svg")
        if not breve and funcao == "svg" and isinstance(dados, dict) and dados.get("adesivo_no_svg") in (
                True, "true", "True", 1, "1"):
            breve = self._em_breve("adesivo")       # 'Transformar em adesivo' precisa do adesivo
        if breve:
            return breve
        try:
            _s.ler_opcoes_acabamento(dados)
        except ErroAcabamento as e:
            return {"ok": False, "mensagem": str(e)}

        if funcao == "svg" and isinstance(dados, dict) and dados.get("criar_base") in (True, "true", "True", 1, "1"):
            # a base é a predefinição escolhida na seção 'Enviar ao catálogo' (None = "Não criar base")
            dados = dict(dados, base=predefinicoes.base_atual(self.predef))

        def tarefa():
            self._ultimo_progresso = (-1.0, "")
            self._cancelar.clear()
            f_acabamento = self._f["acabamento"]
            try:      # funções de teste sem o parâmetro `cancelar` continuam valendo
                aceita = "cancelar" in inspect.signature(f_acabamento).parameters
            except (TypeError, ValueError):
                aceita = False
            if aceita:
                saida = f_acabamento(funcao, dados, progresso=self._progresso, cancelar=self._cancelar.is_set)
            else:
                saida = f_acabamento(funcao, dados, progresso=self._progresso)
            saida["tipo"] = "acabamento"
            saida["funcao"] = funcao
            self.emitir(saida)
            if saida.get("cancelado"):        # o log registra que o usuário cancelou (e o que foi desfeito)
                self._registrar_acao("adesivo" if funcao == "adesivo" else "svg",
                                     "\n".join([str(saida.get("mensagem", ""))] + list(saida.get("linhas", []))),
                                     problema=False)
            ruins = [x for x in saida.get("linhas", []) if "ERRO" in x or "não tratado" in x or x.startswith("Aviso")]
            # TEMPORÁRIO: gradiente reconhecido também vai para o log (diagnóstico no Corel do usuário)
            gradientes = any(", gradiente (por " in x for x in saida.get("linhas", []))
            if ruins or saida.get("avisos") or gradientes or self._registrar_tudo():
                relatorio = "\n".join([str(saida.get("mensagem", ""))] + list(saida.get("linhas", []))
                                      + ["⚠ " + a for a in saida.get("avisos", [])])
                self._registrar_acao("adesivo" if funcao == "adesivo" else "svg", relatorio,
                                     problema=bool(ruins or saida.get("avisos") or gradientes))
            with rt.etapa(motores.trocar_nome("reconferir o estado do Corel", self.motor())):
                self._ler_corel()

        return self._em_segundo_plano("corel", tarefa, texto, acao="adesivo" if funcao == "adesivo" else "svg")

    def organizar_adesivo(self, dados=None):
        """Botão "Organizar adesivo/gravação": contorno externo + bitmap em PowerClip, na seleção."""
        return self._acabamento("adesivo", dados, "Organizando o adesivo...")

    def preparar_svg(self, dados=None):
        """Botão "Pronto para SVG (PathToMesh)": cores do PathToMesh na seleção."""
        return self._acabamento("svg", dados, "Preparando as cores do SVG...")

    # ------------------------------------------------------------ enviar ao catálogo
    ACOES_CATALOGO = {"cartao": "Lendo o documento...", "conferir": "Conferindo o troféu...",
                      "selecionar": "Selecionando...", "limpar": "Limpando o documento...",
                      "exportar": "Exportando o SVG...", "faltam": "Lendo a pasta CATALOGO...",
                      "pasta": "Lendo a pasta CATALOGO...", "abrir": "Abrindo no CorelDRAW...",
                      "sugerir": "Sugerindo materiais...", "aplicar_materiais": "Aplicando os materiais...",
                      "descartar_previa": "Descartando a prévia...", "regras": "Lendo as regras...",
                      "apagar_regra": "Apagando a regra...", "ignorar": "Tirando a seleção do SVG...",
                      "base_escolher": "Gravando a base...", "base_salvar": "Gravando a base...",
                      "base_excluir": "Excluindo a base...", "base_duplicar": "Gravando a base...",
                      "base_renomear": "Gravando a base...", "base_padrao": "Gravando a base...",
                      "base_medir": "Medindo a base selecionada...", "base_agora": "Criando a base...",
                      "base_trocar": "Procurando a base em perspectiva...",
                      "base_trocar_aplicar": "Tirando a base em perspectiva...",
                      "base_trocar_cancelar": "Voltando a seleção...",
                      "fazer_tudo": "Fazendo tudo..."}
    ACOES_BASE = ("base_escolher", "base_salvar", "base_excluir", "base_duplicar", "base_renomear",
                  "base_padrao", "base_medir")
    ACOES_MATERIAIS = ("sugerir", "aplicar_materiais", "descartar_previa", "regras", "apagar_regra")

    def catalogo(self, acao, dados=None):
        """Seção 'Enviar ao catálogo' (um documento por vez). O resultado chega no evento 'catalogo'."""
        if acao not in self.ACOES_CATALOGO:
            return {"ok": False, "mensagem": "Ação desconhecida."}
        dados = dados if isinstance(dados, dict) else {}
        # as predefinições de base são só arquivo; o resto fala com o programa de desenho
        sem_desenho = acao in self.ACOES_BASE and acao != "base_medir"
        breve = None if sem_desenho else self._em_breve(
            "base" if acao.startswith("base") else ("materiais" if acao in self.ACOES_MATERIAIS else "catalogo"))
        if breve:
            self.emitir(dict(breve, tipo="catalogo", acao=acao))
            return breve

        # TraceDraw: barra de progresso pelas etapas do log de tempo (no Corel fica como era: sem barra)
        pronto, plano = (getattr(self, "_troca_base", None) or {}).get("pronto"), acao
        if acao == "base_trocar_aplicar" and pronto:
            plano = "base_trocar_pronto"
        elif acao == "exportar" and dados.get("base_perspectiva") == "tirar":
            plano = "base_trocar_pronto" if pronto else "exportar_tirar"
        elif acao == "exportar" and isinstance(dados.get("troca"), dict) and not dados.get("base_perspectiva"):
            plano = "exportar_procurar"
        etapas = progresso_etapas.plano_catalogo(plano, self.motor_nome)
        andamento = None
        if etapas:
            def avisar(fracao, texto):
                cancelavel = False
                if acao == "fazer_tudo":
                    import tracedraw_fazer_tudo as tft
                    cancelavel = not (self._cancelar.is_set() or texto.startswith(tft.TEXTOS_GRAVANDO))
                self._progresso(fracao, texto, cancelavel=cancelavel)
            andamento = progresso_etapas.Andamento(avisar, etapas)

        def tarefa():
            self._ultimo_progresso = (-1.0, "")
            self._cancelar.clear()
            progresso_etapas.ligar(rt.REGISTRO, andamento)
            try:
                with rt.etapa("catálogo: " + acao):
                    saida = self._f["catalogo"](acao, dados)
            finally:
                progresso_etapas.ligar(rt.REGISTRO, None)
            if andamento is not None and saida.get("ok"):
                andamento.concluir()
            saida["tipo"], saida["acao"] = "catalogo", acao
            self.emitir(saida)
            if acao in ("cartao", "abrir") and saida.get("ok") and self.motor_nome == motores.TRACEDRAW:
                # o aviso da etapa Preparar: a resposta já está na tela; isto só lê e nunca vira erro
                import tracedraw_base_exportar as tbe
                self.emitir({"tipo": "base_perspectiva", "estado": "verificando"})
                self.emitir(dict(tbe.verificar(self.motor()), tipo="base_perspectiva"))
            falhas = [x for x in saida.get("linhas", []) if x.startswith("ERRO")]
            # TEMPORÁRIO: o diagnóstico dos preenchimentos vai sempre para o log (conferir o gradiente no Corel)
            diag = saida.get("diagnostico") or []
            if falhas or diag:
                self._registrar_acao("catálogo (%s)" % acao, "\n".join(list(saida.get("linhas", [])) + diag))

        return self._em_segundo_plano("corel", tarefa, motores.trocar_nome(self.ACOES_CATALOGO[acao], self.motor()),
                                      acao="catálogo (%s)" % acao)

    def _base_catalogo(self, acao, dados):
        """Predefinições de base: ficam no mesmo arquivo das outras predefinições."""
        try:
            if acao == "base_escolher":
                msg = predefinicoes.base_escolher(self.predef, dados.get("nome"))
            elif acao == "base_salvar":
                msg = predefinicoes.base_salvar(self.predef, dados.get("nome"), dados.get("valores"))
            elif acao == "base_duplicar":
                msg = predefinicoes.base_duplicar(self.predef, dados.get("nome"))
            elif acao == "base_renomear":
                msg = predefinicoes.base_renomear(self.predef, dados.get("nome"), dados.get("novo"))
            elif acao == "base_padrao":
                msg = predefinicoes.base_padrao(self.predef, dados.get("nome"), dados.get("marcar"))
            elif acao == "base_medir":
                import servico_catalogo as s
                nome = predefinicoes.limpar_nome(dados.get("nome"))     # antes de ir ao Corel
                medida = s.medir_base() if self.motor_nome == motores.COREL else self._medir_base_td()
                if not medida["ok"]:
                    return dict(predefinicoes.bases_resumo(self.predef), ok=False, mensagem=medida["mensagem"])
                msg = predefinicoes.base_criar(self.predef, nome, medida["valores"])
            else:
                msg = predefinicoes.base_excluir(self.predef, dados.get("nome"))
        except predefinicoes.ErroPredefinicao as e:
            return dict(predefinicoes.bases_resumo(self.predef), ok=False, mensagem=str(e))
        erro = predefinicoes.gravar(self.predef, self.pasta)
        return dict(predefinicoes.bases_resumo(self.predef), ok=not erro, mensagem=erro or msg)

    def _base_agora_td(self, base):
        """'Criar base agora' no TraceDraw (as regras do Corel; tracedraw_acabamento.py)."""
        import tracedraw_acabamento as tda
        from catalogo import conferencia as cf
        if not base:
            return {"ok": False, "mensagem": "Escolha uma predefinição de base (está em 'Não criar base')."}
        m = self.motor()
        try:
            with m.na_thread():
                ponte = m.conectar()
                linhas, arv = tda.criar_base_agora(ponte.cliente, base[0], base[1])
        except m.Erro as e:
            return {"ok": False, "mensagem": str(e)}
        except Exception as e:
            return {"ok": False, "mensagem": "Não criei a base: %s." % e}
        return {"ok": True, "linhas": linhas, "conferencia": cf.conferir(tda.itens_conferencia(arv)),
                "mensagem": "Base '%s' criada: veja no TraceDraw. Um Ctrl+Z desfaz." % base[0]}

    def _trocar_base(self, acao, dados):
        """'Tirar base em perspectiva' (só TraceDraw): 'base_trocar' = a prévia (seleciona, não muda nada) e guarda o plano;
        'base_trocar_aplicar' = faz exatamente o que a última prévia mostrou, uma vez só.
        dados da prévia: cores ({'interna', 'externa'}: '#rrggbb' ou '' = automática), forma ('auto'|'reta'|'redonda'), proporcao ('auto'|'predefinicao'), usar_3d, pronto (aplica
        materiais e adesivo e grava SVG e CDR 25), pasta, dpi, modo_cor. Da troca: existente ('substituir'|'outro_nome')."""
        plano, self._troca_base = getattr(self, "_troca_base", None), None
        m = self.motor()
        if self.motor_nome != motores.TRACEDRAW:
            return {"ok": False, "mensagem": motores.MSG_TROCAR_BASE}
        import tracedraw_base_exportar as tbe
        import tracedraw_catalogo as tcat
        import tracedraw_trocar_base as ttb
        from catalogo import conferencia as cf
        import tracedraw_pronto as tp
        from catalogo import caminhos, pronto as arq
        if acao == "base_trocar_cancelar":
            return tbe.cancelar(m, plano)
        base = predefinicoes.base_atual(self.predef)
        if acao == "base_trocar" and dados.get("proporcao") == "predefinicao" and not base:
            return {"ok": False, "mensagem": tbe.MSG_SEM_PREDEFINICAO}
        if acao == "base_trocar_aplicar" and not plano:
            return {"ok": False, "mensagem": "Clique em Tirar base em perspectiva para ver a prévia antes."}
        pronto = (plano or {}).get("pronto")
        if pronto and acao == "base_trocar_aplicar":
            ja = arq.existentes(pronto["destino"])
            if ja and dados.get("existente") == "outro_nome":
                pronto["destino"] = arq.outro_nome(pronto["destino"])
            elif ja and dados.get("existente") != "substituir":
                self._troca_base = plano                # a prévia continua valendo: só falta esta resposta
                return {"ok": False, "confirmar": "existe",
                        "mensagem": "Já existe:\n%s\n\nO que fazer?" % "\n".join(ja)}
        try:
            with m.na_thread():
                with rt.etapa("conectar ao TraceDraw"):
                    ponte = m.conectar()
                if acao == "base_trocar":
                    r = tbe.montar_previa(ponte.cliente, dados, base, self._preferencias_td(m))
                    self._troca_base = r["plano"]
                    return {"ok": True, "confirmar": True, "texto": r["texto"], "linhas": r["linhas"], "forma": r["forma"],
                            "cores": r["cores"],
                            "mensagem": "Prévia: nada foi mudado. O que sairia está selecionado no desenho."}
                if pronto:
                    r = tp.executar(ponte.cliente, plano, pronto["destino"], pronto["original"], pronto["dpi"],
                                    pronto["modo_cor"], self._f["versao_atual"]().get("curto", ""))
                    self._documento_catalogo = r["documento"] = tcat.documento_aberto(ponte.cliente)
                else:
                    r = ttb.aplicar(ponte.cliente, plano)
        except arq.ErroPronto as e:
            texto = str(e)
            return {"ok": False, "mensagem": texto[:1].upper() + texto[1:].rstrip(".") + ".",
                    "linhas": getattr(e, "linhas", [])}
        except caminhos.ErroCatalogo as e:
            return {"ok": False, "mensagem": str(e)}
        except ttb.tb.ErroTroca as e:
            texto = str(e)
            return {"ok": False, "mensagem": texto if texto[:1].isupper() else "Não tirei a base em perspectiva: %s." % texto}
        except m.Erro as e:
            extra = " Se a base já mudou no desenho, use Ctrl+Z no TraceDraw." if acao == "base_trocar_aplicar" else ""
            return {"ok": False, "mensagem": str(e) + extra}
        if pronto:
            faltam = len(r["sem_material"])
            return {"ok": True, "linhas": r["linhas"], "documento": r["documento"],
                    "conferencia": cf.conferir(ttb.tda.itens_conferencia(r["arvore"])),
                    "mensagem": "Pronto: base trocada, materiais e adesivo aplicados. SVG: %s. CDR 25 novo (é ele que "
                                "está aberto agora): %s.%s" % (r["svg"], r["cdr"], (
                                    " ATENÇÃO: %d peça(s) sem material reconhecido, veja a lista." % faltam) if faltam
                                    else (" Confira o material de %d peça(s) na lista." % len(r["duvidas"])
                                          if r["duvidas"] else ""))}
        return {"ok": True, "linhas": r["linhas"], "conferencia": cf.conferir(ttb.tda.itens_conferencia(r["arvore"])),
                "mensagem": "Base trocada por '%s': veja no TraceDraw. Um Ctrl+Z desfaz. O arquivo não foi salvo."
                            % plano["nome"]}

    @staticmethod
    def _preferencias_td(motor):
        """A pasta de preferências do TraceDraw em que a conexão foi achada ('' = não se sabe)."""
        conexao = getattr(getattr(motor, "deteccao", None), "conexao", None) or {}
        return getattr(motor, "pasta", None) or conexao.get("pasta") or ""

    def _medir_base_td(self):
        """'Salvar base selecionada como predefinição' no TraceDraw (só lê)."""
        import tracedraw_acabamento as tda
        m = self.motor()
        try:
            with m.na_thread():
                ponte = m.conectar()
                return {"ok": True, "valores": tda.medir_base(ponte.cliente), "mensagem": ""}
        except m.Erro as e:
            return {"ok": False, "mensagem": str(e)}
        except ValueError as e:
            return {"ok": False, "mensagem": "Não medi a base: %s." % e}

    def _catalogo_td(self, acao, dados):
        """Catálogo e materiais no TraceDraw (tracedraw_catalogo.py: as mesmas regras e saídas do Corel).
        None = ação que não fala com o programa de desenho (segue o caminho comum)."""
        import tracedraw_catalogo as t
        m, base = self.motor(), predefinicoes.base_atual(self.predef)
        if acao == "cartao":
            r = t.cartao(self.pasta, m)
            self._documento_catalogo = r.get("documento", "")
            self._titulo_catalogo = r.get("titulo", "")
        elif acao == "fazer_tudo":
            import servico_catalogo as s
            import tracedraw_fazer_tudo as tft
            self._troca_base = None                  # uma prévia antiga não vale mais
            r = tft.fazer(dados, self.pasta, self._f["versao_atual"]().get("curto", ""), m, base,
                          lambda: self._preferencias_td(m), self._cancelar.is_set, getattr(self, "_titulo_catalogo", ""))
            if r["ok"]:
                self._documento_catalogo, self._titulo_catalogo = r["documento"], r["titulo"]
                r["falta"] = s.faltam(self.pasta, r["documento"])
            r["pedido"] = dados
        elif acao == "conferir":
            r = t.conferir(m, base=base)
        elif acao == "selecionar":
            r = t.selecionar(dados.get("ids"), m)
        elif acao == "limpar":
            r = t.limpar(m, dados=dados)
            if r["ok"]:
                r["conferencia"] = t.conferir(m, base=base)
        elif acao == "ignorar":
            r = t.ignorar_selecao(m)
        elif acao == "exportar":
            import servico_catalogo as s
            import tracedraw_base_exportar as tbe
            plano, self._troca_base = getattr(self, "_troca_base", None), None
            r = tbe.exportar(dados, self.pasta, self._f["versao_atual"]().get("curto", ""), m, base, plano,
                             lambda: self._preferencias_td(m))
            self._troca_base = r.pop("plano", None)
            if "documento" in r:                      # o CDR novo é o que está aberto agora
                self._documento_catalogo = r["documento"]
            if r["ok"]:
                r["falta"] = s.faltam(self.pasta, getattr(self, "_documento_catalogo", ""))
            r["pedido"] = dados
        elif acao == "sugerir":
            r = t.sugerir_materiais(self.pasta, m)
            self._sugestao_materiais = r if r["ok"] else None
        elif acao == "aplicar_materiais":
            r = t.aplicar_materiais(self.pasta, getattr(self, "_sugestao_materiais", None), dados.get("escolhas"), m)
            if r["ok"]:
                self._sugestao_materiais = None
        elif acao == "descartar_previa":
            r = t.descartar_previa(m)
            if r["ok"]:
                self._sugestao_materiais = None
        elif acao == "abrir":
            r = t.abrir_cdr(dados.get("cdr"), self.pasta, m)
        else:
            return None
        return r

    def _catalogo(self, acao, dados):
        import servico_catalogo as s
        if acao in ("base_trocar", "base_trocar_aplicar", "base_trocar_cancelar"):
            return self._trocar_base(acao, dados)
        if acao == "fazer_tudo" and self.motor_nome != motores.TRACEDRAW:
            return {"ok": False, "mensagem": motores.MSG_FAZER_TUDO}
        if self.motor_nome != motores.COREL and acao != "base_agora":
            r = self._catalogo_td(acao, dados)
            if r is not None:
                return r
        if acao == "cartao":
            r = s.cartao(self.pasta)
            self._documento_catalogo = r.get("documento", "")
        elif acao == "conferir":
            r = s.conferir(base=predefinicoes.base_atual(self.predef))
        elif acao == "selecionar":
            r = s.selecionar(dados.get("ids"))
        elif acao == "limpar":
            r = s.limpar(dados=dados)
            if r["ok"]:
                r["conferencia"] = s.conferir(base=predefinicoes.base_atual(self.predef))
        elif acao == "ignorar":
            r = s.ignorar_selecao()
        elif acao == "base_agora" and self.motor_nome != motores.COREL:
            r = self._base_agora_td(predefinicoes.base_atual(self.predef))
        elif acao == "base_agora":
            r = s.criar_base_agora(predefinicoes.base_atual(self.predef))
        elif acao in self.ACOES_BASE:
            r = self._base_catalogo(acao, dados)
        elif acao == "exportar":
            r = s.exportar(dados, self.pasta, self._f["versao_atual"]().get("curto", ""),
                           base=predefinicoes.base_atual(self.predef))
            if r["ok"]:
                r["falta"] = s.faltam(self.pasta, getattr(self, "_documento_catalogo", ""))
            r["pedido"] = dados
        elif acao == "faltam":
            r = s.faltam(self.pasta, getattr(self, "_documento_catalogo", ""))
        elif acao == "pasta":
            r = s.definir_pasta(self.pasta, dados.get("pasta"))
        elif acao == "sugerir":
            r = s.sugerir_materiais(self.pasta)
            self._sugestao_materiais = r if r["ok"] else None
        elif acao == "aplicar_materiais":
            r = s.aplicar_materiais(self.pasta, getattr(self, "_sugestao_materiais", None), dados.get("escolhas"))
            if r["ok"]:
                self._sugestao_materiais = None
        elif acao == "descartar_previa":
            r = s.descartar_previa()
            if r["ok"]:
                self._sugestao_materiais = None
        elif acao == "regras":
            r = s.regras_materiais(self.pasta)
        elif acao == "apagar_regra":
            r = s.regras_materiais(self.pasta, dados)
        else:
            r = s.abrir_cdr(dados.get("cdr"), self.pasta)
        return r

    def simular(self, dados=None):
        return self._rodar(dados, True)

    def encaixar(self, dados=None):
        return self._rodar(dados, False)

    # ------------------------------------------------------------ tamanhos e opções
    def validar_tamanho(self, largura, altura):
        try:
            w, h = configuracao.validar_tamanho(largura, altura)
        except configuracao.ErroValor as e:
            return {"ok": False, "mensagem": str(e)}
        return {"ok": True, "mensagem": "", "largura": w, "altura": h, "texto": configuracao.nome_padrao(w, h)}

    def _gravar(self):
        erro = configuracao.gravar(self.cfg, self.pasta)
        if erro:
            self._mostrar(erro)
        return erro

    def salvar_tamanho(self, nome, largura, altura):
        try:
            item, msg = configuracao.salvar_personalizado(self.cfg, nome, largura, altura)
        except configuracao.ErroValor as e:
            return {"ok": False, "mensagem": str(e)}
        self.cfg["tamanho"] = item["id"]
        erro = self._gravar()
        r = {"ok": erro is None, "mensagem": erro or msg}
        r.update(self.tamanhos())
        return r

    def remover_tamanho(self, id_tamanho):
        try:
            msg = configuracao.remover_personalizado(self.cfg, id_tamanho)
        except configuracao.ErroValor as e:
            return {"ok": False, "mensagem": str(e)}
        erro = self._gravar()
        r = {"ok": erro is None, "mensagem": erro or msg}
        r.update(self.tamanhos())
        return r

    def guardar_opcoes(self, dados):
        mudados = configuracao.guardar_campos(self.cfg, dados)
        if mudados:
            self._gravar()
        return {"ok": True, "mudados": mudados, "alterada": self._predef_alterada(dados),
                "iguais": self._predef_iguais(dados)}

    # ------------------------------------------------------------ predefinições
    def _predef_iguais(self, dados):
        """Predefinições que batem com as opções da tela (chips ativos do acesso rápido)."""
        try:
            return predefinicoes.iguais(self.predef, predefinicoes.capturar(dados, self.cfg))
        except Exception:
            return []

    def _predef_alterada(self, dados):
        """True se as opções da tela diferem da predefinição selecionada (a tela mostra '(alterada)')."""
        try:
            return predefinicoes.alterada(self.predef, predefinicoes.capturar(dados, self.cfg))
        except Exception:
            return False

    def _predef_resposta(self, ok, msg, dados=None, aplicar=None):
        r = {"ok": ok, "mensagem": msg}
        r.update(predefinicoes.resumo(self.predef))
        r["alterada"] = self._predef_alterada(dados) if (dados is not None and ok) else False
        if aplicar is not None:
            r["opcoes"] = predefinicoes.para_tela(self.cfg, aplicar)
            r.update(self.tamanhos())
        return r

    def _predef_gravar(self):
        erro = predefinicoes.gravar(self.predef, self.pasta)
        if erro:
            self._mostrar(erro)
        return erro

    def predefinicoes(self):
        """A lista de nomes e a selecionada (a última usada); a tela chama ao abrir."""
        return self._predef_resposta(True, "")

    def predefinicao_aplicar(self, nome):
        """Escolheu uma predefinição: TODAS as opções dela valem na hora (configuração gravada)."""
        try:
            valores = predefinicoes.escolher(self.predef, nome)
        except predefinicoes.ErroPredefinicao as e:
            return self._predef_resposta(False, str(e))
        predefinicoes.aplicar_na_config(self.cfg, valores)
        self._gravar()
        erro = self._predef_gravar()
        return self._predef_resposta(erro is None, erro or "Predefinição \"%s\" aplicada." % nome, aplicar=valores)

    def predefinicao_nenhuma(self):
        """Voltou para 'sem predefinição': as opções atuais ficam como estão."""
        predefinicoes.desmarcar(self.predef)
        erro = self._predef_gravar()
        return self._predef_resposta(erro is None, erro or "")

    def predefinicao_salvar(self, nome, dados):
        """'Salvar': grava as opções atuais na predefinição (sobrescreve)."""
        try:
            msg = predefinicoes.salvar(self.predef, nome, predefinicoes.capturar(dados, self.cfg))
        except predefinicoes.ErroPredefinicao as e:
            return self._predef_resposta(False, str(e))
        erro = self._predef_gravar()
        return self._predef_resposta(erro is None, erro or msg, dados)

    def predefinicao_salvar_como(self, nome, dados):
        """'Salvar como…': cria uma predefinição nova (só pede o nome) e a deixa selecionada."""
        try:
            msg = predefinicoes.salvar_como(self.predef, nome, predefinicoes.capturar(dados, self.cfg))
        except predefinicoes.ErroPredefinicao as e:
            return self._predef_resposta(False, str(e))
        erro = self._predef_gravar()
        return self._predef_resposta(erro is None, erro or msg, dados)

    def predefinicao_renomear(self, nome, novo, dados=None):
        try:
            msg = predefinicoes.renomear(self.predef, nome, novo)
        except predefinicoes.ErroPredefinicao as e:
            return self._predef_resposta(False, str(e))
        erro = self._predef_gravar()
        return self._predef_resposta(erro is None, erro or msg, dados)

    def predefinicao_excluir(self, nome):
        try:
            msg = predefinicoes.excluir(self.predef, nome)
        except predefinicoes.ErroPredefinicao as e:
            return self._predef_resposta(False, str(e))
        erro = self._predef_gravar()
        return self._predef_resposta(erro is None, erro or msg)

    def predefinicoes_exportar(self, destino, nome=None):
        """Grava as predefinições (todas, ou só 'nome') no arquivo 'destino' que a janela escolheu."""
        try:
            msg = predefinicoes.gravar_exportacao(self.predef, destino, nome)
        except predefinicoes.ErroPredefinicao as e:
            return self._predef_resposta(False, str(e))
        return self._predef_resposta(True, msg)

    def predefinicoes_importar_ler(self, origem):
        """1º passo: lê e valida o arquivo (sem alterar nada) e diz quais nomes já existem."""
        self._importacao = None
        try:
            itens = predefinicoes.ler_arquivo_importacao(origem)
        except predefinicoes.ErroPredefinicao as e:
            return self._predef_resposta(False, str(e))
        self._importacao = itens
        r = self._predef_resposta(True, "")
        r["total"] = len(itens)
        r["conflitos"] = predefinicoes.conflitos(self.predef, itens)
        return r

    def predefinicoes_importar_aplicar(self, decisoes=None):
        """2º passo: importa o que foi lido, com a decisão do usuário para cada nome repetido."""
        itens = getattr(self, "_importacao", None)
        if not itens:
            return self._predef_resposta(False, "Não há nada para importar. Escolha o arquivo de novo.")
        try:
            msg = predefinicoes.importar(self.predef, itens, decisoes if isinstance(decisoes, dict) else {})
        except predefinicoes.ErroPredefinicao as e:
            return self._predef_resposta(False, str(e))
        self._importacao = None
        erro = self._predef_gravar()
        return self._predef_resposta(erro is None, erro or msg)

    def pode_fechar(self):
        """False (e um aviso na tela) enquanto o Corel está sendo mexido: fechar no meio deixaria
        o passo de desfazer do CorelDRAW aberto."""
        if self.ocupado("corel") and not self.fechando:
            self.emitir({"tipo": "aviso", "titulo": "Aguarde", "mensagem": motores.trocar_nome(MSG_ESPERE_FECHAR, self.motor())})
            return False
        return True

    def janela_pronta(self):
        """A tela apareceu: avisa o launcher (que então se fecha)."""
        return {"ok": avisar_launcher()}

    def registrar_erro(self, resumo, detalhes=""):
        caminho = self._log("(tela) " + str(resumo)[:500], str(detalhes)[:20000])
        return {"ok": bool(caminho)}


def _eh_furo(anel):
    """Na prévia, cada externo vem com área positiva (fórmula do laço) e cada furo com
    área negativa (o núcleo orienta os anéis)."""
    s = 0.0
    n = len(anel)
    for i in range(n):
        x1, y1 = anel[i]
        x2, y2 = anel[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return s < 0


def aneis_do_caminho(d):
    """Os anéis de um caminho SVG simples ('M x y L x y ... Z', o da miniatura de servico)."""
    aneis = []
    for parte in str(d or "").split("M")[1:]:
        numeros = parte.replace("Z", " ").replace("L", " ").split()
        try:
            valores = [float(v) for v in numeros]
        except ValueError:
            continue
        anel = list(zip(valores[0::2], valores[1::2]))
        if len(anel) >= 2:
            aneis.append(anel)
    return aneis


def linhas_resultado(d):
    """As linhas de texto do resultado (a Tk mostra; a web monta o mesmo a partir do resumo)."""
    linhas = []
    r = d.get("resumo")
    if r:
        linhas.append(f"{r['n_pecas']} peça(s) em {r['n_chapas']} chapa(s) · aproveitamento médio {r['aproveitamento']}%")
        linhas.append("Encaixe pelo contorno real (aproveitamento pela área real das peças)"
                      if r.get("modo") == "contorno"
                      else "Encaixe por retângulo (aproveitamento pela área das caixas)")
        if r.get("separado"):
            linhas.append("Cada peça nas suas próprias páginas.")
        if r.get("sobra_modo"):
            sb = r.get("sobra")
            linhas.append(("Sobra " + NOMES_LADOS.get(sb["lado"], sb["lado"]) + ": " + texto_sobra(sb)
                           + (" (última chapa)" if r["n_chapas"] > 1 else "")) if sb else "Sem sobra na última chapa.")
        if r.get("quantidades"):
            for p in r.get("pecas", []):
                if p.get("encher"):
                    linhas.append(f"  {p['nome']}: encher a chapa → {p['colocadas']} colocada(s)")
                elif p.get("pedidas"):
                    linhas.append(f"  {p['nome']}: {p['colocadas']} de {p['pedidas']}")
        for ch in r["chapas"]:
            nome = ch.get("nome") or f"Chapa {ch['numero']}"
            linhas.append(f"  {nome}: {ch['pecas']} peça(s), {ch['aproveitamento']}%")
        if r.get("quantidades") and r.get("faltaram"):
            faltas = "; ".join(f"{p['nome']}: faltaram {p['faltaram']} de {p['pedidas']}"
                               for p in r.get("pecas", []) if p.get("faltaram"))
            linhas.append(f"⚠ {r['faltaram']} das peças pedidas não couberam ({faltas}). As originais que não "
                          f"couberam ficam onde estão; as cópias que não couberam não são criadas.")
        elif r["nao_couberam"]:
            linhas.append(f"⚠ {r['nao_couberam']} peça(s) maiores que a chapa ficaram onde estavam.")
    for a in d.get("avisos", []):
        linhas.append("⚠ " + a)
    return linhas


TEXTO_MARGEM_PAGINA = "A margem da chapa (em Opções de encaixe) também vale aqui."
NOMES_LADOS = {"direita": "à direita", "embaixo": "embaixo", "esquerda": "à esquerda", "cima": "em cima"}
COR_SOBRA = "#34D399"


def texto_sobra(sb):
    """'412 × 400 mm' (as medidas da sobra, como na tela web)."""
    return f"{configuracao.formatar_mm(sb['w'])} × {configuracao.formatar_mm(sb['h'])} mm"


def texto_tamanho(item):
    """O texto que explica a opção de tamanho escolhida (igual na web e na Tk)."""
    if not item:
        return ""
    if item.get("tipo") == "pagina":
        lido = f" ({item['medidas']} mm, lida na hora de simular e de encaixar)" if item.get("largura") else \
            " (lida na hora de simular e de encaixar)"
        return "A chapa é a página inteira do documento ativo do CorelDRAW" + lido + ". " + TEXTO_MARGEM_PAGINA
    if item.get("tipo") == "a4":
        return "A4 em pé: 210 × 297 mm."
    if item.get("tipo") == "digitado":
        return "Personalizado: " + item.get("medidas", "") + " mm."
    return f"{item.get('nome', '')}: {item.get('medidas', '')} mm (salvo por você)."


def texto_corel(e):
    """(texto, ok) do cartão CorelDRAW (igual na web e na Tk)."""
    if e.get("ok"):
        partes = ["Conectado"]
        if e.get("versao_nome"):
            partes.append(e["versao_nome"])
        return " · ".join(partes) + ". " + e.get("mensagem", ""), True
    return e.get("mensagem", ""), False


# ---------------------------------------------------------------- janela Tkinter (reserva)

class JanelaTk(tk.Tk if tk else object):
    """A janela clássica, com as mesmas funções da web (o Controlador é o mesmo)."""

    TAMANHO = (1060, 740)
    TAMANHO_MINIMO = (860, 600)

    def __init__(self, controlador=None):
        super().__init__()
        self.title(f"{tema_janela.NOME_APP} - encaixe de peças no CorelDRAW")
        self.geometry(f"{self.TAMANHO[0]}x{self.TAMANHO[1]}")
        self.minsize(*self.TAMANHO_MINIMO)
        self.configure(bg=COR_FUNDO)
        self.report_callback_exception = reg.gancho_tk("janela tk")
        titulo, corpo, mono = tema_janela.familias_fontes(self)
        self.fontes = {"marca": (titulo, -17, "bold"), "cartao": (corpo, -13, "bold"), "texto": (corpo, -14),
                       "suave": (corpo, -13), "botao": (corpo, -13, "bold"), "grande": (titulo, -17, "bold"),
                       "mono": (mono, -12), "selo": (mono, -11)}
        tema_janela.preparar_janela(self)
        self.fila = queue.Queue()
        self.c = controlador or Controlador(self.fila.put)
        self._ids_tamanhos = []
        self._tamanhos = []
        self._previa = None
        self._montar()
        inicio = self.c.estado_inicial()
        self._carregar_opcoes(inicio)
        if inicio.get("avisos_launcher"):
            self._mostrar(inicio["avisos_launcher"])
        self.protocol("WM_DELETE_WINDOW", self._ao_fechar)
        self.after(80, self._ler_fila)
        self.after(30, self.c.janela_pronta)       # o launcher espera este sinal para se fechar
        self.c.verificar_tudo()

    # ------------------------------------------------------------ montagem
    def _rotulo(self, pai, texto="", cor=COR_SUAVE, fonte="suave", bg=COR_CARTAO, **kw):
        return tk.Label(pai, text=texto, fg=cor, bg=bg, font=self.fontes[fonte], anchor="w", justify="left", **kw)

    def _botao(self, pai, texto, comando, destaque=False, fonte="botao"):
        normal = (COR_DESTAQUE, COR_SOBRE_DESTAQUE) if destaque else (COR_BOTAO, COR_TEXTO)
        hover = (COR_MARCA, COR_SOBRE_MARCA) if destaque else (COR_BOTAO_HOVER, COR_TEXTO)
        b = tk.Button(pai, text=texto, bg=normal[0], fg=normal[1], activebackground=hover[0],
                      activeforeground=hover[1], disabledforeground=COR_APAGADO, bd=0, relief="flat",
                      cursor="hand2", padx=12, pady=5, highlightthickness=0, font=self.fontes[fonte], command=comando)
        b.bind("<Enter>", lambda _e: str(b.cget("state")) != "disabled" and b.configure(bg=hover[0], fg=hover[1]))
        b.bind("<Leave>", lambda _e: b.configure(bg=normal[0], fg=normal[1]))
        return b

    def _cartao(self, pai, titulo):
        cartao = tk.Frame(pai, bg=COR_CARTAO, padx=14, pady=10)
        cartao.pack(fill="x", pady=(0, 8))
        self._rotulo(cartao, titulo, COR_DESTAQUE, "cartao").pack(anchor="w")
        return cartao

    def _entrada(self, pai, variavel, largura=8):
        e = tk.Entry(pai, textvariable=variavel, width=largura, bg=COR_CAMPO, fg=COR_TEXTO, insertbackground=COR_TEXTO,
                     relief="flat", bd=0, highlightthickness=1, highlightbackground=COR_CAMPO,
                     highlightcolor=COR_DESTAQUE, font=self.fontes["texto"])
        return e

    def _marcar(self, pai, texto, variavel, valor=None):
        comum = dict(text=texto, bg=COR_CARTAO, fg=COR_TEXTO, activebackground=COR_CARTAO, activeforeground=COR_TEXTO,
                     selectcolor=COR_CAMPO, highlightthickness=0, bd=0, font=self.fontes["suave"], anchor="w",
                     command=self._guardar)
        if valor is None:
            return tk.Checkbutton(pai, variable=variavel, **comum)
        return tk.Radiobutton(pai, variable=variavel, value=valor, **comum)

    def _montar(self):
        f = self.fontes
        barra = tk.Frame(self, bg=COR_BARRA, height=56, padx=20)
        barra.pack(fill="x")
        barra.pack_propagate(False)
        self._img_logo = tema_janela.imagem_cabecalho(self, 30)
        if self._img_logo is not None:
            tk.Label(barra, image=self._img_logo, bg=COR_BARRA).pack(side="left", padx=(0, 10))
        tk.Label(barra, text=tema_janela.NOME_APP, fg=COR_DESTAQUE, bg=COR_BARRA, font=f["marca"]).pack(side="left")
        tk.Label(barra, text="ENCAIXE", fg=COR_SUAVE, bg=COR_BOTAO, font=f["selo"], padx=8, pady=2).pack(side="left", padx=(12, 0))
        self.lbl_versao = tk.Label(barra, text="", fg=COR_SUAVE, bg=COR_BARRA, font=f["mono"])
        self.lbl_versao.pack(side="right")
        linha = tk.Canvas(self, height=1, bg=COR_FUNDO, bd=0, highlightthickness=0)
        linha.pack(fill="x")
        linha.bind("<Configure>", lambda e: tema_janela.degrade_tk(linha, e.width))

        # Rodapé: logs e mensagens
        rodape = tk.Frame(self, bg=COR_FUNDO, padx=16)
        rodape.pack(side="bottom", fill="x", pady=(0, 10))
        lin = tk.Frame(rodape, bg=COR_FUNDO)
        lin.pack(fill="x")
        self._botao(lin, "Pasta de logs", self.c.abrir_pasta_logs).pack(side="right")
        self.txt = tk.Text(rodape, height=3, bg=COR_CAMPO, fg=COR_SUAVE, font=f["mono"], bd=0, padx=8, pady=4,
                           wrap="word", highlightthickness=0)
        self.txt.configure(state="disabled")
        self._txt_visivel = False

        corpo = tk.Frame(self, bg=COR_FUNDO, padx=16, pady=12)
        corpo.pack(fill="both", expand=True)
        esquerda = tk.Frame(corpo, bg=COR_FUNDO, width=440)
        esquerda.pack(side="left", fill="y")
        direita = tk.Frame(corpo, bg=COR_FUNDO)
        direita.pack(side="left", fill="both", expand=True, padx=(12, 0))

        # CorelDRAW
        c = self._cartao(esquerda, "CorelDRAW")
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x")
        self.lbl_corel = self._rotulo(lin, "Aguarde...", wraplength=300)
        self.lbl_corel.pack(side="left", fill="x", expand=True)
        self.btn_corel = self._botao(lin, "Atualizar", self.c.atualizar_corel)
        self.btn_corel.pack(side="right")
        # seletor do programa de desenho (motor.py), salvo no config.local.json; o padrão é o Corel
        lin = self._lin_motor = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x", pady=(6, 0))
        self._rotulo(lin, "Programa:").pack(side="left")
        self.var_motor = tk.StringVar(value=self.c.motor_nome)
        self.radios_motor = []
        for nome in motores.NOMES:
            r = tk.Radiobutton(lin, text=motores.ROTULOS[nome], value=nome, variable=self.var_motor,
                               command=lambda: self.c.escolher_motor(self.var_motor.get()),
                               bg=COR_CARTAO, fg=COR_TEXTO, selectcolor=COR_CAMPO, activebackground=COR_CARTAO,
                               activeforeground=COR_TEXTO, highlightthickness=0)
            r.pack(side="left", padx=(6, 0))
            self.radios_motor.append(r)
        self.lbl_motor_breve = self._rotulo(c, "Alguma função ainda não existe no programa escolhido: "
                                               "para ela, escolha o CorelDRAW.",
                                            wraplength=380)
        self.btn_diagnostico = self._botao(c, "Copiar diagnóstico", self._copiar_diagnostico)
        self._diag_visivel = False

        # Chapa
        c = self._cartao(esquerda, "Tamanho da página")
        self.lst = tk.Listbox(c, height=7, bg=COR_CAMPO, fg=COR_TEXTO, selectbackground=COR_MARCA,
                              selectforeground=COR_SOBRE_MARCA, bd=0, highlightthickness=0, activestyle="none",
                              font=f["suave"], exportselection=False)
        self.lst.pack(fill="x", pady=(6, 6))
        self.lst.bind("<<ListboxSelect>>", self._escolheu_tamanho)
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x")
        self.var_largura, self.var_altura, self.var_nome = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self._rotulo(lin, "L").pack(side="left")
        self._entrada(lin, self.var_largura, 7).pack(side="left", padx=(4, 6))
        self._rotulo(lin, "×  A").pack(side="left")
        self._entrada(lin, self.var_altura, 7).pack(side="left", padx=(4, 4))
        self._rotulo(lin, "mm").pack(side="left")
        for v in (self.var_largura, self.var_altura):
            v.trace_add("write", self._digitou_tamanho)
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x", pady=(6, 0))
        self._rotulo(lin, "Nome").pack(side="left")
        self._entrada(lin, self.var_nome, 14).pack(side="left", padx=(4, 6))
        self._botao(lin, "Salvar na lista", self._salvar_tamanho).pack(side="left")
        self.btn_remover = self._botao(lin, "Remover", self._remover_tamanho)
        self.btn_remover.pack(side="left", padx=(6, 0))
        self.lbl_tamanho = self._rotulo(c, "", wraplength=400)
        self.lbl_tamanho.pack(fill="x", pady=(4, 0))

        # Opções
        c = self._cartao(esquerda, "Opções")
        self.var_modo = tk.StringVar(value="contorno")
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x", pady=(4, 0))
        self._rotulo(lin, "Encaixe:").pack(side="left")
        self._marcar(lin, "Pelo contorno (economiza mais)", self.var_modo, "contorno").pack(side="left", padx=(6, 0))
        self._marcar(lin, "Por retângulo (rápido)", self.var_modo, "retangulo").pack(side="left", padx=(8, 0))
        self.var_precisao = tk.StringVar(value="equilibrado")
        self.var_limite = tk.StringVar()
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x")
        self._rotulo(lin, "Precisão:").pack(side="left")
        for valor, texto in (("rapido", "Rápido"), ("equilibrado", "Equilibrado"), ("maximo", "Máximo")):
            self._marcar(lin, texto, self.var_precisao, valor).pack(side="left", padx=(6, 0))
        self._rotulo(lin, "   Limite").pack(side="left")
        self._entrada(lin, self.var_limite, 4).pack(side="left", padx=(4, 4))
        self._rotulo(lin, "s").pack(side="left")
        self.var_limite.trace_add("write", lambda *_: self._guardar())
        self.var_sobra = tk.StringVar(value="retangular")
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x")
        self._rotulo(lin, "Sobra:").pack(side="left")
        self._marcar(lin, "Retangular (recomendado)", self.var_sobra, "retangular").pack(side="left", padx=(6, 0))
        self._marcar(lin, "Máximo aproveitamento", self.var_sobra, "maximo").pack(side="left", padx=(8, 0))
        self.var_lado_sobra = tk.StringVar(value="direita")
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x")
        self._rotulo(lin, "Lado da sobra:").pack(side="left")
        for valor, texto in (("direita", "Direita"), ("embaixo", "Embaixo"), ("esquerda", "Esquerda"),
                             ("cima", "Em cima")):
            self._marcar(lin, texto, self.var_lado_sobra, valor).pack(side="left", padx=(6, 0))
        self.var_marcar_sobra = tk.BooleanVar()
        self._marcar(c, "Marcar a sobra no Corel (camada \"Sobra\")", self.var_marcar_sobra).pack(anchor="w")
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x", pady=(4, 2))
        self.var_espaco, self.var_margem = tk.StringVar(), tk.StringVar()
        self._rotulo(lin, "Espaço entre peças").pack(side="left")
        self._entrada(lin, self.var_espaco, 5).pack(side="left", padx=(4, 4))
        self._rotulo(lin, "mm     Margem").pack(side="left")
        self._entrada(lin, self.var_margem, 5).pack(side="left", padx=(4, 4))
        self._rotulo(lin, "mm").pack(side="left")
        for v in (self.var_espaco, self.var_margem):
            v.trace_add("write", lambda *_: self._guardar())
        self.var_rotacao = tk.BooleanVar()
        self._marcar(c, "Pode girar as peças", self.var_rotacao).pack(anchor="w")
        self.var_separar = tk.BooleanVar()
        self._marcar(c, "Separar as partes dos grupos", self.var_separar).pack(anchor="w")
        self.var_separar_paginas = tk.BooleanVar()
        self._marcar(c, "Separar cada peça em páginas próprias", self.var_separar_paginas).pack(anchor="w")
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x")
        self.var_max_chapas = tk.StringVar()
        self._rotulo(lin, "Máximo de chapas").pack(side="left")
        self._entrada(lin, self.var_max_chapas, 5).pack(side="left", padx=(4, 4))
        self._rotulo(lin, "(vazio = sem limite)").pack(side="left")
        self.var_max_chapas.trace_add("write", lambda *_: self._guardar())
        self.var_pagina_inteira = tk.BooleanVar()
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x")
        self._marcar(lin, "Só a seleção", self.var_pagina_inteira, False).pack(side="left")
        self._marcar(lin, "Página inteira", self.var_pagina_inteira, True).pack(side="left", padx=(12, 0))
        self.var_mesma_pagina = tk.BooleanVar()
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x")
        self._marcar(lin, "Chapas extras em páginas novas", self.var_mesma_pagina, False).pack(side="left")
        self._marcar(lin, "Na mesma página", self.var_mesma_pagina, True).pack(side="left", padx=(12, 0))
        self.var_ajustar = tk.BooleanVar()
        self._marcar(c, "Mudar a página para o tamanho escolhido", self.var_ajustar).pack(anchor="w")
        self.var_centralizar_h = tk.BooleanVar()
        self._marcar(c, "Centralizar na horizontal", self.var_centralizar_h).pack(anchor="w")
        self.var_centralizar_v = tk.BooleanVar()
        self._marcar(c, "Centralizar na vertical", self.var_centralizar_v).pack(anchor="w")

        acoes = tk.Frame(esquerda, bg=COR_FUNDO)
        acoes.pack(fill="x", pady=(4, 0))
        self.btn_simular = self._botao(acoes, "Simular", lambda: self._rodar(True), fonte="grande")
        self.btn_simular.pack(side="left", ipady=4)
        self.btn_encaixar = self._botao(acoes, "ENCAIXAR", lambda: self._rodar(False), destaque=True, fonte="grande")
        self.btn_encaixar.pack(side="left", fill="x", expand=True, padx=(8, 0), ipady=4)
        # ADESIVOS e SVG: na mesma barra do ENCAIXAR, mesmo estilo (opções finas: cartão "Avançado")
        self.btn_adesivo = self._botao(acoes, "ADESIVOS", lambda: self._acabamento(True), fonte="grande")
        self.btn_adesivo.pack(side="left", padx=(8, 0), ipady=4)
        self.btn_svg = self._botao(acoes, "SVG", lambda: self._acabamento(False), fonte="grande")
        self.btn_svg.pack(side="left", padx=(8, 0), ipady=4)

        # Peças e quantidades
        c = tk.Frame(direita, bg=COR_CARTAO, padx=14, pady=10)
        c.pack(fill="x", pady=(0, 8))
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x")
        self._rotulo(lin, "Peças e quantidades", COR_DESTAQUE, "cartao").pack(side="left")
        self.btn_ler = self._botao(lin, "Ler peças", self._ler_pecas)
        self.btn_ler.pack(side="right")
        self.btn_agrupar = self._botao(lin, "Agrupar as iguais", self._agrupar)
        self._agrupar_visivel = False
        self.lbl_pecas = self._rotulo(c, "Clique em \"Ler peças\" para escolher quantas de cada peça (a original "
                                         "conta como uma). Sem ler, cada peça entra uma vez.", wraplength=520)
        self.lbl_pecas.pack(fill="x", pady=(4, 4))
        self.frm_todas = tk.Frame(c, bg=COR_CARTAO)          # só aparece depois de ler as peças
        self._rotulo(self.frm_todas, "Quantidade para todas").pack(side="left")
        self.var_qtd_todas = tk.StringVar(value="1")
        self._entrada(self.frm_todas, self.var_qtd_todas, 5).pack(side="left", padx=(6, 6))
        self.btn_aplicar_todas = self._botao(self.frm_todas, "Aplicar a todas", self._aplicar_a_todas)
        self.btn_aplicar_todas.pack(side="left")
        self._todas_visivel = False
        self.cv_pecas = tk.Canvas(c, bg=COR_CARTAO, height=1, bd=0, highlightthickness=0)
        self.cv_pecas.pack(fill="x")
        self.frm_pecas = tk.Frame(self.cv_pecas, bg=COR_CARTAO)
        self.cv_pecas.create_window(0, 0, window=self.frm_pecas, anchor="nw")
        self.frm_pecas.bind("<Configure>", lambda _e: self.cv_pecas.configure(
            scrollregion=self.cv_pecas.bbox("all")))
        self.cv_pecas.bind("<MouseWheel>", lambda e: self.cv_pecas.yview_scroll(int(-e.delta / 120), "units"))
        self._pecas = []
        self._agrupado = False
        self._vars_qtd = {}
        self._vars_encher = {}
        self._linhas_pecas = []

        # Adesivo e SVG do PathToMesh
        c = tk.Frame(direita, bg=COR_CARTAO, padx=14, pady=10)
        c.pack(fill="x", pady=(0, 8))
        self._rotulo(c, "Avançado: adesivo e SVG do PathToMesh (botões ADESIVOS e SVG, ao lado do ENCAIXAR)",
                     COR_DESTAQUE, "cartao").pack(anchor="w")
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x", pady=(4, 4))
        self.var_dpi = tk.StringVar(value="300")
        self.var_modo_cor = tk.StringVar(value="auto")
        self.var_limite_mdf6 = tk.StringVar(value="320")
        self._rotulo(lin, "Resolução (dpi)").pack(side="left")
        self._entrada(lin, self.var_dpi, 5).pack(side="left", padx=(6, 12))
        self._rotulo(lin, "Cor (auto/cmyk/rgb)").pack(side="left")
        self._entrada(lin, self.var_modo_cor, 6).pack(side="left", padx=(6, 12))
        self._rotulo(lin, "MDF 6 mm acima de (mm)").pack(side="left")
        self._entrada(lin, self.var_limite_mdf6, 6).pack(side="left", padx=(6, 0))
        self.var_regras_antigas = tk.BooleanVar(value=False)
        tk.Checkbutton(c, variable=self.var_regras_antigas, text="SVG: usar também as regras antigas (fundo por "
                       "tamanho; desligado por padrão)", bg=COR_CARTAO, fg=COR_TEXTO,
                       activebackground=COR_CARTAO, activeforeground=COR_TEXTO, selectcolor=COR_CAMPO,
                       highlightthickness=0, bd=0, font=self.fontes["suave"], anchor="w").pack(fill="x")
        self.var_criar_base = tk.BooleanVar(value=False)
        tk.Checkbutton(c, variable=self.var_criar_base, text="Criar a base ao converter para SVG (vale só para o "
                       "botão SVG)", bg=COR_CARTAO, fg=COR_TEXTO,
                       activebackground=COR_CARTAO, activeforeground=COR_TEXTO, selectcolor=COR_CAMPO,
                       highlightthickness=0, bd=0, font=self.fontes["suave"], anchor="w").pack(fill="x")
        self.var_adesivo_svg = tk.BooleanVar(value=False)
        self.ck_adesivo_svg = tk.Checkbutton(c, variable=self.var_adesivo_svg, text="Transformar em adesivo (vale só para o botão SVG; "
                       "só entra o que está TODO dentro do contorno)", bg=COR_CARTAO, fg=COR_TEXTO,
                       activebackground=COR_CARTAO, activeforeground=COR_TEXTO, selectcolor=COR_CAMPO,
                       highlightthickness=0, bd=0, font=self.fontes["suave"], anchor="w")
        self.ck_adesivo_svg.pack(fill="x")
        self.lbl_acab = self._rotulo(c, "ADESIVOS e SVG trabalham nas peças selecionadas no CorelDRAW. Ctrl+Z desfaz.", wraplength=520)
        self.lbl_acab.pack(fill="x", pady=(4, 0))

        # Resultado e pré-visualização
        c = tk.Frame(direita, bg=COR_CARTAO, padx=14, pady=10)
        c.pack(fill="both", expand=True)
        self._rotulo(c, "Resultado", COR_DESTAQUE, "cartao").pack(anchor="w")
        self.barra_prog = tk.Canvas(c, height=6, bg=COR_CAMPO, bd=0, highlightthickness=0)
        self.barra_prog.pack(fill="x", pady=(6, 2))
        lin = tk.Frame(c, bg=COR_CARTAO)
        lin.pack(fill="x")
        self.lbl_prog = self._rotulo(lin, "Escolha as opções e clique em Simular ou ENCAIXAR.")
        self.lbl_prog.pack(side="left", fill="x", expand=True)
        self.btn_cancelar = self._botao(lin, "Cancelar", self._cancelar)
        self._cancelar_visivel = False
        self.lbl_resultado = self._rotulo(c, "", COR_TEXTO, "texto", wraplength=520)
        self.lbl_resultado.pack(fill="x", pady=(6, 4))
        self.canvas = tk.Canvas(c, bg=COR_CAMPO, bd=0, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _e: self._desenhar_previa())

    # ------------------------------------------------------------ opções e tamanhos
    def _carregar_opcoes(self, inicio):
        op = inicio["opcoes"]
        self._carregando = True
        self.var_largura.set(op["largura"])
        self.var_altura.set(op["altura"])
        self.var_espaco.set(op["espaco"])
        self.var_margem.set(op["margem"])
        self.var_rotacao.set(op["rotacao"])
        self.var_pagina_inteira.set(op["pagina_inteira"])
        self.var_mesma_pagina.set(op["mesma_pagina"])
        self.var_ajustar.set(op["ajustar_pagina"])
        self.var_centralizar_h.set(bool(op.get("centralizar_h", False)))
        self.var_centralizar_v.set(bool(op.get("centralizar_v", False)))
        self.var_modo.set(op.get("modo", "contorno"))
        self.var_precisao.set(op.get("precisao", "equilibrado"))
        self.var_limite.set(op.get("limite_tempo", "60"))
        self.var_sobra.set(op.get("sobra", "retangular"))
        self.var_lado_sobra.set(op.get("lado_sobra", "direita"))
        self.var_marcar_sobra.set(bool(op.get("marcar_sobra", False)))
        self.var_separar.set(bool(op.get("separar_grupos", False)))
        self.var_separar_paginas.set(bool(op.get("separar_paginas", False)))
        self.var_max_chapas.set(op.get("max_chapas", "") or "")
        self._agrupado = bool(op.get("agrupar_iguais", False))
        self._selecionado = op["tamanho"]
        self._carregando = False
        self._mostrar_tamanhos(inicio["tamanhos"], inicio["selecionado"])
        if inicio.get("aviso_config"):
            self._mostrar(inicio["aviso_config"])

    def _mostrar_tamanhos(self, tamanhos, selecionado):
        self._tamanhos = tamanhos
        self._ids_tamanhos = [t["id"] for t in tamanhos]
        self.lst.delete(0, "end")
        for t in tamanhos:
            marca = "★ " if t["tipo"] == "personalizado" else ""
            self.lst.insert("end", f"{marca}{t['nome']}  —  {t['medidas']}")
        self._selecionado = selecionado
        if selecionado in self._ids_tamanhos:
            i = self._ids_tamanhos.index(selecionado)
            self.lst.selection_set(i)
            self.lst.see(i)
        self._atualizar_remover()

    def _atualizar_remover(self):
        estado = "normal" if str(self._selecionado).startswith("pers:") else "disabled"
        self.btn_remover.configure(state=estado)

    def _escolheu_tamanho(self, _evento=None):
        sel = self.lst.curselection()
        if not sel:
            return
        item = self._tamanhos[sel[0]]
        self._selecionado = item["id"]
        if item["tipo"] == "personalizado":      # um salvo põe as medidas nos campos de Personalizado
            self._carregando = True               # (A4 e a página não mexem nos campos)
            self.var_largura.set(configuracao.formatar_mm(item["largura"]))
            self.var_altura.set(configuracao.formatar_mm(item["altura"]))
            self._carregando = False
        self.lbl_tamanho.configure(text=texto_tamanho(item), fg=COR_SUAVE)
        self._atualizar_remover()
        self._guardar()

    def _digitou_tamanho(self, *_):
        if getattr(self, "_carregando", False):
            return
        self._selecionado = configuracao.ID_DIGITADO
        self.lst.selection_clear(0, "end")
        if configuracao.ID_DIGITADO in self._ids_tamanhos:
            self.lst.selection_set(self._ids_tamanhos.index(configuracao.ID_DIGITADO))
        r = self.c.validar_tamanho(self.var_largura.get(), self.var_altura.get())
        self.lbl_tamanho.configure(text=("Tamanho digitado: " + r["texto"]) if r["ok"] else r["mensagem"],
                                   fg=COR_SUAVE if r["ok"] else COR_AVISO)
        self._atualizar_remover()
        self._guardar()

    def _salvar_tamanho(self):
        r = self.c.salvar_tamanho(self.var_nome.get(), self.var_largura.get(), self.var_altura.get())
        self.lbl_tamanho.configure(text=r["mensagem"], fg=COR_OK if r["ok"] else COR_AVISO)
        if r.get("tamanhos"):
            self.var_nome.set("")
            self._mostrar_tamanhos(r["tamanhos"], r["selecionado"])

    def _remover_tamanho(self):
        r = self.c.remover_tamanho(self._selecionado)
        self.lbl_tamanho.configure(text=r["mensagem"], fg=COR_OK if r["ok"] else COR_AVISO)
        if r.get("tamanhos"):
            self._mostrar_tamanhos(r["tamanhos"], r["selecionado"])

    def opcoes(self):
        return {"tamanho": self._selecionado, "largura": self.var_largura.get(), "altura": self.var_altura.get(),
                "espaco": self.var_espaco.get(), "margem": self.var_margem.get(),
                "rotacao": bool(self.var_rotacao.get()), "pagina_inteira": bool(self.var_pagina_inteira.get()),
                "mesma_pagina": bool(self.var_mesma_pagina.get()), "ajustar_pagina": bool(self.var_ajustar.get()),
                "modo": self.var_modo.get(), "precisao": self.var_precisao.get(),
                "limite_tempo": self.var_limite.get(), "separar_grupos": bool(self.var_separar.get()),
                "separar_paginas": bool(self.var_separar_paginas.get()), "max_chapas": self.var_max_chapas.get(),
                "sobra": self.var_sobra.get(), "lado_sobra": self.var_lado_sobra.get(),
                "marcar_sobra": bool(self.var_marcar_sobra.get()),
                "centralizar_h": bool(self.var_centralizar_h.get()),
                "centralizar_v": bool(self.var_centralizar_v.get()),
                "agrupar_iguais": bool(self._agrupado), "quantidades": self._quantidades()}

    # ------------------------------------------------------------ peças e quantidades
    def _quantidades(self):
        q = {}
        for p in self._pecas:
            chave = p["chave"]
            if self._vars_encher.get(chave) is not None and self._vars_encher[chave].get():
                q[chave] = "encher"
            elif self._vars_qtd.get(chave) is not None:
                v = str(self._vars_qtd[chave].get() or "").strip()
                if v:
                    q[chave] = v
        return q

    def _ler_pecas(self, reler=True):
        r = self.c.ler_pecas(dict(self.opcoes(), reler=reler))
        if not r.get("ok") and r.get("mensagem"):
            self.lbl_pecas.configure(text="⚠ " + r["mensagem"], fg=COR_AVISO)

    def _aplicar_a_todas(self):
        atuais = {p["chave"]: ("encher" if self._vars_encher[p["chave"]].get() else self._vars_qtd[p["chave"]].get())
                  for p in self._pecas}
        r = self.c.aplicar_quantidade_todas(self.var_qtd_todas.get(), atuais)
        if not r["ok"]:
            self.lbl_pecas.configure(text="⚠ " + r["mensagem"], fg=COR_AVISO)
            return
        for p in self._pecas:
            chave = p["chave"]
            nova = r["quantidades"][str(chave)] if str(chave) in r["quantidades"] else r["quantidades"][chave]
            if nova != "encher":
                self._vars_qtd[chave].set(str(nova))
        self.lbl_pecas.configure(text="✅ " + r["mensagem"], fg=COR_OK)
        self._guardar()

    def _agrupar(self):
        self._agrupado = not self._agrupado
        self._ler_pecas(reler=False)

    def _mostrar_pecas(self, d):
        self._barra(1.0 if d.get("ok") else 0.0)
        self._mostrar_cancelar(False)
        if not d.get("ok"):
            self.lbl_pecas.configure(text="⚠ " + (d.get("mensagem") or "Não deu para ler as peças."), fg=COR_AVISO)
            self.lbl_prog.configure(text="", fg=COR_SUAVE)
            return
        mudou = self._agrupado != bool(d.get("agrupado"))
        self._agrupado = bool(d.get("agrupado"))
        antes = {} if mudou else self._quantidades()
        self._pecas = list(d.get("pecas") or [])
        texto = d.get("mensagem", "")
        if d.get("grupos_iguais") and not self._agrupado:
            texto += " Agrupe as iguais para dar uma quantidade a cada grupo."
        self.lbl_pecas.configure(text="✅ " + texto, fg=COR_OK)
        self.lbl_prog.configure(text="Peças lidas. Escolha as quantidades e clique em Simular ou ENCAIXAR.",
                                fg=COR_SUAVE)
        mostrar_agrupar = bool(d.get("grupos_iguais")) or self._agrupado
        self.btn_agrupar.configure(text="Separar de novo" if self._agrupado else "Agrupar as iguais")
        if mostrar_agrupar and not self._agrupar_visivel:
            self.btn_agrupar.pack(side="right", padx=(0, 6))
        elif not mostrar_agrupar and self._agrupar_visivel:
            self.btn_agrupar.pack_forget()
        self._agrupar_visivel = mostrar_agrupar
        if self._pecas and not self._todas_visivel:
            self.frm_todas.pack(fill="x", pady=(0, 4), before=self.cv_pecas)
        elif not self._pecas and self._todas_visivel:
            self.frm_todas.pack_forget()
        self._todas_visivel = bool(self._pecas)
        for linha in self._linhas_pecas:
            linha.destroy()
        self._linhas_pecas = []
        self._vars_qtd, self._vars_encher = {}, {}
        for p in self._pecas:
            self._linha_peca(p, antes.get(p["chave"], p["quantidade"]))
        altura = min(len(self._pecas), 5) * 44
        self.cv_pecas.configure(height=max(1, altura))
        self._guardar()

    def _linha_peca(self, p, quantidade):
        lin = tk.Frame(self.frm_pecas, bg=COR_CARTAO)
        lin.pack(fill="x", pady=2)
        self._linhas_pecas.append(lin)
        mini = tk.Canvas(lin, bg=COR_CAMPO, width=40, height=40, bd=0, highlightthickness=0)
        mini.pack(side="left")
        aneis = aneis_do_caminho(p.get("d", ""))
        lado = max(float(p["largura"]), float(p["altura"]), 0.01)
        escala = 34.0 / lado
        dx = 3 + (34 - float(p["largura"]) * escala) / 2
        dy = 3 + (34 - float(p["altura"]) * escala) / 2
        for anel in aneis:
            pts = [v for x, y in anel for v in (dx + x * escala, dy + y * escala)]
            if len(pts) >= 6:
                mini.create_polygon(*pts, fill=COR_CAMPO if _eh_furo(anel) else COR_DESTAQUE, outline="", width=0)
            elif len(pts) >= 4:
                mini.create_line(*pts, fill=COR_DESTAQUE)
        iguais = f" · {p['iguais']} iguais" if p.get("iguais", 1) > 1 else ""
        medidas = f"{configuracao.formatar_mm(p['largura'])} × {configuracao.formatar_mm(p['altura'])} mm{iguais}"
        self._rotulo(lin, f"{p['nome']}\n{medidas}", COR_TEXTO, wraplength=300).pack(side="left", padx=(8, 0))
        var_encher = tk.BooleanVar()
        var_encher.set(quantidade == "encher")
        var_qtd = tk.StringVar()
        var_qtd.set("1" if quantidade == "encher" else str(quantidade))
        self._marcar(lin, "Encher", var_encher).pack(side="right")
        self._entrada(lin, var_qtd, 5).pack(side="right", padx=(6, 6))
        self._rotulo(lin, "Qtd.").pack(side="right")
        self._vars_qtd[p["chave"]] = var_qtd
        self._vars_encher[p["chave"]] = var_encher

    def _guardar(self, *_):
        if not getattr(self, "_carregando", False):
            self.c.guardar_opcoes(self.opcoes())

    def _rodar(self, simular):
        r = self.c.simular(self.opcoes()) if simular else self.c.encaixar(self.opcoes())
        if not r.get("ok") and r.get("mensagem"):
            self.lbl_prog.configure(text="⚠ " + r["mensagem"], fg=COR_AVISO)

    def _acabamento(self, adesivo):
        dados = {"dpi": self.var_dpi.get(), "modo_cor": self.var_modo_cor.get(),
                 "limite_mdf6": self.var_limite_mdf6.get(),
                 "regras_antigas": bool(getattr(self, "var_regras_antigas", None) and self.var_regras_antigas.get()),
                 "pagina_inteira": bool(self.opcoes().get("pagina_inteira"))}
        if not adesivo:
            dados["criar_base"] = bool(getattr(self, "var_criar_base", None) and self.var_criar_base.get())
            dados["adesivo_no_svg"] = bool(getattr(self, "var_adesivo_svg", None) and self.var_adesivo_svg.get())
        r = self.c.organizar_adesivo(dados) if adesivo else self.c.preparar_svg(dados)
        if not r.get("ok") and r.get("mensagem"):
            self.lbl_acab.configure(text="⚠ " + r["mensagem"], fg=COR_AVISO)
            self.lbl_prog.configure(text="⚠ " + r["mensagem"], fg=COR_AVISO)

    def _cancelar(self):
        self._mostrar_cancelar(False)
        self.c.cancelar()

    def _mostrar_cancelar(self, visivel):
        if visivel and not self._cancelar_visivel:
            self.btn_cancelar.pack(side="right")
        elif not visivel and self._cancelar_visivel:
            self.btn_cancelar.pack_forget()
        self._cancelar_visivel = visivel

    def _copiar_diagnostico(self):
        texto = self.c.diagnostico()["texto"]
        r = self.c.copiar_diagnostico(texto)
        if not r["ok"] and texto:
            self._mostrar(texto)
        self._mostrar(r["mensagem"])

    # ------------------------------------------------------------ eventos do controlador
    def _ler_fila(self):
        try:
            while True:
                d = self.fila.get_nowait()
                if d.get("tipo") == "fechar":
                    self.destroy()
                    return
                self.tratar(d)
        except queue.Empty:
            pass
        self.after(80, self._ler_fila)

    def _ao_fechar(self):
        """Não fecha no meio de um encaixe (o Corel ficaria com o passo de desfazer aberto)."""
        if self.c.pode_fechar():
            self.destroy()

    def tratar(self, d):
        """Mostra na janela um evento do Controlador (só na thread do Tk)."""
        tipo = d.get("tipo")
        if tipo == "versao":
            self.lbl_versao.configure(text=d["texto"])
        elif tipo == "log" or tipo == "log_inicio":
            pass    # a janela Tk não tem aba de log ao vivo; o arquivo logs/tempo-*.log tem tudo
        elif tipo == "base_perspectiva":
            pass    # a janela Tk não tem o 'Enviar ao catálogo'
        elif tipo == "mensagem":
            self._mostrar(d["texto"])
        elif tipo == "ocupado" and d.get("faixa") == "corel":
            estado = "disabled" if d["ativo"] else "normal"
            botoes = [self.btn_simular, self.btn_encaixar, self.btn_corel]
            botoes += [b for b in (getattr(self, "btn_ler", None), getattr(self, "btn_agrupar", None),
                                   getattr(self, "btn_adesivo", None), getattr(self, "btn_svg", None))
                       if b is not None]
            for b in botoes:
                b.configure(state=estado)
            for r in getattr(self, "radios_motor", []):
                r.configure(state=estado)
            self._travar_em_breve()
            if not d["ativo"]:
                self._mostrar_cancelar(False)
            if d["ativo"] and not re.match(r"Conferindo o (CorelDRAW|TraceDraw)\.\.\.$", str(d.get("texto") or "")):
                self._barra(0.0)
                self.lbl_prog.configure(text=d.get("texto", ""), fg=COR_SUAVE)
        elif tipo == "motor":
            self._aplicar_motor(d)
        elif tipo == "corel" or tipo == "tamanhos":
            if tipo == "corel":
                if d.get("motor"):
                    self._aplicar_motor(d["motor"])
                self._mostrar_corel(d["estado"])
            ids = [t["id"] for t in d["tamanhos"]]
            manter = self._selecionado in ids or self._selecionado == configuracao.ID_DIGITADO
            self._mostrar_tamanhos(d["tamanhos"], self._selecionado if manter else d["selecionado"])
        elif tipo == "progresso":
            self._barra(d["fracao"])
            self.lbl_prog.configure(text=d["texto"], fg=COR_SUAVE)
            self._mostrar_cancelar(bool(d.get("cancelavel")))
        elif tipo == "resultado":
            self._mostrar_resultado(d)
        elif tipo == "pecas":
            self._mostrar_pecas(d)
        elif tipo == "acabamento":
            texto = d.get("mensagem", "")
            if d.get("linhas"):
                texto += "\n" + "\n".join(d["linhas"])
            self._mostrar_cancelar(False)
            self._barra(1.0 if d.get("ok") else 0.0)       # 100% se deu certo; erro volta ao normal
            self.lbl_acab.configure(text=texto, fg=COR_SUAVE if d.get("ok") else COR_AVISO)
            # o relatório também aparece na área Resultado, como o do ENCAIXAR
            self.lbl_resultado.configure(text=texto, fg=COR_TEXTO if d.get("ok") else COR_AVISO)
        elif tipo == "erro":
            self._barra(0.0)
            self._mostrar_cancelar(False)
            if messagebox:
                messagebox.showerror(d.get("titulo", "Erro"), d.get("mensagem", ""), parent=self)
        elif tipo == "aviso":
            self.lbl_prog.configure(text="⚠ " + d.get("mensagem", ""), fg=COR_AVISO)
        elif tipo == "fechar":
            self.destroy()

    def _aplicar_motor(self, info):
        """O seletor e o aviso 'em breve' das funções que o motor ainda não faz (hoje nenhuma no TraceDraw)."""
        if getattr(self, "var_motor", None) is not None and self.var_motor.get() != info.get("motor"):
            self.var_motor.set(info.get("motor"))
        suporta = info.get("suporta") or {}
        breve = not suporta.get("adesivo", True)
        ck = getattr(self, "ck_adesivo_svg", None)
        if ck is not None:            # 'Transformar em adesivo' precisa do adesivo
            if breve:
                self.var_adesivo_svg.set(False)
            ck.configure(state="disabled" if breve else "normal")
        lbl = getattr(self, "lbl_motor_breve", None)
        if lbl is not None:
            if breve or not suporta.get("catalogo", True):
                lbl.pack(anchor="w", pady=(4, 0), after=self._lin_motor)
            else:
                lbl.pack_forget()
        self._travar_em_breve()

    def _travar_em_breve(self):
        """ADESIVOS e SVG desligados, com o texto motores.EM_BREVE, se o motor ainda não faz."""
        c = getattr(self, "c", None)
        if c is None:                 # janela montada pela metade (testes)
            return
        suporta = c.info_motor()["suporta"]
        for nome, funcao, texto in (("btn_adesivo", "adesivo", "ADESIVOS"), ("btn_svg", "svg", "SVG")):
            b = getattr(self, nome, None)
            if b is None:
                continue
            if suporta.get(funcao, True):
                b.configure(text=texto)
                if not c.ocupado("corel"):
                    b.configure(state="normal")
            else:
                b.configure(text="%s (%s)" % (texto, motores.EM_BREVE), state="disabled")

    def _mostrar_corel(self, e):
        texto, ok = texto_corel(e)
        if ok:
            nome = e.get("nome_documento") or "documento sem nome"
            pagina = configuracao.nome_padrao(*e["pagina"]) + " mm" if e.get("pagina") else "?"
            texto = f"✅ {texto}\n{nome} · página {pagina}"
            cor = COR_OK if e.get("selecionadas") else COR_AVISO
        else:
            texto, cor = "⚠ " + texto, COR_AVISO
        self.lbl_corel.configure(text=texto, fg=cor)
        tem_diag = bool(e.get("diagnostico"))
        if tem_diag and not self._diag_visivel:
            self.btn_diagnostico.pack(anchor="w", pady=(6, 0))
        elif not tem_diag and self._diag_visivel:
            self.btn_diagnostico.pack_forget()
        self._diag_visivel = tem_diag

    def _barra(self, fracao):
        c = self.barra_prog
        c.delete("all")
        largura = max(1, c.winfo_width())
        c.create_rectangle(0, 0, largura * max(0.0, min(1.0, fracao)), 6, fill=COR_DESTAQUE, width=0)

    def _mostrar_resultado(self, d):
        self._mostrar_cancelar(False)
        self._barra(1.0 if d.get("ok") else 0.0)
        cor = COR_OK if d.get("ok") else COR_AVISO
        self.lbl_prog.configure(text=("✅ " if d.get("ok") else "⚠ ") + d.get("mensagem", ""), fg=cor)
        if d.get("cancelado"):
            return
        self.lbl_resultado.configure(text="\n".join(linhas_resultado(d)))
        self._previa = d.get("previa")
        self._desenhar_previa()

    def _desenhar_previa(self):
        c = self.canvas
        c.delete("all")
        if not self._previa:
            return
        largura = max(50, c.winfo_width() - 24)
        altura = max(80, c.winfo_height() - 40)
        n = len(self._previa["chapas"])
        linhas = max(1, -(-n // min(n, 3))) if n else 1
        caixas = servico.layout_previa(self._previa, largura, altura_max_px=altura / linhas - 30)
        cores = tema_janela.CORES_PECAS
        cor_de = {}       # a cor vem da peça: as cópias têm a cor da original
        for ch in self._previa["chapas"]:
            for p in ch["pecas"]:
                cor_de.setdefault(str(p["id"]), len(cor_de))
        for k, cx in enumerate(caixas):
            x0, y0 = 12 + cx["x"], 22 + cx["y"]
            dados_chapa = self._previa["chapas"][k]
            nome = dados_chapa.get("nome") or f"Chapa {cx['numero']}"
            if dados_chapa.get("sobra"):
                nome += " · sobra " + texto_sobra(dados_chapa["sobra"])
            c.create_text(x0, y0 - 4, text=nome, anchor="sw", fill=COR_SUAVE, font=self.fontes["selo"])
            c.create_rectangle(x0, y0, x0 + cx["w"], y0 + cx["h"], fill="#0F2233", width=0)
            m = self._previa["margem"] * cx["escala"]
            if m >= 2:
                c.create_rectangle(x0 + m, y0 + m, x0 + cx["w"] - m, y0 + cx["h"] - m, outline=COR_LINHA, dash=(3, 3))
            contornos = cx.get("contornos") or [None] * len(cx["pecas"])
            for i, (a, b, e, f) in enumerate(cx["pecas"]):
                cor = cores[cor_de.get(str(dados_chapa["pecas"][i]["id"]), i) % len(cores)]
                aneis = contornos[i] if i < len(contornos) else None
                if not aneis:
                    c.create_rectangle(12 + a, 22 + b, 12 + e, 22 + f, fill=cor, width=0)
                    continue
                # contorno real: o Tk não faz furos; desenha os externos e por cima os furos na cor da chapa
                for k, anel in enumerate(aneis):
                    pts = [v for x, y in anel for v in (12 + x, 22 + y)]
                    if len(pts) < 6:
                        continue
                    furo = _eh_furo(anel)
                    c.create_polygon(*pts, fill="#0F2233" if furo else cor, outline="", width=0)
            sb = dados_chapa.get("sobra")
            if sb:      # a sobra retangular, destacada (as medidas vão no título da chapa)
                e = cx["escala"]
                a, b = x0 + sb["x"] * e, y0 + sb["y"] * e
                c.create_rectangle(a, b, a + sb["w"] * e, b + sb["h"] * e, outline=COR_SOBRA, dash=(6, 4), width=2)

    # ------------------------------------------------------------ mensagens
    def _mostrar(self, texto):
        if not self._txt_visivel:
            self.txt.pack(fill="x", pady=(6, 0))
            self._txt_visivel = True
        self.txt.configure(state="normal")
        self.txt.insert("end", str(texto).rstrip() + "\n")
        self.txt.see("end")
        self.txt.configure(state="disabled")


# ---------------------------------------------------------------- abrir

def abrir_web():
    """Janela no visual novo (app_web.py, pywebview). Levanta exceção se não der."""
    import app_web
    app_web.iniciar()


def abrir_tk():
    """Janela Tkinter: a reserva."""
    if tk is None:
        print("O Tkinter não está instalado neste Python.")
        sys.exit(1)
    JanelaTk().mainloop()


def main(argv=None, abrir_web=abrir_web, abrir_tk=abrir_tk, sem_web=None):
    """Abre a janela: a web (pywebview) ou, se ela faltar ou falhar, a Tkinter.
    Devolve 'web' ou 'tk'."""
    argv = sys.argv[1:] if argv is None else argv
    ARGV[:] = list(argv)
    sem_web = sem_web or tema_janela.motivo_sem_web
    reg.instalar_ganchos("programa")
    os.chdir(PASTA)
    if "--tk" not in argv:
        problema = sem_web()
        if problema is None:
            try:
                abrir_web()
                return "web"
            except Exception as e:
                problema = (f"a janela web não abriu ({type(e).__name__}: {e})", traceback.format_exc())
        # Sem o pywebview (ainda não instalado) é um caminho normal: sem log de erro
        if not problema[0].startswith("o pywebview não está instalado"):
            reg.gravar_log("janela", "Janela web indisponível: " + problema[0],
                           "O PathDraw abriu a janela Tkinter (reserva).\n\n" + problema[1])
    abrir_tk()
    return "tk"


if __name__ == "__main__":
    main()
