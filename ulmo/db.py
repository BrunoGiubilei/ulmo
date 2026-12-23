"""Banco SQLite do Ulmo: pontos, histórico de consultas e notificações.

Uma conexão por thread (o servidor HTTP é multi-thread), em modo WAL.
"""

import sqlite3
import threading
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import config

FUSO = ZoneInfo(config.FUSO)
_local = threading.local()

ESQUEMA = """
CREATE TABLE IF NOT EXISTS cidades (
    id        INTEGER PRIMARY KEY,
    nome      TEXT NOT NULL,
    uf        TEXT NOT NULL,
    lat       REAL NOT NULL,
    lon       REAL NOT NULL,
    nome_norm TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS cidades_nome ON cidades(nome_norm);

CREATE TABLE IF NOT EXISTS pontos (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    nome       TEXT NOT NULL,
    lat        REAL NOT NULL,
    lon        REAL NOT NULL,
    criado_em  TEXT NOT NULL,
    salvo      INTEGER NOT NULL DEFAULT 0,
    monitorar  INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS pontos_posicao ON pontos(lat, lon);

CREATE TABLE IF NOT EXISTS consultas (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ponto_id    INTEGER NOT NULL REFERENCES pontos(id) ON DELETE CASCADE,
    criado_em   TEXT NOT NULL,
    agora_mmh   REAL,
    pico_mmh    REAL,
    inicio_min  INTEGER,
    fim_min     INTEGER,
    texto       TEXT,
    fator       REAL
);
CREATE INDEX IF NOT EXISTS consultas_ponto ON consultas(ponto_id, criado_em);

CREATE TABLE IF NOT EXISTS previsoes (
    consulta_id INTEGER NOT NULL REFERENCES consultas(id) ON DELETE CASCADE,
    passo       INTEGER NOT NULL,
    minutos     INTEGER,
    mmh         REAL,
    p10         REAL,
    p90         REAL,
    prob        REAL,
    PRIMARY KEY (consulta_id, passo)
);

CREATE TABLE IF NOT EXISTS notificacoes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo        TEXT NOT NULL,
    chave       TEXT NOT NULL UNIQUE,
    emitida_em  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
    chave TEXT PRIMARY KEY,
    valor TEXT
);
"""


def agora():
    return datetime.now(FUSO).isoformat(timespec="seconds")


def conexao():
    con = getattr(_local, "con", None)
    if con is None:
        config.DADOS.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(config.DADOS / "ulmo.db", timeout=15)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA foreign_keys=ON")
        _local.con = con
    return con


def inicializa():
    con = conexao()
    con.executescript(ESQUEMA)
    con.commit()
    from . import cidades
    cidades.carrega_catalogo()


# ---------------------------------------------------------------- meta
def meta_get(chave, padrao=None):
    linha = conexao().execute("SELECT valor FROM meta WHERE chave=?", (chave,)).fetchone()
    return linha["valor"] if linha else padrao


def meta_set(chave, valor):
    con = conexao()
    con.execute("INSERT INTO meta (chave, valor) VALUES (?, ?) "
                "ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", (chave, str(valor)))
    con.commit()


