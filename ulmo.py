#!/usr/bin/env python3
"""Ulmo - previsão de chuva de curto prazo a partir dos radares do IPMet.

Uso:
  ./ulmo.py                      abre a interface web no navegador
  ./ulmo.py --porta 9000         escolhe a porta
  ./ulmo.py --ponto -21.5,-47.0  consulta outro ponto (lat,lon)
  ./ulmo.py --sem-navegador      só sobe o servidor
  ./ulmo.py monitor              vigia em segundo plano e notifica (Termux)
"""

import argparse

from ulmo import config, web


def main():
    parser = argparse.ArgumentParser(
        description="Previsão de chuva de curto prazo com os radares do IPMet/UNESP.")
    parser.add_argument("--porta", type=int, default=8765, help="porta do servidor local")
    parser.add_argument("--ponto", help="latitude,longitude do ponto inicial")
    parser.add_argument("--sem-navegador", action="store_true",
                        help="não abre o navegador automaticamente")

    comandos = parser.add_subparsers(dest="comando")
    monitor = comandos.add_parser("monitor", help="vigia a chuva e envia notificações")
    monitor.add_argument("--intervalo", type=int, default=300,
                         help="segundos entre verificações (padrão: 300)")
    monitor.add_argument("--uma-vez", action="store_true",
                         help="verifica uma vez e sai (para testar)")

    args = parser.parse_args()

    if args.comando == "monitor":
        from ulmo import monitor as vigia
        vigia.rodar(intervalo=args.intervalo, uma_vez=args.uma_vez)
        return

    ponto = None
    if args.ponto:
        try:
            lat, lon = (float(v) for v in args.ponto.split(","))
        except ValueError:
            parser.error("use --ponto LAT,LON, por exemplo --ponto -20.92,-46.99")
        ponto = (lat, lon)

    web.servir(porta=args.porta, abrir=not args.sem_navegador, ponto=ponto)


if __name__ == "__main__":
    main()
