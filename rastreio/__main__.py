"""Linha de comando do Rastreio Reciclável.

    python -m rastreio demo          carrega os dados de demonstração (RF-43; pode repetir sem duplicar)
    python -m rastreio               inicia o servidor em http://127.0.0.1:5000
    python -m rastreio auditoria     verifica a integridade da trilha de auditoria (RF-38)
    python -m rastreio expirar       expira reservas vencidas manualmente (o servidor já faz isso sozinho)
"""
import argparse
import sys


# RNF-07: execução com um comando. RF-43: "python -m rastreio demo". RF-38: "python -m rastreio auditoria".
def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m rastreio", description="Rastreio Reciclável (protótipo acadêmico)")
    parser.add_argument("comando", nargs="?", default="executar",
                        choices=["executar", "demo", "auditoria", "expirar"])
    parser.add_argument("--porta", type=int, default=5000)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args(argv)

    from .app import criar_app
    from .db import conectar

    if args.comando == "executar":
        app = criar_app()
        print(f"Rastreio Reciclável em http://{args.host}:{args.porta}  (Ctrl+C para encerrar)")
        app.run(host=args.host, port=args.porta, debug=False, use_reloader=False, threaded=True)
        return 0

    app = criar_app({"EXPIRACAO_AUTOMATICA": False})
    con = conectar(app.config["BANCO"])
    try:
        if args.comando == "demo":
            from .demo import carregar
            carregar(con)
        elif args.comando == "auditoria":
            from .servicos.auditoria import verificar_cadeia
            r = verificar_cadeia(con)
            if r["ok"]:
                print(f"Trilha íntegra: {r['total']} evento(s) conferido(s).")
            else:
                print(f"Trilha INCONSISTENTE. Primeiro evento inconsistente: nº {r['primeiro_inconsistente']}. "
                      f"{r['motivo']}")
                return 1
        elif args.comando == "expirar":
            from .servicos.comercio import expirar_reservas
            print(f"{expirar_reservas(con)} reserva(s) expirada(s).")
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
