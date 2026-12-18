"""Conferência rápida do conteúdo de um PNG (Python puro, sem bibliotecas): tem pixel visível? tem pixel de cor
diferente do fundo (a cor da base)? Serve ao ADESIVO: o bitmap da pilha tem de mostrar o que está por cima da base
(letras, desenhos); se saiu só com a cor da base, ou vazio, a montagem não pode seguir.

Rápido: as linhas com filtro None/Sub/Up (quase todas) são desfeitas com inteiros grandes (soma byte a byte sem
vai-um, em C), Avg/Paeth byte a byte; para na primeira linha que já responde às duas perguntas. Só PNG de 8 bits RGB
ou RGBA, sem entrelaçamento (o que o TraceDraw grava)."""
from __future__ import annotations

import struct
import zlib
from typing import Dict, Optional, Sequence

ASSINATURA = b"\x89PNG\r\n\x1a\n"
ALFA_VISIVEL = 128        # pixel visível: alfa >= isto
TOLERANCIA_COR = 48       # diferente do fundo: algum canal a mais que isto


class PngInvalido(ValueError):
    pass


def _ler(dados: bytes):
    if dados[:8] != ASSINATURA:
        raise PngInvalido("o arquivo não é PNG")
    pos, partes, cab = 8, [], None
    while pos + 8 <= len(dados):
        n, nome = struct.unpack(">I4s", dados[pos:pos + 8])
        corpo = dados[pos + 8:pos + 8 + n]
        if nome == b"IHDR":
            cab = struct.unpack(">IIBBBBB", corpo[:13])
        elif nome == b"IDAT":
            partes.append(corpo)
        elif nome == b"IEND":
            break
        pos += 12 + n
    if cab is None or not partes:
        raise PngInvalido("PNG sem cabeçalho ou sem dados")
    w, h, bits, tipo, _comp, _filt, entrelacado = cab
    if bits != 8 or tipo not in (2, 6) or entrelacado:
        raise PngInvalido("PNG em formato não conferido (%d bits, tipo %d, entrelaçado %d)" % (bits, tipo, entrelacado))
    try:
        cru = zlib.decompress(b"".join(partes))
    except zlib.error as e:
        raise PngInvalido("PNG corrompido (%s)" % e)
    bpp = 4 if tipo == 6 else 3
    if len(cru) < h * (1 + w * bpp):
        raise PngInvalido("PNG incompleto")
    return w, h, bpp, cru


def _tabela(cond) -> bytes:
    return bytes(1 if cond(v) else 0 for v in range(256))


