#!/usr/bin/env python3
"""Gera os ícones do PWA do Ulmo (gota d'água) sem ferramentas externas."""

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from ulmo import png  # noqa: E402

DESTINO = RAIZ / "web" / "icones"
TAMANHOS = {
    "icone-192.png": (192, 0.0),
    "icone-512.png": (512, 0.0),
    "mascara-512.png": (512, 0.18),   # zona segura do ícone maskable
    "apple-180.png": (180, 0.0),
}
AZUL_TOPO = (31, 111, 178)
AZUL_BASE = (18, 58, 92)


def desenha(tamanho, margem):
    centro_x = tamanho / 2
    centro_y = tamanho * 0.60
    raio = tamanho * 0.24 * (1 - margem)
    ponta = tamanho * (0.16 + margem * 0.6)
    linhas = []
    for y in range(tamanho):
        t = y / (tamanho - 1)
        fundo = tuple(round(a + (b - a) * t) for a, b in zip(AZUL_TOPO, AZUL_BASE))
        linha = bytearray()
        for x in range(tamanho):
            dentro = ((x - centro_x) ** 2 + (y - centro_y) ** 2 <= raio ** 2)
            if not dentro and ponta <= y < centro_y:
                meia = raio * (y - ponta) / (centro_y - ponta)
                dentro = abs(x - centro_x) <= meia
            linha += bytes((255, 255, 255, 255)) if dentro else bytes(fundo + (255,))
        linhas.append(bytes(linha))
    return png.escrever(tamanho, tamanho, 4, linhas)


def main():
    DESTINO.mkdir(parents=True, exist_ok=True)
    for nome, (tamanho, margem) in TAMANHOS.items():
        (DESTINO / nome).write_bytes(desenha(tamanho, margem))
        print("gerado", DESTINO / nome)


if __name__ == "__main__":
    main()
