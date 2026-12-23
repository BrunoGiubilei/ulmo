"""Leitura e escrita de PNG 8 bits (RGB/RGBA, sem entrelaçamento) só com a stdlib.

O site do IPMet entrega as imagens do radar em PNG; para não depender de
Pillow/numpy, decodificamos e geramos PNG aqui mesmo com zlib + struct.
"""

import struct
import zlib

ASSINATURA = b"\x89PNG\r\n\x1a\n"


def _blocos(dados):
    if dados[:8] != ASSINATURA:
        raise ValueError("não é um PNG")
    pos = 8
    while pos + 8 <= len(dados):
        n, tipo = struct.unpack(">I4s", dados[pos:pos + 8])
        corpo = dados[pos + 8:pos + 8 + n]
        pos += 12 + n
        yield tipo, corpo
        if tipo == b"IEND":
            break


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _desfiltra(tipo, linha, anterior, canais):
    """Desfaz o filtro de uma linha (in-place), conforme a especificação do PNG."""
    if tipo == 0:
        return
    if tipo == 1:  # Sub
        for i in range(canais, len(linha)):
            linha[i] = (linha[i] + linha[i - canais]) & 0xFF
    elif tipo == 2:  # Up
        for i in range(len(linha)):
            linha[i] = (linha[i] + anterior[i]) & 0xFF
    elif tipo == 3:  # Average
        for i in range(len(linha)):
            esq = linha[i - canais] if i >= canais else 0
            linha[i] = (linha[i] + ((esq + anterior[i]) >> 1)) & 0xFF
    elif tipo == 4:  # Paeth
        for i in range(len(linha)):
            esq = linha[i - canais] if i >= canais else 0
            sup = anterior[i]
            sup_esq = anterior[i - canais] if i >= canais else 0
            linha[i] = (linha[i] + _paeth(esq, sup, sup_esq)) & 0xFF
    else:
        raise ValueError(f"filtro PNG desconhecido: {tipo}")


def ler(dados):
    """Decodifica um PNG 8 bits RGB/RGBA sem entrelaçamento.

    Devolve ``(largura, altura, canais, linhas)``, onde ``linhas`` é uma lista
    de ``bytes`` (uma por linha, com ``largura * canais`` bytes cada).
    """
    largura = altura = canais = None
    idat = bytearray()
    for tipo, corpo in _blocos(dados):
        if tipo == b"IHDR":
            largura, altura, prof, tipo_cor, comp, filtro, entrel = struct.unpack(">IIBBBBB", corpo)
            if prof != 8 or comp != 0 or filtro != 0 or entrel != 0:
                raise ValueError("só suportamos PNG 8 bits, sem entrelaçamento")
            if tipo_cor not in (2, 6):
                raise ValueError(f"tipo de cor não suportado: {tipo_cor}")
            canais = 3 if tipo_cor == 2 else 4
        elif tipo == b"IDAT":
            idat += corpo
        elif tipo == b"IEND":
            break
    if largura is None:
        raise ValueError("PNG sem IHDR")

    bruto = zlib.decompress(bytes(idat))
    passo = largura * canais
    linhas = []
    anterior = bytearray(passo)
    pos = 0
    for _ in range(altura):
        tipo = bruto[pos]
        pos += 1
        linha = bytearray(bruto[pos:pos + passo])
        pos += passo
        _desfiltra(tipo, linha, anterior, canais)
        linhas.append(bytes(linha))
        anterior = linha
    return largura, altura, canais, linhas


def _bloco(tipo, corpo):
    return (struct.pack(">I", len(corpo)) + tipo + corpo
            + struct.pack(">I", zlib.crc32(tipo + corpo) & 0xFFFFFFFF))


def escrever(largura, altura, canais, linhas):
    """Monta um PNG 8 bits RGB (3 canais) ou RGBA (4 canais) a partir das linhas."""
    tipo_cor = {3: 2, 4: 6}[canais]
    bruto = b"".join(b"\x00" + bytes(linha) for linha in linhas)
    ihdr = struct.pack(">IIBBBBB", largura, altura, 8, tipo_cor, 0, 0, 0)
    return (ASSINATURA + _bloco(b"IHDR", ihdr)
            + _bloco(b"IDAT", zlib.compress(bruto, 9)) + _bloco(b"IEND", b""))
