#!/usr/bin/env python3
"""Gera ulmo/cidades.json a partir das malhas municipais do IBGE.

Uso único, precisa de internet:

    python3 scripts/gera_cidades.py

Baixa os nomes oficiais das localidades e as malhas dos estados que cruzam a
extensão dos radares, calcula um ponto representativo de cada município e
mantém só os que caem dentro da área coberta. O resultado é embutido no
projeto e carregado no SQLite na primeira execução.
"""

import json
import sys
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from ulmo import config  # noqa: E402

ESTADOS = [35, 31, 41, 50, 52, 33]  # SP, MG, PR, MS, GO, RJ
LOCALIDADES = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios"
MALHA = ("https://servicodados.ibge.gov.br/api/v3/malhas/estados/{}"
         "?formato=application/vnd.geo+json&intrarregiao=municipio&qualidade=minima")


def baixar_json(url):
    with urllib.request.urlopen(url, timeout=60) as resposta:
        return json.loads(resposta.read())


def centro_caixa(geometria):
    """Centro da caixa envolvente da geometria (suficiente para um marcador)."""
    pontos = []

    def visita(no):
        if no and isinstance(no[0], (int, float)):
            pontos.append(no)
        else:
            for filho in no:
                visita(filho)

    visita(geometria["coordinates"])
    lons = [p[0] for p in pontos]
    lats = [p[1] for p in pontos]
    return (sum(lats) / len(lats), sum(lons) / len(lons))


def dentro(lat, lon):
    oeste, sul, leste, norte = config.EXT
    return oeste <= lon <= leste and sul <= lat <= norte


def main():
    nomes = {}
    for municipio in baixar_json(LOCALIDADES):
        micro = municipio.get("microrregiao")
        if micro:
            uf = micro["mesorregiao"]["UF"]["sigla"]
        else:  # municípios sem microrregião (ex.: Brasília) usam a região imediata
            imediata = municipio.get("regiao-imediata") or {}
            uf = ((imediata.get("regiao-intermediaria") or {}).get("UF") or {}).get("sigla", "?")
        nomes[municipio["id"]] = (municipio["nome"], uf)

    cidades = []
    for uf in ESTADOS:
        malha = baixar_json(MALHA.format(uf))
        achadas = 0
        for feicao in malha["features"]:
            codigo = int(feicao["properties"]["codarea"])
            nome, sigla = nomes.get(codigo, (None, None))
            if not nome:
                continue
            lat, lon = centro_caixa(feicao["geometry"])
            if dentro(lat, lon):
                cidades.append({"id": codigo, "nome": nome, "uf": sigla,
                                "lat": round(lat, 4), "lon": round(lon, 4)})
                achadas += 1
        print(f"UF {uf}: {achadas} municípios dentro da cobertura")

    cidades.sort(key=lambda c: (c["nome"], c["uf"]))
    destino = RAIZ / "ulmo" / "cidades.json"
    destino.write_text(json.dumps(cidades, ensure_ascii=False, indent=0) + "\n",
                       encoding="utf-8")
    print(f"{len(cidades)} cidades gravadas em {destino}")


if __name__ == "__main__":
    main()