# ---------------------------------------------------------------- pontos
def garantir_ponto(nome, lat, lon, salvo=False, monitorar=False):
    """Devolve o id do ponto nas coordenadas, criando-o se preciso."""
    lat, lon = round(lat, 4), round(lon, 4)
    con = conexao()
    linha = con.execute("SELECT id, salvo FROM pontos WHERE lat=? AND lon=?",
                        (lat, lon)).fetchone()
    if linha:
        if salvo and not linha["salvo"]:
            con.execute("UPDATE pontos SET salvo=1, nome=?, monitorar=? WHERE id=?",
                        (nome, int(monitorar), linha["id"]))
            con.commit()
        return linha["id"]
    cur = con.execute(
        "INSERT INTO pontos (nome, lat, lon, criado_em, salvo, monitorar) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (nome, lat, lon, agora(), int(salvo), int(monitorar)))
    con.commit()
    return cur.lastrowid


def ponto(ponto_id):
    linha = conexao().execute("SELECT * FROM pontos WHERE id=?", (ponto_id,)).fetchone()
    return dict(linha) if linha else None


def salvar_ponto(nome, lat, lon, monitorar=False):
    ponto_id = garantir_ponto(nome, lat, lon, salvo=True, monitorar=monitorar)
    con = conexao()
    con.execute("UPDATE pontos SET salvo=1, nome=?, monitorar=? WHERE id=?",
                (nome, int(monitorar), ponto_id))
    con.commit()
    return ponto(ponto_id)


def listar_pontos():
    linhas = conexao().execute(
        "SELECT * FROM pontos WHERE salvo=1 ORDER BY nome COLLATE NOCASE").fetchall()
    return [dict(l) for l in linhas]


def pontos_monitorados():
    linhas = conexao().execute(
        "SELECT * FROM pontos WHERE monitorar=1 ORDER BY id").fetchall()
    return [dict(l) for l in linhas]


def atualizar_ponto(ponto_id, nome=None, monitorar=None):
    con = conexao()
    if nome is not None:
        con.execute("UPDATE pontos SET nome=? WHERE id=?", (nome, ponto_id))
    if monitorar is not None:
        con.execute("UPDATE pontos SET monitorar=? WHERE id=?", (int(monitorar), ponto_id))
    con.commit()
    return ponto(ponto_id)


def remover_ponto(ponto_id):
    """Desmarca o ponto; apaga de vez se não houver histórico."""
    con = conexao()
    con.execute("UPDATE pontos SET salvo=0, monitorar=0 WHERE id=?", (ponto_id,))
    tem_historico = con.execute(
        "SELECT 1 FROM consultas WHERE ponto_id=? LIMIT 1", (ponto_id,)).fetchone()
    if not tem_historico:
        con.execute("DELETE FROM pontos WHERE id=?", (ponto_id,))
    con.commit()


def ponto_ativo():
    valor = meta_get("ponto_ativo")
    return ponto(int(valor)) if valor else None


def definir_ativo(ponto_id):
    meta_set("ponto_ativo", ponto_id)


# ---------------------------------------------------------------- consultas
def registrar_consulta(ponto_id, ponto_resumo, fator=None):
    """Grava um retrato da previsão do ponto ativo (resumo + série)."""
    con = conexao()
    cur = con.execute(
        "INSERT INTO consultas (ponto_id, criado_em, agora_mmh, pico_mmh, "
        "inicio_min, fim_min, texto, fator) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (ponto_id, agora(), ponto_resumo.get("agora_mmh"), ponto_resumo.get("pico_mmh"),
         ponto_resumo.get("inicio_min"), ponto_resumo.get("fim_min"),
         ponto_resumo.get("texto"), fator))
    consulta_id = cur.lastrowid
    con.executemany(
        "INSERT INTO previsoes (consulta_id, passo, minutos, mmh, p10, p90, prob) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        [(consulta_id, s["passo"], s["minutos"], s["mmh"], s["p10"], s["p90"], s["prob"])
         for s in ponto_resumo.get("serie", [])])
    con.commit()
    podar()
    return consulta_id


def historico(ponto_id, limite=80):
    linhas = conexao().execute(
        "SELECT criado_em, agora_mmh, pico_mmh, inicio_min, fim_min, texto "
        "FROM consultas WHERE ponto_id=? ORDER BY id DESC LIMIT ?",
        (ponto_id, limite)).fetchall()
    return [dict(l) for l in linhas]


def podar(dias=90):
    corte = (datetime.now(FUSO) - timedelta(days=dias)).isoformat(timespec="seconds")
    con = conexao()
    con.execute("DELETE FROM consultas WHERE criado_em < ?", (corte,))
    con.commit()


# ---------------------------------------------------------------- notificações
def registrar_notificacao(chave, tipo):
    """True se a notificação é nova (a chave única evita repetição)."""
    con = conexao()
    cur = con.execute(
        "INSERT OR IGNORE INTO notificacoes (tipo, chave, emitida_em) VALUES (?, ?, ?)",
        (tipo, chave, agora()))
    con.commit()
    return cur.rowcount == 1
