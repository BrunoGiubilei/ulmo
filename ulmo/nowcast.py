"""Previsão de curto prazo (nowcasting) por advecção das células de chuva.

Usa a grade de deslocamento do CTREC (m/s) para transportar o campo de chuva.
Um pequeno ensemble perturba os vetores para estimar a probabilidade de chuva
em um ponto. A incerteza cresce com o horizonte: advecção pura não modela
nascimento nem dissipação de células, então aplicamos um decaimento.
"""

import math
import random

from . import config, grade


def metros_por_celula():
    """Tamanho aproximado de uma célula da grade, em metros (x, y)."""
    oeste, sul, leste, norte = config.EXT
    medio = math.radians((sul + norte) / 2)
    mx = (leste - oeste) * 111320 * math.cos(medio) / config.LARGURA
    my = (norte - sul) * 110540 / config.ALTURA
    return mx, my


def _amostra_ctrec(u, v, largura, altura, col, lin):
    """Vetor (u, v) interpolado; ``lin`` com origem no norte, como o radar.

    O CTREC guarda as linhas com origem no sul (padrão de arquivo binário).
    """
    lin_sul = altura - 1 - lin
    col = min(max(col, 0.0), largura - 1.0)
    lin_sul = min(max(lin_sul, 0.0), altura - 1.0)
    c0, l0 = int(col), int(lin_sul)
    c1, l1 = min(c0 + 1, largura - 1), min(l0 + 1, altura - 1)
    fc, fl = col - c0, lin_sul - l0
    i00, i10 = l0 * largura + c0, l0 * largura + c1
    i01, i11 = l1 * largura + c0, l1 * largura + c1
    uu = (u[i00] * (1 - fc) * (1 - fl) + u[i10] * fc * (1 - fl)
          + u[i01] * (1 - fc) * fl + u[i11] * fc * fl)
    vv = (v[i00] * (1 - fc) * (1 - fl) + v[i10] * fc * (1 - fl)
          + v[i01] * (1 - fc) * fl + v[i11] * fc * fl)
    return uu, vv


def matriz_vetores(ctrec):
    """Vetor em cada célula da grade do radar (mesma extensão do CTREC)."""
    u, v = ctrec["u"], ctrec["v"]
    larg, alt = ctrec["largura"], ctrec["altura"]
    mx, my = metros_por_celula()
    linhas_u, linhas_v = [], []
    for lin in range(config.ALTURA):
        lu, lv = [], []
        for col in range(config.LARGURA):
            uu, vv = _amostra_ctrec(u, v, larg, alt, col * larg / config.LARGURA,
                                    lin * alt / config.ALTURA)
            lu.append(uu)
            lv.append(vv)
        linhas_u.append(lu)
        linhas_v.append(lv)
    return linhas_u, linhas_v


def _bilinear(grade_mmh, col, lin):
    if not (0 <= col <= config.LARGURA - 1 and 0 <= lin <= config.ALTURA - 1):
        return 0.0
    c0, l0 = int(col), int(lin)
    c1, l1 = min(c0 + 1, config.LARGURA - 1), min(l0 + 1, config.ALTURA - 1)
    fc, fl = col - c0, lin - l0
    return (grade_mmh[l0][c0] * (1 - fc) * (1 - fl)
            + grade_mmh[l0][c1] * fc * (1 - fl)
            + grade_mmh[l1][c0] * (1 - fc) * fl
            + grade_mmh[l1][c1] * fc * fl)


def _decaimento(minutos):
    return 0.5 ** (minutos / config.MEIA_VIDA_MIN)


