"""Servidor local do Ulmo: API + interface web.

Roda só enquanto o programa está aberto (``ulmo.py``). Na primeira consulta
baixa os quadros mais recentes do IPMet, monta a previsão por advecção e
mantém tudo em memória; o cache em disco evita repetir downloads.
"""

import hashlib
import http.server
import json
import mimetypes
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import cidades, config, db, fontes, grade, nowcast, texto

FUSO = ZoneInfo(config.FUSO)
MMH = [grade.mmh(n) for n in range(16)]
PASSOS = max(1, round(config.HORIZONTE_MIN / 7.5))


def hora(ts):
    """'20261223184500' (UTC) -> datetime no fuso local."""
    return datetime.strptime(ts, "%Y%m%d%H%M%S").replace(
        tzinfo=timezone.utc).astimezone(FUSO)


def _mmh(grade_niveis):
    return [[MMH[v] for v in linha] for linha in grade_niveis]


def versao_web():
    """Hash curto do conteúdo da interface: muda quando algum arquivo muda."""
    h = hashlib.sha256()
    for nome in ("index.html", "app.js", "estilo.css", "sw.js", "manifest.webmanifest"):
        caminho = config.WEB / nome
        if caminho.exists():
            h.update(nome.encode())
            h.update(caminho.read_bytes())
    return h.hexdigest()[:10]


