"""Acesso aos dados públicos do IPMet (radar, vetores de deslocamento e alertas).

Não existe API oficial: usamos os mesmos serviços que o visualizador do site
consome (frames.php, WMS do MapServer e a grade CTREC). Tudo é cacheado em
``dados/`` para não repetir downloads.
"""

import json
import struct
import time
import urllib.parse
import urllib.request

from . import config


def baixar(url, timeout=30):
    """Baixa uma URL com os cabeçalhos que o servidor do IPMet espera."""
    pedido = urllib.request.Request(url, headers={
        "User-Agent": config.USER_AGENT,
        "Referer": config.REFERER,
    })
    with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
        return resposta.read()


def _cache(caminho, validade, busca):
    """Devolve o conteúdo do cache se ainda vale; senão baixa e regrava."""
    if caminho.exists() and time.time() - caminho.stat().st_mtime < validade:
        return caminho.read_bytes()
    conteudo = busca()
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(conteudo)
    return conteudo


def quadros(produto=config.PRODUTO_PADRAO, n=config.QUADROS_PADRAO, forcar=False):
    """Lista os últimos quadros do produto (JSON de frames.php)."""
    url = f"{config.BASE}/radargis/frames.php?p={urllib.parse.quote(produto)}&n={n}"
    caminho = config.DADOS / f"quadros-{produto}.json"
    validade = 0 if forcar else 120
    dados = _cache(caminho, validade, lambda: baixar(url))
    return json.loads(dados)


def url_imagem(mapfile, layer="merged", caixa=config.EXT, largura=config.LARGURA, altura=config.ALTURA):
    """Monta a URL de GetMap do WMS (SRS 4326, alinhada à grade do CTREC)."""
    bbox = ",".join(f"{v:g}" for v in caixa)
    consulta = "&".join([
        f"map={mapfile}",
        f"LAYERS={layer}",
        "STYLES=",
        "FORMAT=image/png",
        "TRANSPARENT=true",
        "SERVICE=WMS",
        "VERSION=1.1.1",
        "REQUEST=GetMap",
        "SRS=EPSG:4326",
        f"BBOX={bbox}",
        f"WIDTH={largura}",
        f"HEIGHT={altura}",
    ])
    return f"{config.MAPSERV}?{consulta}"


def imagem(mapfile, ts, produto=config.PRODUTO_PADRAO, layer="merged"):
    """PNG de um quadro do radar, em cache pelo carimbo de tempo."""
    caminho = config.DADOS / produto / f"{ts}.png"
    return _cache(caminho, float("inf"), lambda: baixar(url_imagem(mapfile, layer)))


def mais_recente(produto, forcar=False):
    """Último quadro de um produto: {'ts', 'hora_utc', 'png', 'layer'}."""
    lista = quadros(produto, 1, forcar)
    quadro = lista["quadros"][-1]
    return {"ts": quadro["ts"], "layer": lista["layer"],
            "png": imagem(quadro["map"], quadro["ts"], produto, lista["layer"])}


def legenda(nome):
    """Imagem de legenda oficial (ex.: 'escala_acum.png'), em cache."""
    caminho = config.DADOS / "legendas" / nome
    return _cache(caminho, float("inf"),
                  lambda: baixar(f"{config.BASE}/imagens/{nome}"))


def ctrec(forcar=False):
    """Grade de deslocamento das células (u para leste, v para norte, em m/s).

    Devolve ``{"extensao", "largura", "altura", "u", "v"}``.
    """
    base = f"{config.BASE}/alerta/dados/ctrec/"
    meta = json.loads(_cache(config.DADOS / "ctrec" / "metadata.json", 0 if forcar else 300,
                             lambda: baixar(base + "metadata.json")))
    w, h = meta["width"], meta["height"]

    def vetor(nome):
        bruto = _cache(config.DADOS / "ctrec" / f"{nome}.bin", 0 if forcar else 300,
                       lambda: baixar(base + f"{nome}.bin"))
        if len(bruto) != w * h * 4:
            raise ValueError(f"{nome}.bin com tamanho inesperado: {len(bruto)}")
        return list(struct.unpack(f"<{w * h}f", bruto))

    return {
        "extensao": meta["extent"],
        "largura": w,
        "altura": h,
        "u": vetor("u"),
        "v": vetor("v"),
    }


def alertas():
    """Alertas TITAN por cidade (JSON de alerta-cidades.php)."""
    caminho = config.DADOS / "alertas.json"
    return json.loads(_cache(caminho, 60, lambda: baixar(
        f"{config.BASE}/radargis/alerta-cidades.php")))