def prever_mapa(grade_mmh, vetores_u, vetores_v, passos):
    """Sequência de grades previstas (mm/h), uma por passo de 7,5 min.

    Transporte semi-Lagrangiano na resolução cheia, mas só onde há chuva:
    células secas continuam secas e não custam tempo.
    """
    mx, my = metros_por_celula()
    dt = config.INTERVALO
    decai = _decaimento(dt / 60)
    atual = grade_mmh
    previstos = []
    for _ in range(passos):
        novo = [[0.0] * config.LARGURA for _ in range(config.ALTURA)]
        for lin in range(config.ALTURA):
            linha = atual[lin]
            for col in range(config.LARGURA):
                valor = linha[col]
                if valor <= 0:
                    continue
                alvo_col = col + vetores_u[lin][col] * dt / mx
                alvo_lin = lin - vetores_v[lin][col] * dt / my
                c0, l0 = int(alvo_col), int(alvo_lin)
                fc, fl = alvo_col - c0, alvo_lin - l0
                v = valor * decai
                for c, l, peso in ((c0, l0, (1 - fc) * (1 - fl)), (c0 + 1, l0, fc * (1 - fl)),
                                  (c0, l0 + 1, (1 - fc) * fl), (c0 + 1, l0 + 1, fc * fl)):
                    if 0 <= c < config.LARGURA and 0 <= l < config.ALTURA:
                        if v * peso > novo[l][c]:
                            novo[l][c] = v * peso
        previstos.append(novo)
        atual = novo
    return previstos


def prever_ponto(grade_mmh, vetores_u, vetores_v, lat, lon, passos,
                 membros=config.MEMBROS, semente=42):
    """Série prevista em um ponto, com ensemble para estimar probabilidade.

    Devolve uma lista de dicionários (um por passo) com mediana, faixa 10-90%
    e probabilidade de chuva.
    """
    col, lin = grade.pixel(lat, lon)
    col_i = min(max(int(col), 0), config.LARGURA - 1)
    lin_i = min(max(int(lin), 0), config.ALTURA - 1)
    mx, my = metros_por_celula()
    rnd = random.Random(semente)
    membros_valores = []
    for _ in range(membros):
        escala = max(0.5, rnd.gauss(1.0, 0.15))
        ruido_u, ruido_v = rnd.gauss(0, 0.4), rnd.gauss(0, 0.4)
        serie = []
        for passo in range(1, passos + 1):
            dt = passo * config.INTERVALO
            col_fonte = col - (vetores_u[lin_i][col_i] * escala + ruido_u) * dt / mx
            lin_fonte = lin - (vetores_v[lin_i][col_i] * escala + ruido_v) * dt / my
            valor = _bilinear(grade_mmh, col_fonte, lin_fonte) * _decaimento(passo * config.INTERVALO / 60)
            serie.append(valor)
        membros_valores.append(serie)

    resultado = []
    for i in range(passos):
        valores = sorted(m[i] for m in membros_valores)
        mediana = valores[len(valores) // 2]
        prob = sum(1 for v in valores if v >= 0.1) / len(valores)
        resultado.append({
            "passo": i + 1,
            "minutos": round((i + 1) * config.INTERVALO / 60),
            "mmh": round(mediana, 2),
            "p10": round(valores[max(0, int(len(valores) * 0.1))], 2),
            "p90": round(valores[min(len(valores) - 1, int(len(valores) * 0.9))], 2),
            "prob": round(prob, 2),
        })
    return resultado


def resumo(serie, chovendo_agora):
    """Texto curto: quando começa, pico e quando para de chover."""
    molhado = [s for s in serie if s["prob"] >= 0.5 and s["mmh"] >= 0.1]
    inicio = molhado[0] if molhado else None
    pico = max((s["mmh"] for s in serie), default=0.0)

    fim = None
    if chovendo_agora or inicio:
        posicao = next((i for i, s in enumerate(serie) if s is inicio), 0) if inicio else 0
        seco = 0
        for s in serie[posicao:]:
            seco = seco + 1 if s["prob"] < 0.3 or s["mmh"] < 0.1 else 0
            if seco >= 2:
                fim = round((s["passo"] - 1) * config.INTERVALO / 60)
                break

    if chovendo_agora:
        texto = "Chovendo agora"
        if fim is not None:
            texto += f" · deve parar em ~{fim} min"
        elif pico > 0:
            texto += " · chuva deve continuar"
        else:
            texto += " · deve parar em breve"
    elif inicio:
        texto = f"Chuva chegando · início em ~{inicio['minutos']} min"
        if fim is not None:
            texto += f", fim em ~{fim} min"
    else:
        texto = "Sem chuva prevista na próxima hora"
    return {"texto": texto, "inicio_min": inicio["minutos"] if inicio else None,
            "fim_min": fim, "pico_mmh": round(pico, 1)}