class Estado:
    """Dados atuais + previsão, recarregados no máximo a cada 7,5 min."""

    def __init__(self, produto, lat, lon, nome):
        self.produto = produto
        self.ponto = (lat, lon)
        self.nome = nome
        self.trava = threading.Lock()
        self.carimbo = 0.0
        self.erro = None
        self.quadros = []
        self.png_obs = {}
        self.previsao = []
        self.png_prev = []
        self.grade_mmh = None
        self.vetores_u = self.vetores_v = None
        self.ctrec_ok = False
        self.calibracao = {"fator": 1.0, "pixels": 0, "aplicado": False}
        self.png_sat = self.png_acum = None
        self.ts_sat = self.ts_acum = None
        self.ponto_id = None
        self.atualiza()

    @property
    def ponto_id_ativo(self):
        return self.ponto_id

    # ---------------------------------------------------------------- carga
    def atualiza(self):
        with self.trava:
            try:
                lista = fontes.quadros(self.produto, config.QUADROS_PADRAO, forcar=True)
                quadros, imagens = [], {}
                for quadro in lista["quadros"]:
                    ts = quadro["ts"]
                    dados = fontes.imagem(quadro["map"], ts, self.produto, lista["layer"])
                    quadros.append({"ts": ts, "niveis": grade.carregar_quadro(dados)})
                    imagens[ts] = dados
                if not quadros:
                    raise RuntimeError("nenhum quadro disponível")
                self.quadros = quadros
                self.png_obs = imagens
                ultimo = quadros[-1]["niveis"]
                fator = self._calibra(quadros)
                self._satelite()
                self.grade_mmh = [[v * fator for v in linha] for linha in _mmh(ultimo)]

                self.ctrec_ok = True
                try:
                    self.vetores_u, self.vetores_v = nowcast.matriz_vetores(fontes.ctrec(forcar=True))
                except Exception:
                    self.ctrec_ok = False
                    self.vetores_u = [[0.0] * config.LARGURA for _ in range(config.ALTURA)]
                    self.vetores_v = [[0.0] * config.LARGURA for _ in range(config.ALTURA)]

                previstos = nowcast.prever_mapa(self.grade_mmh, self.vetores_u,
                                                self.vetores_v, PASSOS)
                self.previsao = previstos
                self.png_prev = [grade.desenhar(g) for g in previstos]
                self.erro = None
                self._registra(self._ponto())
            except Exception as erro:  # mantém o que já havia
                self.erro = str(erro)
            self.carimbo = time.time()

    def _calibra(self, quadros):
        """Compara a integração do PPI na última hora com o acumulado oficial."""
        self.calibracao = {"fator": 1.0, "pixels": 0, "aplicado": False}
        try:
            acumulado = fontes.mais_recente("acum1h", forcar=True)
            self.png_acum, self.ts_acum = acumulado["png"], acumulado["ts"]
            ancoras = grade.ancoras_acumuladas(fontes.legenda("escala_acum.png"))
            mm_acum = grade.grade_acumulada(self.png_acum, ancoras)
            n = min(8, len(quadros))
            integrada = [[0.0] * config.LARGURA for _ in range(config.ALTURA)]
            for quadro in quadros[-n:]:
                for y, linha in enumerate(quadro["niveis"]):
                    alvo = integrada[y]
                    for x, nivel in enumerate(linha):
                        alvo[x] += MMH[nivel] / n
            fator, pixels = grade.calibrar(mm_acum, integrada)
            self.calibracao = {"fator": round(fator, 2), "pixels": pixels,
                               "aplicado": pixels >= 200}
            return fator
        except Exception:
            return 1.0

    def _satelite(self):
        try:
            satelite = fontes.mais_recente("satelite", forcar=True)
            self.png_sat, self.ts_sat = satelite["png"], satelite["ts"]
        except Exception:
            self.png_sat = self.ts_sat = None

    def _registra(self, ponto_json):
        """Grava no histórico o retrato do ponto ativo."""
        try:
            ponto_id = db.garantir_ponto(self.nome, *self.ponto)
            db.definir_ativo(ponto_id)
            db.registrar_consulta(ponto_id, ponto_json, self.calibracao.get("fator"))
            self.ponto_id = ponto_id
        except Exception:
            pass

    def talvez_atualizar(self):
        if time.time() - self.carimbo > 420:
            self.atualiza()

    # ---------------------------------------------------------------- consultas
    def _ponto(self):
        lat, lon = self.ponto
        if self.grade_mmh is None or not grade.dentro(lat, lon):
            return {"erro": "ponto fora da área coberta pelos radares"}
        agora = grade.amostra(self.grade_mmh, lat, lon) or 0.0
        serie = nowcast.prever_ponto(self.grade_mmh, self.vetores_u, self.vetores_v,
                                     lat, lon, PASSOS)
        resumo = nowcast.resumo(serie, agora >= 0.1)
        radar, distancia = self._cobertura(lat, lon)
        topo = None
        if self.png_sat:
            cor = grade.amostra_cor(self.png_sat, lat, lon)
            if cor:
                topo = grade.temperatura_ir(cor)
        return {
            "lat": lat, "lon": lon, "nome": self.nome,
            "agora_mmh": round(agora, 2),
            "serie": serie,
            "texto": resumo["texto"],
            "inicio_min": resumo["inicio_min"],
            "fim_min": resumo["fim_min"],
            "pico_mmh": resumo["pico_mmh"],
            "radar": radar,
            "distancia_km": round(distancia),
            "cobertura_ok": distancia <= config.ALCANCE_UTIL_KM,
            "topo_c": topo,
        }

    def _cobertura(self, lat, lon):
        radar = min(config.RADARES.items(),
                    key=lambda kv: grade.distancia_km(lat, lon, *kv[1]))
        return radar[0], grade.distancia_km(lat, lon, *radar[1])

    def _alerta_local(self, alertas):
        alvo = texto.normaliza(config.PONTO_NOME.split(",")[0])
        for grupo in alertas.get("grupos", []):
            for cidade in grupo.get("cidades", []):
                if texto.normaliza(cidade) == alvo:
                    return True
        return False

    def json_estado(self):
        self.talvez_atualizar()
        with self.trava:
            ultimo_ts = self.quadros[-1]["ts"] if self.quadros else None
            quadros = [{"ts": q["ts"], "hora": hora(q["ts"]).strftime("%H:%M"),
                        "url": f"/img/obs/{q['ts']}.png"} for q in self.quadros]
            previsao = []
            if ultimo_ts:
                base = hora(ultimo_ts)
                for i in range(len(self.previsao)):
                    minutos = round((i + 1) * config.INTERVALO / 60)
                    previsao.append({
                        "passo": i + 1, "minutos": minutos,
                        "hora": (base + timedelta(minutes=(i + 1) * 7.5)).strftime("%H:%M"),
                        "url": f"/img/prev/{i}.png",
                    })
            try:
                alertas = fontes.alertas()
            except Exception:
                alertas = {"ativo": False, "grupos": []}
            return {
                "atualizado": hora(ultimo_ts).strftime("%d/%m %H:%M") if ultimo_ts else "—",
                "produto": self.produto,
                "quadros": quadros,
                "previsao": previsao,
                "ponto": self._ponto(),
                "ponto_id": self.ponto_id,
                "pontos": db.listar_pontos(),
                "ctrec": self.ctrec_ok,
                "calibracao": self.calibracao,
                "satelite": ({"hora": hora(self.ts_sat).strftime("%H:%M"),
                              "url": f"/img/sat/{self.ts_sat}.png"}
                             if self.png_sat else None),
                "acumulado": ({"hora": hora(self.ts_acum).strftime("%H:%M"),
                               "url": f"/img/acum/{self.ts_acum}.png"}
                              if self.png_acum else None),
                "alertas": alertas,
                "alerta_local": self._alerta_local(alertas),
                "erro": self.erro,
            }

    def mover_ponto(self, lat, lon, nome=None):
        with self.trava:
            self.ponto = (lat, lon)
            self.nome = nome if nome else f"{lat:.3f}, {lon:.3f}"
            ponto = self._ponto()
            self._registra(ponto)
            return ponto

    def imagem(self, tipo, chave):
        with self.trava:
            if tipo == "obs":
                return self.png_obs.get(chave)
            if tipo == "sat":
                return self.png_sat if chave == self.ts_sat else None
            if tipo == "acum":
                return self.png_acum if chave == self.ts_acum else None
            try:
                return self.png_prev[int(chave)]
            except (ValueError, IndexError):
                return None


