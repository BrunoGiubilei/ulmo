"""Grade do radar: paleta de cores, georreferenciamento e intensidade.

As imagens do IPMet são coloridas (a legenda oficial é só uma rampa visual,
"Intensidade da Chuva"), então mapeamos cada cor para um nível ordenado e
estimamos a taxa de chuva em mm/h a partir da refletividade aproximada.
"""

import math

from . import config, png

# Rampa do IPMet, da menor para a maior intensidade (ciano -> magenta).
# As cores concretas foram lidas dos quadros reais do radar.
RAMPA = [
    (0x00, 0xFF, 0xFF),
    (0x00, 0xD1, 0xD5),
    (0x00, 0x97, 0x9A),
    (0x00, 0x80, 0x45),
    (0x00, 0xA2, 0x35),
    (0x00, 0xCA, 0x11),
    (0x00, 0xF5, 0x07),
    (0x48, 0xFF, 0x46),
    (0xFF, 0xFF, 0x00),
    (0xFF, 0xDC, 0x00),
    (0xFF, 0xB2, 0x00),
    (0xFF, 0x8A, 0x00),
    (0xFF, 0x49, 0x00),
    (0xE5, 0x00, 0x00),
    (0xFF, 0x00, 0xFF),
]


def _mais_proxima(cor):
    melhor, dist = 0, None
    for i, alvo in enumerate(RAMPA):
        d = sum((a - b) ** 2 for a, b in zip(cor, alvo))
        if dist is None or d < dist:
            melhor, dist = i, d
    return melhor


def niveis(largura, altura, canais, linhas):
    """Converte um quadro RGBA em níveis: 0 = sem chuva, 1..15 = intensidade."""
    cache = {}
    grade = []
    for linha in linhas:
        saida = bytearray(largura)
        for x in range(largura):
            i = x * canais
            if canais == 4 and linha[i + 3] < 128:
                continue
            cor = (linha[i], linha[i + 1], linha[i + 2])
            nivel = cache.get(cor)
            if nivel is None:
                nivel = cache[cor] = _mais_proxima(cor) + 1
            saida[x] = nivel
        grade.append(saida)
    return grade


def carregar_quadro(dados_png):
    """Decodifica um PNG do radar e devolve a grade de níveis."""
    largura, altura, canais, linhas = png.ler(dados_png)
    return niveis(largura, altura, canais, linhas)


def mmh(nivel):
    """Estimativa de chuva (mm/h) a partir do nível, via Z = 200 * R^1.6."""
    if nivel < config.NIVEL_CHUVA:
        return 0.0
    dbz = config.DBZ_BASE + config.DBZ_PASSO * (nivel - 1)
    z = 10 ** (dbz / 10.0)
    return (z / 200.0) ** (1 / 1.6)


def nivel_de_mmh(taxa):
    """Nível de cor mais próximo de uma taxa de chuva prevista."""
    if taxa <= 0:
        return 0
    for nivel in range(config.NIVEL_CHUVA, len(RAMPA) + 1):
        if mmh(nivel) >= taxa:
            return nivel
    return len(RAMPA)


def pixel(lat, lon):
    """Coordenada (coluna, linha) do ponto na grade, com a linha 0 no norte."""
    oeste, sul, leste, norte = config.EXT
    col = (lon - oeste) / (leste - oeste) * config.LARGURA
    lin = (norte - lat) / (norte - sul) * config.ALTURA
    return col, lin


def latlon(col, lin):
    oeste, sul, leste, norte = config.EXT
    return (norte - lin / config.ALTURA * (norte - sul),
            oeste + col / config.LARGURA * (leste - oeste))


def dentro(lat, lon):
    oeste, sul, leste, norte = config.EXT
    return oeste <= lon <= leste and sul <= lat <= norte


