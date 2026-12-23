"""Monitor de chuva em segundo plano, pensado para o Termux.

Baixa o quadro mais recente do radar, calcula a previsão dos pontos
monitorados (ou do ponto ativo) e dispara notificações do Android via
``termux-notification`` quando a chuva está chegando ou indo embora.
Sem o Termux, apenas imprime no terminal.
"""

import shutil
import subprocess
import time

from . import config, db, fontes, grade, nowcast

MMH = [grade.mmh(n) for n in range(16)]
PASSOS = max(1, round(config.HORIZONTE_MIN / 7.5))


def avisar(titulo, texto):
    if shutil.which("termux-notification"):
        subprocess.run(["termux-notification", "--title", titulo, "--content", texto,
                        "--sound", "--vibrate", "500", "--priority", "high"],
                       check=False)
    else:
        print(f"[{titulo}] {texto}", flush=True)


def _quadro_atual():
    lista = fontes.quadros(config.PRODUTO_PADRAO, 2)
    quadro = lista["quadros"][-1]
    dados = fontes.imagem(quadro["map"], quadro["ts"], config.PRODUTO_PADRAO, lista["layer"])
    niveis = grade.carregar_quadro(dados)
    mmh = [[MMH[v] for v in linha] for linha in niveis]
    try:
        ctrec = fontes.ctrec()
        u, v = nowcast.matriz_vetores(ctrec)
    except Exception:
        u = [[0.0] * config.LARGURA for _ in range(config.ALTURA)]
        v = [[0.0] * config.LARGURA for _ in range(config.ALTURA)]
    return mmh, u, v, quadro["ts"]


def _pontos():
    pontos = db.pontos_monitorados()
    if pontos:
        return pontos
    ativo = db.ponto_ativo()
    return [ativo] if ativo else []


def _eventos(ponto, resumo, agora_mmh, carimbo):
    """Eventos que merecem aviso, com chave estável para não repetir."""
    eventos = []
    if agora_mmh >= 0.1:
        if resumo["fim_min"] is not None and resumo["fim_min"] <= 15:
            faixa = int((carimbo + resumo["fim_min"] * 60) // 1800)
            eventos.append(("parando", f"parando:{ponto['id']}:{faixa}",
                            f"A chuva em {ponto['nome']} deve parar em ~{resumo['fim_min']} min."))
        if resumo["pico_mmh"] >= 20:
            faixa = int(carimbo // 3600)
            eventos.append(("forte", f"forte:{ponto['id']}:{faixa}",
                            f"Chuva forte em {ponto['nome']}: pico de ~{resumo['pico_mmh']} mm/h."))
    elif resumo["inicio_min"] is not None and resumo["inicio_min"] <= 30:
        faixa = int((carimbo + resumo["inicio_min"] * 60) // 1800)
        eventos.append(("chegando", f"chegando:{ponto['id']}:{faixa}",
                        f"Chuva chegando em {ponto['nome']} em ~{resumo['inicio_min']} min."))
    return eventos


def verifica():
    """Uma rodada de verificação; devolve quantos avisos foram enviados."""
    pontos = _pontos()
    if not pontos:
        print("Nenhum ponto monitorado nem ativo. Escolha um ponto no app.", flush=True)
        return 0
    mmh, u, v, _ = _quadro_atual()
    enviados = 0
    carimbo = time.time()
    for ponto in pontos:
        if not grade.dentro(ponto["lat"], ponto["lon"]):
            continue
        agora_mmh = grade.amostra(mmh, ponto["lat"], ponto["lon"]) or 0.0
        serie = nowcast.prever_ponto(mmh, u, v, ponto["lat"], ponto["lon"], PASSOS)
        resumo = nowcast.resumo(serie, agora_mmh >= 0.1)
        for tipo, chave, texto in _eventos(ponto, resumo, agora_mmh, carimbo):
            if db.registrar_notificacao(chave, tipo):
                avisar("Ulmo · chuva", texto)
                enviados += 1
    return enviados


def rodar(intervalo=300, uma_vez=False):
    db.inicializa()
    tem_wake = shutil.which("termux-wake-lock")
    if tem_wake:
        subprocess.run(["termux-wake-lock"], check=False)
    print(f"Ulmo monitor ativo (a cada {intervalo} s, Ctrl+C para sair).", flush=True)
    try:
        while True:
            try:
                verifica()
            except Exception as erro:
                print("erro na verificação:", erro, flush=True)
            if uma_vez:
                break
            time.sleep(intervalo)
    except KeyboardInterrupt:
        print("\nmonitor encerrado.")
    finally:
        if tem_wake and shutil.which("termux-wake-unlock"):
            subprocess.run(["termux-wake-unlock"], check=False)
