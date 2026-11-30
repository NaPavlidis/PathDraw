"""Visual do PathDraw (janela web e janela Tkinter de reserva).

- TEMA: a paleta (tema escuro); as mesmas cores do ui_web/tema.css.
- familias_fontes(): as fontes do Windows (Segoe UI Variable / Segoe UI / Cascadia Mono).
- aplicar_icone() / aplicar_icone_hwnd(): o ícone do PathDraw na janela (Tk ou pywebview).
- pintar_barra_titulo(): a barra de título nativa do Windows (DWM) nas cores do TEMA, para o
  cabeçalho continuar a barra de título, sem corte.
- icone_data_uri(): o ícone para o <img> do cabeçalho da tela web.

Nada aqui importa o tkinter no topo do arquivo (os testes rodam sem ele), e tudo o que mexe no
sistema fica dentro de try/except: se não der, a janela só fica com o visual padrão.
"""
import os
import sys

NOME_APP = "PathDraw"
PASTA_ICONES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "icones")
ICONE = "pathdraw"              # assets/icones/pathdraw.ico, .png (256 px) e .svg

# ------------------------------------------------------------------------------ paleta
TEMA = {
    'fundo':          '#101418',  # surface: fundo da janela
    'barra':          '#101418',  # = fundo: cabeçalho e barra de título, sem barra separada
    'superficie':     '#181C20',  # surface-container-low
    'campo':          '#0A0F13',  # surface-container-lowest: campos e áreas de texto
    'container':      '#1C2024',  # surface-container
    'elevado':        '#262A2F',  # surface-container-high: botões secundários
    'elevado_hover':  '#31353A',  # surface-container-highest: hover dos botões secundários
    'divisor':        '#3F4850',  # outline-variant
    'destaque':       '#93CCFF',  # primary: ação principal e títulos
    'sobre_destaque': '#003351',  # on-primary
    'marca':          '#3198DC',  # primary-container: hover da ação principal
    'sobre_marca':    '#001524',  # on-primary-container
    'sucesso':        '#34D399',
    'aviso':          '#FBBF24',
    'erro':           '#FFB4AB',
    'texto':          '#DFE3E8',  # on-surface
    'texto_suave':    '#BFC7D2',  # on-surface-variant
    'texto_apagado':  '#89929B',  # outline
}


def cor_media(cor_a, cor_b):
    """Meio-termo de duas cores '#RRGGBB' (média de cada canal, arredondada para baixo)."""
    canais = []
    for cor in (cor_a, cor_b):
        texto = cor.strip().lstrip("#")
        canais.append([int(texto[i:i + 2], 16) for i in (0, 2, 4)])
    return "#" + "".join(f"{(a + b) // 2:02X}" for a, b in zip(*canais))