def conferir(dados: bytes, fundo: Optional[Sequence[int]] = (255, 255, 255),
             tol: int = TOLERANCIA_COR) -> Dict[str, object]:
    """{'w', 'h', 'visivel' (algum pixel com alfa >= 128), 'diferente' (algum pixel visível com cor diferente de
    `fundo` a mais de `tol` num canal; sem `fundo`: diferente do branco), 'linhas' (quantas foram lidas)}.
    PngInvalido se não der para ler."""
    w, h, bpp, cru = _ler(dados)
    n = w * bpp
    alvo = tuple(int(c) for c in (fundo if fundo is not None else (255, 255, 255)))
    t_dif = [_tabela(lambda v, c=c: abs(v - c) > tol) for c in alvo]
    t_vis = _tabela(lambda v: v >= ALFA_VISIVEL)
    m7 = int.from_bytes(b"\x7f" * n, "big")
    m8 = int.from_bytes(b"\x80" * n, "big")
    passos = []
    s = bpp * 8
    while s < n * 8:
        passos.append(s)
        s *= 2
    anterior = bytes(n)
    ant_int = 0
    visivel = diferente = False
    lidas = 0
    passo = 1 + n
    for y in range(h):
        filtro = cru[y * passo]
        linha = cru[y * passo + 1:(y + 1) * passo]
        if filtro == 0:
            atual = linha
            at_int = None
        elif filtro in (1, 2):
            x = int.from_bytes(linha, "big")
            if filtro == 2:
                x = ((x & m7) + (ant_int & m7)) ^ ((x ^ ant_int) & m8)
            else:
                for s in passos:
                    y_ = x >> s
                    x = ((x & m7) + (y_ & m7)) ^ ((x ^ y_) & m8)
            at_int = x
            atual = x.to_bytes(n, "big")
        elif filtro in (3, 4):
            out = bytearray(linha)
            up = anterior
            if filtro == 3:
                for i in range(n):
                    a = out[i - bpp] if i >= bpp else 0
                    out[i] = (out[i] + ((a + up[i]) >> 1)) & 255
            else:
                for i in range(n):
                    if i >= bpp:
                        a, c = out[i - bpp], up[i - bpp]
                    else:
                        a = c = 0
                    b = up[i]
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    out[i] = (out[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
            atual = bytes(out)
            at_int = None
        else:
            raise PngInvalido("PNG com filtro desconhecido (%d)" % filtro)
        lidas += 1
        vis = int.from_bytes(atual[3::4].translate(t_vis), "big") if bpp == 4 else (1 << (8 * w)) - 1
        if vis:
            visivel = True
            dif = 0
            for c in range(3):
                dif |= int.from_bytes(atual[c::bpp].translate(t_dif[c]), "big")
            if dif & vis:
                diferente = True
                break
        anterior = atual
        ant_int = at_int if at_int is not None else int.from_bytes(atual, "big")
    return {"w": w, "h": h, "visivel": visivel, "diferente": diferente, "linhas": lidas}


def caixa_visivel(dados: bytes, fundo: Optional[Sequence[int]] = None, alfa_min: int = 32,
                  tol: int = 24) -> Optional[tuple]:
    """A caixa (x0, y0, x1, y1) em pixels (x1/y1 exclusivos, y para BAIXO como na imagem) dos pixels com alfa >=
    `alfa_min` e, se `fundo` (r, g, b) foi dado, de cor diferente dele a mais de `tol` num canal (o TraceDraw grava
    o quadro sem fundo como branco opaco); None se não há nenhum. Lê tudo, então serve para PNG pequenos (a medição
    de símbolos, até ~1500 px)."""
    w, h, bpp, cru = _ler(dados)
    n = w * bpp
    passo = 1 + n
    anterior = bytearray(n)
    x0, y0, x1, y1 = w, h, -1, -1
    baixos = int.from_bytes(b"\x7f" * n, "little")
    altos = int.from_bytes(b"\x80" * n, "little")
    todos = int.from_bytes(b"\xff" * n, "little")

    def soma(a: int, b: int) -> int:
        # soma byte a byte (módulo 256) de dois inteiros que carregam a linha inteira: muito mais rápido que um
        # laço por byte (a medição de símbolos lê dezenas de PNG de ~1500 px e levava ~19 s)
        return (((a & baixos) + (b & baixos)) ^ ((a ^ b) & altos)) & todos

    fundo_linha = (bytes(tuple(int(fundo[c]) for c in range(3)) + ((255,) if bpp == 4 else ())) * w
                   if fundo is not None else None)

    def visivel(p: bytes) -> bool:
        if bpp == 4 and p[3] < alfa_min:
            return False
        return fundo is None or any(abs(p[c] - int(fundo[c])) > tol for c in range(3))

    for y in range(h):
        filtro = cru[y * passo]
        bruto = cru[y * passo + 1:(y + 1) * passo]
        if filtro == 0:
            out = bytes(bruto)
        elif filtro == 2:
            out = soma(int.from_bytes(bruto, "little"), int.from_bytes(anterior, "little")).to_bytes(n, "little")
        elif filtro == 1:
            v, s = int.from_bytes(bruto, "little"), bpp
            while s < n:                      # soma de prefixos com passo bpp: v[i] += v[i-s], s dobrando
                v = soma(v, (v << (8 * s)) & todos)
                s *= 2
            out = v.to_bytes(n, "little")
        elif filtro in (3, 4):
            o = bytearray(bruto)
            for i in range(n):
                a = o[i - bpp] if i >= bpp else 0
                b = anterior[i]
                if filtro == 3:
                    o[i] = (o[i] + ((a + b) >> 1)) & 255
                else:
                    c = anterior[i - bpp] if i >= bpp else 0
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    o[i] = (o[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
            out = bytes(o)
        else:
            raise PngInvalido("PNG com filtro desconhecido (%d)" % filtro)
        anterior = out
        # primeiro e último pixel visíveis da linha: varre de cada ponta até achar (só a margem é percorrida)
        esq = 0
        while esq < w:
            if fundo_linha is not None:                      # pula de 32 em 32 pixels o que é igual ao fundo
                while esq + 32 <= w and out[esq * bpp:(esq + 32) * bpp] == fundo_linha[:32 * bpp]:
                    esq += 32
            if esq >= w or visivel(out[esq * bpp:(esq + 1) * bpp]):
                break
            esq += 1
        if esq >= w:
            continue
        dir_ = w - 1
        while dir_ > esq:
            if fundo_linha is not None:
                while dir_ - 31 > esq and out[(dir_ - 31) * bpp:(dir_ + 1) * bpp] == fundo_linha[:32 * bpp]:
                    dir_ -= 32
            if dir_ <= esq or visivel(out[dir_ * bpp:(dir_ + 1) * bpp]):
                break
            dir_ -= 1
        x0, x1 = min(x0, esq), max(x1, dir_ + 1)
        y0, y1 = min(y0, y), y + 1
    return (x0, y0, x1, y1) if x1 > 0 else None


def hex_para_rgb(texto: str) -> Optional[tuple]:
    t = (texto or "").strip().lstrip("#")
    if len(t) != 6:
        return None
    try:
        return tuple(int(t[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return None
