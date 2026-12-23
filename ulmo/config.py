"""Constantes do Ulmo: fontes de dados, extensão da grade e ponto padrão."""

from pathlib import Path

BASE = "https://www.ipmetradar.com.br"
REFERER = BASE + "/radargis/"
USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120 Safari/537.36")
MAPSERV = BASE + "/cgi-bin/mapserv.fcgi"

RAIZ = Path(__file__).resolve().parent.parent
DADOS = RAIZ / "dados"
WEB = RAIZ / "web"

# Extensão e tamanho da grade usada pelo radar composto e pelo CTREC.
EXT = (-54.0, -24.5, -46.5075, -19.505)  # oeste, sul, leste, norte
LARGURA = 500
ALTURA = 333

# Radares do IPMet (confirmados no código do visualizador deles).
RADARES = {
    "Bauru": (-22.3583, -49.0270),
    "Presidente Prudente": (-22.1206, -51.3728),
}
ALCANCE_UTIL_KM = 240

# Ponto padrão: São Sebastião do Paraíso, MG.
PONTO_PADRAO = (-20.9169, -46.9914)
PONTO_NOME = "São Sebastião do Paraíso, MG"

FUSO = "America/Sao_Paulo"
INTERVALO = 450  # segundos entre quadros do radar (7,5 min)
PRODUTO_PADRAO = "ppi"
QUADROS_PADRAO = 12

# Escala de intensidade estimada a partir da rampa de cores do IPMet
# (ciano -> verde -> amarelo -> laranja -> vermelho -> magenta).
DBZ_BASE = 15.0   # refletividade aproximada da primeira cor
DBZ_PASSO = 4.0   # incremento por cor
NIVEL_CHUVA = 2   # a partir de qual cor consideramos chuva (ignora o ciano mais fraco)
MEIA_VIDA_MIN = 40.0  # decaimento das células na previsão, em minutos
HORIZONTE_MIN = 60    # até quantos minutos prever
MEMBROS = 12      # tamanho do ensemble que estima a probabilidade
