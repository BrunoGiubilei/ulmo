"""Catálogo de municípios embutido (gerado do IBGE) e busca por nome.

O arquivo ``ulmo/cidades.json`` cobre todos os municípios dentro da extensão
dos radares (SP, MG, PR e MS). Ele é carregado no SQLite na primeira execução.
"""

import json

from . import config, db, grade, texto


def carrega_catalogo():
    con = db.conexao()
    lista = json.loads((config.RAIZ / "ulmo" / "cidades.json").read_text(encoding="utf-8"))
    atual = con.execute("SELECT COUNT(*) AS n FROM cidades").fetchone()["n"]
    if atual == len(lista):
        return len(lista)
    con.execute("DELETE FROM cidades")
    con.executemany(
        "INSERT INTO cidades (id, nome, uf, lat, lon, nome_norm) VALUES (?, ?, ?, ?, ?, ?)",
        [(c["id"], c["nome"], c["uf"], c["lat"], c["lon"], texto.normaliza(c["nome"]))
         for c in lista])
    con.commit()
    return len(lista)


def qualidade(lat, lon):
    """(radar mais próximo, distância em km) para o ponto."""
    radar = min(config.RADARES.items(),
                key=lambda kv: grade.distancia_km(lat, lon, *kv[1]))
    return radar[0], round(grade.distancia_km(lat, lon, *radar[1]))


def _saida(linha):
    radar, distancia = qualidade(linha["lat"], linha["lon"])
    return {"id": linha["id"], "nome": linha["nome"], "uf": linha["uf"],
            "lat": linha["lat"], "lon": linha["lon"],
            "radar": radar, "distancia_km": distancia,
            "cobertura_ok": distancia <= config.ALCANCE_UTIL_KM}


def buscar(termo, limite=12):
    """Cidades que contêm o termo, priorizando prefixo e melhor cobertura."""
    alvo = texto.normaliza(termo)
    con = db.conexao()
    if alvo:
        linhas = con.execute(
            "SELECT * FROM cidades WHERE nome_norm LIKE ? LIMIT 300",
            (f"%{alvo}%",)).fetchall()
    else:
        linhas = con.execute("SELECT * FROM cidades LIMIT 300").fetchall()
    saida = [_saida(l) for l in linhas]
    saida.sort(key=lambda c: (0 if texto.normaliza(c["nome"]).startswith(alvo) else 1,
                              c["distancia_km"], c["nome"]))
    return saida[:limite]


def mais_proxima(lat, lon):
    linha = min(
        db.conexao().execute("SELECT * FROM cidades").fetchall(),
        key=lambda l: grade.distancia_km(lat, lon, l["lat"], l["lon"]))
    return _saida(linha)