class Tratador(http.server.BaseHTTPRequestHandler):
    server_version = "Ulmo/0.1"

    def log_message(self, formato, *args):  # sem ruído no terminal
        pass

    def _enviar(self, corpo, tipo, codigo=200):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def _json(self, obj, codigo=200):
        self._enviar(json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                     "application/json; charset=utf-8", codigo)

    def _corpo(self):
        tamanho = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(tamanho) or b"{}")

    def _imagem(self, tipo, caminho):
        dados = self.server.estado.imagem(tipo, caminho.rsplit("/", 1)[-1].removesuffix(".png"))
        if dados:
            self._enviar(dados, "image/png")
        else:
            self._json({"erro": "imagem não encontrada"}, 404)

    def do_GET(self):
        estado = self.server.estado
        rota = urllib.parse.urlsplit(self.path)
        caminho, consulta = rota.path, urllib.parse.parse_qs(rota.query)
        try:
            if caminho == "/api/estado":
                self._json(estado.json_estado())
            elif caminho == "/api/ponto":
                lat = float(consulta["lat"][0])
                lon = float(consulta["lon"][0])
                nome = consulta.get("nome", [None])[0]
                self._json(estado.mover_ponto(lat, lon, nome))
            elif caminho == "/api/cidades":
                self._json(cidades.buscar(consulta.get("q", [""])[0],
                                          int(consulta.get("limite", [12])[0])))
            elif caminho == "/api/cidades/proxima":
                self._json(cidades.mais_proxima(float(consulta["lat"][0]),
                                                float(consulta["lon"][0])))
            elif caminho == "/api/pontos":
                self._json(db.listar_pontos())
            elif caminho == "/api/historico":
                ponto_id = int(consulta.get("ponto_id", [estado.ponto_id_ativo])[0])
                limite = int(consulta.get("limite", [80])[0])
                self._json({"ponto": db.ponto(ponto_id),
                            "consultas": db.historico(ponto_id, limite) if ponto_id else []})
            elif caminho == "/api/versao":
                self._json({"versao": versao_web()})
            elif caminho == "/atualizar":
                estado.atualiza()
                self._json(estado.json_estado())
            elif caminho.startswith("/img/obs/"):
                self._imagem("obs", caminho)
            elif caminho.startswith("/img/prev/"):
                self._imagem("prev", caminho)
            elif caminho.startswith("/img/sat/"):
                self._imagem("sat", caminho)
            elif caminho.startswith("/img/acum/"):
                self._imagem("acum", caminho)
            else:
                self._estatico(caminho)
        except (KeyError, ValueError):
            self._json({"erro": "parâmetros inválidos"}, 400)

    def do_POST(self):
        caminho = urllib.parse.urlsplit(self.path).path
        try:
            corpo = self._corpo()
            if caminho == "/api/pontos":
                if corpo.get("id"):
                    ponto = db.atualizar_ponto(int(corpo["id"]), nome=corpo.get("nome"),
                                               monitorar=corpo.get("monitorar"))
                else:
                    ponto = db.salvar_ponto(corpo.get("nome") or "Meu ponto",
                                            float(corpo["lat"]), float(corpo["lon"]),
                                            bool(corpo.get("monitorar")))
                self._json(ponto)
            else:
                self._json({"erro": "não encontrado"}, 404)
        except (KeyError, ValueError, json.JSONDecodeError):
            self._json({"erro": "corpo inválido"}, 400)

    def do_DELETE(self):
        rota = urllib.parse.urlsplit(self.path)
        consulta = urllib.parse.parse_qs(rota.query)
        if rota.path == "/api/pontos":
            try:
                db.remover_ponto(int(consulta["id"][0]))
                self._json({"ok": True})
            except (KeyError, ValueError):
                self._json({"erro": "id inválido"}, 400)
        else:
            self._json({"erro": "não encontrado"}, 404)

    def _estatico(self, caminho):
        relativo = urllib.parse.unquote(caminho).lstrip("/") or "index.html"
        arquivo = (config.WEB / relativo).resolve()
        if not arquivo.is_file() or config.WEB.resolve() not in arquivo.parents:
            self._json({"erro": "não encontrado"}, 404)
            return
        dados = arquivo.read_bytes()
        if arquivo.name == "sw.js":
            dados = dados.replace(b"__VERSAO__", versao_web().encode())
        tipo = mimetypes.guess_type(arquivo.name)[0] or "application/octet-stream"
        if arquivo.suffix == ".webmanifest":
            tipo = "application/manifest+json"
        if arquivo.suffix == ".js":
            tipo = "text/javascript"
        if tipo.startswith("text/") or tipo in ("application/javascript",
                                               "application/manifest+json"):
            tipo += "; charset=utf-8"
        self._enviar(dados, tipo)


class Servidor(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, endereco, estado):
        super().__init__(endereco, Tratador)
        self.estado = estado


def servir(porta=8765, abrir=True, ponto=None, nome=None):
    db.inicializa()
    if ponto is None:
        ativo = db.ponto_ativo()
        if ativo:
            ponto, nome = (ativo["lat"], ativo["lon"]), ativo["nome"]
        else:
            ponto, nome = config.PONTO_PADRAO, config.PONTO_NOME
    elif nome is None:
        nome = f"{ponto[0]:.3f}, {ponto[1]:.3f}"

    print("Ulmo: buscando os dados mais recentes do IPMet…")
    estado = Estado(config.PRODUTO_PADRAO, ponto[0], ponto[1], nome)
    if estado.erro:
        print(f"Ulmo: aviso: {estado.erro}")
    servidor = Servidor(("127.0.0.1", porta), estado)
    url = f"http://127.0.0.1:{porta}/"
    print(f"Ulmo em {url}  (Ctrl+C para sair)")
    if abrir:
        webbrowser.open(url)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nUlmo: até mais.")
    finally:
        servidor.server_close()