def misturar(cor_a, cor_b, t):
    """Cor entre cor_a (t=0) e cor_b (t=1), em '#RRGGBB'."""
    t = max(0.0, min(1.0, float(t)))
    a = [int(cor_a.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    b = [int(cor_b.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(a, b))


# cartões: o meio-termo entre a 'superficie' e o fundo (é o --surface-opaca do tema.css, #14181C)
TEMA['superficie_opaca'] = cor_media(TEMA['superficie'], TEMA['barra'])

# Cores das peças na pré-visualização (as mesmas do app.js)
CORES_PECAS = ("#93CCFF", "#34D399", "#FFB875", "#ABCAE9", "#C9B6FF", "#FDE68A")

_TITULOS = ("Segoe UI Variable Display", "Segoe UI Semibold", "Segoe UI", "Helvetica")
_CORPO = ("Segoe UI Variable Text", "Segoe UI", "Helvetica")
_MONO = ("Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Courier")


def eh_windows():
    return sys.platform == "win32"


def familias_fontes(janela=None):
    """(títulos, corpo, mono): as primeiras instaladas de cada lista."""
    padrao = ("Segoe UI", "Segoe UI", "Consolas") if eh_windows() else ("Helvetica", "Helvetica", "Courier")
    if janela is None:
        return padrao
    try:
        from tkinter import font as tkfont
        instaladas = {f.lower() for f in tkfont.families(janela)}
    except Exception:
        return padrao
    return tuple(next((f for f in lista if f.lower() in instaladas), reserva)
                 for lista, reserva in zip((_TITULOS, _CORPO, _MONO), padrao))


# ------------------------------------------------------------------------------ barra de título
def hex_para_colorref(cor):
    """'#RRGGBB' (ou '#RGB') para o COLORREF do Windows, 0x00BBGGRR. ValueError se não for uma cor."""
    if not isinstance(cor, str):
        raise ValueError(f"cor inválida: {cor!r}")
    texto = cor.strip().lstrip("#")
    if len(texto) == 3:
        texto = "".join(c * 2 for c in texto)
    if len(texto) != 6 or any(c not in "0123456789abcdefABCDEF" for c in texto):
        raise ValueError(f"cor inválida: {cor!r}")
    r, g, b = int(texto[0:2], 16), int(texto[2:4], 16), int(texto[4:6], 16)
    return (b << 16) | (g << 8) | r


DWMWA_USE_IMMERSIVE_DARK_MODE = 20          # Windows 10 20H1 em diante e Windows 11
DWMWA_USE_IMMERSIVE_DARK_MODE_ANTIGO = 19   # Windows 10 antes do 20H1
DWMWA_BORDER_COLOR = 34                     # 34, 35 e 36: Windows 11
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36


def _hwnd_tk(janela):
    import ctypes
    janela.update_idletasks()
    interno = janela.winfo_id()
    return ctypes.windll.user32.GetParent(interno) or interno


def pintar_barra_titulo_hwnd(hwnd, fundo=None, texto=None, borda=None, escuro=True):
    """Barra de título no modo escuro e com as cores do TEMA (cores só no Windows 11).
    Fora do Windows, sem HWND ou com erro, não faz nada. Devolve os atributos aplicados."""
    if not eh_windows() or not hwnd:
        return []
    fundo = TEMA['barra'] if fundo is None else fundo
    texto = TEMA['texto'] if texto is None else texto
    borda = TEMA['fundo'] if borda is None else borda
    aplicados = []
    try:
        import ctypes
        from ctypes import wintypes
        dwm = ctypes.windll.dwmapi

        def definir(atributo, valor):
            dado = ctypes.c_uint32(valor)
            try:
                return dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), ctypes.c_uint32(atributo),
                                                 ctypes.byref(dado), ctypes.sizeof(dado)) == 0
            except Exception:
                return False

        if escuro:
            if definir(DWMWA_USE_IMMERSIVE_DARK_MODE, 1):
                aplicados.append(DWMWA_USE_IMMERSIVE_DARK_MODE)
            elif definir(DWMWA_USE_IMMERSIVE_DARK_MODE_ANTIGO, 1):
                aplicados.append(DWMWA_USE_IMMERSIVE_DARK_MODE_ANTIGO)
        for atributo, cor in ((DWMWA_CAPTION_COLOR, fundo), (DWMWA_TEXT_COLOR, texto), (DWMWA_BORDER_COLOR, borda)):
            if cor and definir(atributo, hex_para_colorref(cor)):
                aplicados.append(atributo)
    except Exception:
        return aplicados
    return aplicados


def pintar_barra_titulo(janela):
    if not eh_windows():
        return []
    try:
        return pintar_barra_titulo_hwnd(_hwnd_tk(janela))
    except Exception:
        return []


# ------------------------------------------------------------------------------ ícone
def caminhos_icone():
    """(caminho do .ico, caminho do .png) do ícone do PathDraw."""
    base = os.path.join(PASTA_ICONES, ICONE)
    return base + ".ico", base + ".png"


def aplicar_icone(janela, padrao=True):
    """Ícone na janela Tk: o .ico (iconbitmap) ou, se não der, o .png (iconphoto).
    Devolve 'ico', 'png' ou ''."""
    ico, png = caminhos_icone()
    if eh_windows() and os.path.isfile(ico):
        try:
            janela.iconbitmap(default=ico) if padrao else janela.iconbitmap(ico)
            return "ico"
        except Exception:
            pass
    if os.path.isfile(png):
        try:
            import tkinter
            imagem = tkinter.PhotoImage(master=janela, file=png)
            fator = -(-imagem.width() // 64)
            if fator > 1:
                imagem = imagem.subsample(fator, fator)
            janela.iconphoto(padrao, imagem)
            janela._icone_pathdraw = imagem       # guarda a referência (senão o Tk apaga a imagem)
            return "png"
        except Exception:
            pass
    return ""


def imagem_cabecalho(janela, altura=28):
    """PhotoImage do ícone reduzido para o cabeçalho da janela Tk, ou None."""
    _, png = caminhos_icone()
    try:
        import tkinter
        imagem = tkinter.PhotoImage(master=janela, file=png)
        fator = -(-imagem.height() // altura)
        return imagem.subsample(fator, fator) if fator > 1 else imagem
    except Exception:
        return None


WM_SETICON = 0x0080
ICON_SMALL, ICON_BIG = 0, 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010


def aplicar_icone_hwnd(hwnd):
    """Põe o .ico na janela pelo HWND (janela do pywebview). Só no Windows; nunca levanta erro."""
    if not eh_windows() or not hwnd:
        return False
    ico, _ = caminhos_icone()
    if not os.path.isfile(ico):
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.LoadImageW.restype = ctypes.c_void_p
        user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        aplicou = False
        for tipo, tamanho in ((ICON_SMALL, 16), (ICON_BIG, 32)):
            icone = user32.LoadImageW(None, ico, IMAGE_ICON, tamanho, tamanho, LR_LOADFROMFILE)
            if icone:
                user32.SendMessageW(ctypes.c_void_p(hwnd), WM_SETICON, ctypes.c_void_p(tipo), ctypes.c_void_p(icone))
                aplicou = True
        return aplicou
    except Exception:
        return False


def hwnd_pywebview(janela):
    """HWND da janela do pywebview no Windows (Form do WinForms), ou 0."""
    try:
        return int(janela.native.Handle.ToInt64())
    except Exception:
        pass
    try:
        import ctypes
        return ctypes.windll.user32.FindWindowW(None, janela.title) or 0
    except Exception:
        return 0


def preparar_hwnd(hwnd):
    """Ícone + barra de título pelo HWND (janela do pywebview). Nunca levanta erro."""
    resultado = {"icone": False, "barra": []}
    try:
        resultado["icone"] = aplicar_icone_hwnd(hwnd)
    except Exception:
        pass
    try:
        resultado["barra"] = pintar_barra_titulo_hwnd(hwnd)
    except Exception:
        pass
    return resultado


def preparar_janela(janela):
    """Ícone + barra de título da janela Tk. Nunca levanta erro."""
    resultado = {"icone": "", "barra": []}
    try:
        resultado["icone"] = aplicar_icone(janela)
    except Exception:
        pass
    try:
        resultado["barra"] = pintar_barra_titulo(janela)
    except Exception:
        pass
    return resultado


def degrade_tk(canvas, largura, fundo=None, meio=None):
    """A linha de 1 px sob o cabeçalho da janela Tk (some nas pontas)."""
    fundo = fundo or TEMA['fundo']
    meio = meio or TEMA['elevado']
    canvas.delete("all")
    passos = 48
    for i in range(passos):
        t = abs((i + 0.5) / passos - 0.5) * 2
        canvas.create_rectangle(largura * i / passos, 0, largura * (i + 1) / passos + 1, 1,
                                fill=misturar(fundo, meio, t), width=0)


# ------------------------------------------------------------------------------ fundo translúcido (Windows 11)
# Fundo da janela do app com o efeito do sistema (Acrylic: o que está atrás da janela, desfocado
# e escurecido), visto através do fundo da página com alfa alto (0.85, classe "translucido"): a
# cor continua quase a mesma e a legibilidade não muda (os cartões são opacos).
# Como é feito: DwmSetWindowAttribute(DWMWA_SYSTEMBACKDROP_TYPE=38, Acrylic=3) e
# DwmExtendFrameIntoClientArea(-1) no HWND; no WinForms do pywebview, o Form com fundo preto (o DWM
# troca o preto da área estendida pelo efeito) e o WebView2 com DefaultBackgroundColor transparente.
# NÃO usa o transparent=True do pywebview (recorte por cor, sem desfoque, cliques passando).
# Só no Windows 11 22H2 (build 22621) ou mais novo e com "Efeitos de transparência" ligado; senão,
# ou se qualquer passo falhar, tudo volta como estava. Para desligar à mão: PD_SEM_TRANSPARENCIA=1.
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMSBT_NENHUM = 1
DWMSBT_MICA = 2
DWMSBT_ACRILICO = 3
FUNDO_SISTEMA = DWMSBT_ACRILICO
BUILD_MINIMO_FUNDO = 22621


def build_windows():
    try:
        return int(sys.getwindowsversion().build)
    except Exception:
        return 0


def transparencia_ligada():
    """'Efeitos de transparência' do Windows (Personalização > Cores). Sem conseguir ler: True."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as chave:
            valor, _ = winreg.QueryValueEx(chave, "EnableTransparency")
        return bool(valor)
    except Exception:
        return True


class _DwmReal:
    """As duas chamadas do DWM usadas no fundo translúcido (ctypes)."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self._c, self._w, self._dwm = ctypes, wintypes, ctypes.windll.dwmapi

        class MARGINS(ctypes.Structure):
            _fields_ = [("esquerda", ctypes.c_int), ("direita", ctypes.c_int), ("cima", ctypes.c_int), ("baixo", ctypes.c_int)]
        self._margens = MARGINS

    def estender(self, hwnd, margem):
        m = self._margens(margem, margem, margem, margem)
        return self._dwm.DwmExtendFrameIntoClientArea(self._w.HWND(hwnd), self._c.byref(m)) == 0

    def atributo(self, hwnd, atributo, valor):
        dado = self._c.c_uint32(valor)
        return self._dwm.DwmSetWindowAttribute(self._w.HWND(hwnd), self._c.c_uint32(atributo),
                                               self._c.byref(dado), self._c.sizeof(dado)) == 0


def _dotnet_cores():
    """(Action, Color) do .NET (pythonnet, já carregado pelo pywebview), ou None."""
    try:
        import clr  # noqa: F401
        from System import Action
        from System.Drawing import Color
        return Action, Color
    except Exception:
        return None


def _achar_webview2(controle, nivel=0):
    """O controle WebView2 dentro do Form (procura nos filhos, até 4 níveis)."""
    try:
        filhos = list(controle.Controls)
    except Exception:
        return None
    for filho in filhos:
        try:
            if filho.GetType().Name == "WebView2":
                return filho
        except Exception:
            continue
    if nivel < 4:
        for filho in filhos:
            achado = _achar_webview2(filho, nivel + 1)
            if achado is not None:
                return achado
    return None


def fundo_translucido_pywebview(janela, hwnd=None, dwm=None, dotnet=None, build=None, transparencia=None,
                                ambiente=None, windows=None):
    """Liga o fundo translúcido (Acrylic) na janela do pywebview. Devolve {'ok': bool, 'motivo': str}.
    Com ok=False nada mudou (ou foi desfeito): a página fica com a cor sólida."""
    ambiente = os.environ if ambiente is None else ambiente
    if ambiente.get("PD_SEM_TRANSPARENCIA"):
        return {"ok": False, "motivo": "desligado pela variável PD_SEM_TRANSPARENCIA"}
    if not (eh_windows() if windows is None else windows):
        return {"ok": False, "motivo": "só no Windows"}
    build = build_windows() if build is None else build
    if build < BUILD_MINIMO_FUNDO:
        return {"ok": False, "motivo": f"precisa do Windows 11 22H2 ou mais novo (build {build})"}
    if not (transparencia_ligada() if transparencia is None else transparencia):
        return {"ok": False, "motivo": "'Efeitos de transparência' desligado no Windows"}
    form = getattr(janela, "native", None)
    webview2 = _achar_webview2(form) if form is not None else None
    net = dotnet or _dotnet_cores()
    if form is None or webview2 is None or net is None:
        return {"ok": False, "motivo": "janela sem WinForms/WebView2 acessível"}
    Action, Color = net
    hwnd = hwnd if hwnd is not None else hwnd_pywebview(janela)
    if not hwnd:
        return {"ok": False, "motivo": "sem o HWND da janela"}
    try:
        dwm = dwm or _DwmReal()
        if not dwm.atributo(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, FUNDO_SISTEMA):
            return {"ok": False, "motivo": "o Windows recusou o efeito de fundo"}
        if not dwm.estender(hwnd, -1):
            dwm.atributo(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, DWMSBT_NENHUM)
            return {"ok": False, "motivo": "o Windows recusou estender o fundo"}
    except Exception as e:
        return {"ok": False, "motivo": f"DWM: {e}"}

    erro = []
    antes = {}

    def no_form():
        try:
            antes["form"] = form.BackColor
            antes["web"] = webview2.DefaultBackgroundColor
            form.BackColor = Color.Black                          # o DWM mostra o efeito no preto
            webview2.DefaultBackgroundColor = Color.Transparent   # a página deixa ver o fundo
        except Exception as e:
            erro.append(e)
            try:                                                  # desfaz o que deu
                if "form" in antes:
                    form.BackColor = antes["form"]
                if "web" in antes:
                    webview2.DefaultBackgroundColor = antes["web"]
            except Exception:
                pass

    try:
        form.Invoke(Action(no_form))                              # na thread da janela
    except Exception as e:
        erro.append(e)
    if erro:
        try:
            dwm.estender(hwnd, 0)
            dwm.atributo(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, DWMSBT_NENHUM)
        except Exception:
            pass
        return {"ok": False, "motivo": f"WebView2: {erro[0]}"}
    return {"ok": True, "motivo": "Acrylic"}


# ------------------------------------------------------------------------------ janela web disponível?
_CHAVE_WEBVIEW2 = r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
_CHAVE_WEBVIEW2_32 = r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def webview2_instalado(winreg=None):
    """True se o runtime do WebView2 está instalado (Windows). Fora do Windows (ou sem o winreg),
    True: quem decide é o pywebview."""
    if winreg is None:
        if sys.platform != "win32":
            return True
        try:
            import winreg
        except ImportError:
            return True
    for raiz, chave in ((winreg.HKEY_LOCAL_MACHINE, _CHAVE_WEBVIEW2_32), (winreg.HKEY_LOCAL_MACHINE, _CHAVE_WEBVIEW2),
                        (winreg.HKEY_CURRENT_USER, _CHAVE_WEBVIEW2)):
        try:
            with winreg.OpenKey(raiz, chave) as k:
                versao, _ = winreg.QueryValueEx(k, "pv")
            if versao and str(versao) != "0.0.0.0":
                return True
        except OSError:
            continue
    return False


def motivo_sem_web(importar=None, webview2=None):
    """None se a janela web pode ser tentada; senão, (motivo, detalhes) para o log."""
    import traceback
    importar = importar or __import__
    try:
        importar("webview")
    except Exception as e:
        return (f"o pywebview não está instalado ou não carregou ({type(e).__name__}: {e})", traceback.format_exc())
    if not (webview2 or webview2_instalado)():
        return ("o WebView2 (motor do Edge usado pela janela) não está instalado neste Windows",
                "Instale o 'Microsoft Edge WebView2 Runtime' (gratuito, da Microsoft).")
    return None


_CACHE_ICONE = {}


def icone_data_uri():
    """O ícone (SVG; se faltar, o PNG) como data URI para o cabeçalho da tela web. '' se não houver."""
    if "uri" in _CACHE_ICONE:
        return _CACHE_ICONE["uri"]
    import base64
    uri = ""
    for nome, tipo in ((ICONE + ".svg", "image/svg+xml"), (ICONE + ".png", "image/png")):
        try:
            with open(os.path.join(PASTA_ICONES, nome), "rb") as f:
                uri = "data:%s;base64,%s" % (tipo, base64.b64encode(f.read()).decode("ascii"))
            break
        except OSError:
            continue
    _CACHE_ICONE["uri"] = uri
    return uri