def distancia_km(lat1, lon1, lat2, lon2):
    """Distância em km (fórmula de haversine)."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def amostra(grade, lat, lon):
    """Valor interpolado (bilinear) da grade no ponto; None fora da extensão."""
    if not dentro(lat, lon):
        return None
    col, lin = pixel(lat, lon)
    col = min(max(col, 0.0), config.LARGURA - 1.0)
    lin = min(max(lin, 0.0), config.ALTURA - 1.0)
    c0, l0 = int(col), int(lin)
    c1, l1 = min(c0 + 1, config.LARGURA - 1), min(l0 + 1, config.ALTURA - 1)
    fc, fl = col - c0, lin - l0
    v = (grade[l0][c0] * (1 - fc) * (1 - fl) + grade[l0][c1] * fc * (1 - fl)
         + grade[l1][c0] * (1 - fc) * fl + grade[l1][c1] * fc * fl)
    return v


def _lum(cor):
    return 0.2126 * cor[0] + 0.7152 * cor[1] + 0.0722 * cor[2]


# Valores impressos na legenda oficial do acumulado (escala_acum.png).
VALORES_ACUM = [1, 2, 4, 6, 8, 13, 16, 20, 30, 40, 50, 60, 80]


def _pixels(linha, largura, canais):
    for x in range(largura):
        i = x * canais
        if canais == 4 and linha[i + 3] < 128:
            continue
        yield x, (linha[i], linha[i + 1], linha[i + 2])


def ancoras_acumuladas(legenda_png):
    """Lê a legenda oficial do acumulado e devolve [(cor, mm)].

    A barra de cores é a linha mais colorida; os números abaixo dela são
    detectados como colunas escuras agrupadas (1, 2, 4, ..., 80 mm).
    """
    largura, altura, canais, linhas = png.ler(legenda_png)

    def colorida(y):
        return sum(1 for _, cor in _pixels(linhas[y], largura, canais)
                   if max(cor) - min(cor) > 60)

    y_barra = max(range(altura), key=colorida)
    barra = {x: cor for x, cor in _pixels(linhas[y_barra], largura, canais)
             if max(cor) - min(cor) > 60}

    # faixas de texto abaixo da barra, até achar a que tem 13 grupos
    centros = None
    y = y_barra + 1
    while y < altura and centros is None:
        if not any(_lum(cor) < 170 for _, cor in _pixels(linhas[y], largura, canais)):
            y += 1
            continue
        inicio = y
        while y < altura and any(_lum(cor) < 170
                                 for _, cor in _pixels(linhas[y], largura, canais)):
            y += 1
        colunas = sorted({x for yy in range(inicio, y)
                          for x, cor in _pixels(linhas[yy], largura, canais)
                          if _lum(cor) < 170})
        grupos = []
        for x in colunas:
            if grupos and x - grupos[-1][-1] <= 4:
                grupos[-1].append(x)
            else:
                grupos.append([x])
        if len(grupos) == len(VALORES_ACUM):
            centros = [sum(g) / len(g) for g in grupos]

    if centros is None:  # legenda mudou: distribui os valores por igual
        xs = sorted(barra)
        centros = [xs[0] + (xs[-1] - xs[0]) * k / (len(VALORES_ACUM) - 1)
                   for k in range(len(VALORES_ACUM))]
    return [(barra[min(barra, key=lambda x: abs(x - c))], v)
            for c, v in zip(centros, VALORES_ACUM)]


def mm_acumulado(cor, ancoras):
    """Valor em mm aproximado de uma cor do produto acumulado."""
    return min(ancoras, key=lambda a: sum((p - q) ** 2 for p, q in zip(cor, a[0])))[1]


def grade_acumulada(dados_png, ancoras):
    """Converte a imagem do acumulado em uma grade de mm (0 onde não chove)."""
    largura, altura, canais, linhas = png.ler(dados_png)
    cache = {}
    grade = []
    for linha in linhas:
        saida = []
        for x in range(largura):
            i = x * canais
            if canais == 4 and linha[i + 3] < 128:
                saida.append(0.0)
                continue
            cor = (linha[i], linha[i + 1], linha[i + 2])
            valor = cache.get(cor)
            if valor is None:
                valor = cache[cor] = float(mm_acumulado(cor, ancoras))
            saida.append(valor)
        grade.append(saida)
    return grade


def calibrar(acumulada, integrada):
    """Fator multiplicativo que aproxima a taxa estimada do acumulado oficial.

    Compara o acumulado de 1 h (mm) com a média das taxas (mm/h) no mesmo
    período, nos pixels em que ambos indicam chuva. Devolve (fator, n_pixels).
    """
    razoes = [a / i for linha_a, linha_i in zip(acumulada, integrada)
              for a, i in zip(linha_a, linha_i) if a >= 1 and i >= 0.2]
    if len(razoes) < 200:
        return 1.0, len(razoes)
    razoes.sort()
    return min(max(razoes[len(razoes) // 2], 0.3), 3.0), len(razoes)


def temperatura_ir(cor):
    """Temperatura aproximada (ºC) do topo de nuvem no satélite IR.

    A legenda oficial vai de branco (-60 ºC) a preto (+60 ºC).
    """
    return round(60 - 120 * _lum(cor) / 255)


def amostra_cor(dados_png, lat, lon):
    """Cor (RGB) do PNG na posição geográfica indicada."""
    if not dentro(lat, lon):
        return None
    largura, altura, canais, linhas = png.ler(dados_png)
    col, lin = pixel(lat, lon)
    x = min(max(int(col), 0), largura - 1)
    y = min(max(int(lin), 0), altura - 1)
    i = x * canais
    return (linhas[y][i], linhas[y][i + 1], linhas[y][i + 2])


def desenhar(grade_mmh):
    """Gera um PNG RGBA (500x333) colorindo a previsão com a rampa do IPMet."""
    linhas = []
    for linha in grade_mmh:
        saida = bytearray()
        for valor in linha:
            nivel = nivel_de_mmh(valor)
            if nivel:
                r, g, b = RAMPA[nivel - 1]
                saida += bytes((r, g, b, 235))
            else:
                saida += b"\x00\x00\x00\x00"
        linhas.append(bytes(saida))
    return png.escrever(config.LARGURA, config.ALTURA, 4, linhas)
