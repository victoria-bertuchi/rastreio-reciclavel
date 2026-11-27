"""Verificação opcional em navegador real (Chrome headless via Playwright). NÃO faz parte da suíte pytest.

Uso (requer `pip install playwright` e Google Chrome instalado):
    python scripts/verificacao_navegador.py [pasta_para_capturas]

O script cria um banco temporário com os dados de demonstração, sobe o servidor em uma porta livre e:
  * mede se há rolagem horizontal em 360 px e em 1280 px nas principais telas (RNF-05);
  * confere se o peso líquido é exibido em tempo real no formulário de lote (RF-10);
  * confere se o primeiro Tab leva ao link "Pular para o conteúdo" (navegação por teclado);
  * calcula a razão de contraste das cores principais do CSS (WCAG 2.1 AA: >= 4,5:1);
  * salva capturas de tela.
Ele não substitui uma auditoria de acessibilidade completa nem testes em Firefox.
"""
import os
import socket
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playwright.sync_api import sync_playwright  # noqa: E402

from rastreio.app import criar_app  # noqa: E402
from rastreio.db import conectar  # noqa: E402
from rastreio.demo import SENHA_DEMO, carregar  # noqa: E402


def porta_livre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def luminancia(hexa):
    r, g, b = (int(hexa[i:i + 2], 16) / 255 for i in (1, 3, 5))
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in (r, g, b)]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contraste(a, b):
    la, lb = sorted((luminancia(a), luminancia(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


PARES = [("texto sobre fundo", "#1a1a1a", "#f7f7f5"), ("botão (branco sobre verde)", "#ffffff", "#1b5e20"),
         ("link", "#0b4f9c", "#ffffff"), ("erro", "#b00020", "#ffffff"), ("mensagem de erro", "#6d0014", "#fdecee"),
         ("aviso", "#6b4e00", "#fff4d6"), ("texto de ajuda", "#4a4a4a", "#ffffff"),
         ("estado publicado", "#0b3d7a", "#e3eefc"), ("estado homologado", "#1b5e20", "#e8f5e9")]


def main():
    capturas = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="capturas-"))
    capturas.mkdir(parents=True, exist_ok=True)
    pasta = tempfile.mkdtemp(prefix="rastreio-nav-")
    app = criar_app({"PASTA_DADOS": pasta})
    con = conectar(app.config["BANCO"])
    carregar(con, saida=lambda *_: None)
    con.close()
    porta = porta_livre()
    threading.Thread(target=lambda: app.run(port=porta, use_reloader=False, threaded=True), daemon=True).start()
    base = f"http://127.0.0.1:{porta}"
    falhas = []

    print("Contraste (WCAG AA exige 4,5:1 para texto normal):")
    for nome, frente, fundo in PARES:
        r = contraste(frente, fundo)
        print(f"  {nome}: {r:.2f}:1 {'OK' if r >= 4.5 else 'FALHA'}")
        if r < 4.5:
            falhas.append(f"contraste {nome}")

    with sync_playwright() as p:
        navegador = p.chromium.launch(channel="chrome", headless=True)
        for largura in (360, 1280):
            pagina = navegador.new_page(viewport={"width": largura, "height": 800}, locale="pt-BR")
            pagina.goto(base + "/entrar")
            pagina.keyboard.press("Tab")
            foco = pagina.evaluate("document.activeElement.textContent.trim()")
            if foco != "Pular para o conteúdo":
                falhas.append(f"{largura}px: primeiro Tab foi para '{foco}'")
            pagina.fill("#f-email", "operador.curitiba@rastreio.demo")
            pagina.fill("#f-senha", SENHA_DEMO)
            pagina.click("button[type=submit]")
            for url in ("/painel", "/lotes", "/lotes/novo", "/lotes/1", "/vitrine", "/reservas", "/comprovantes",
                        "/notificacoes", "/consulta"):
                pagina.goto(base + url)
                excesso = pagina.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                nome = url.strip("/").replace("/", "_") or "inicio"
                pagina.screenshot(path=str(capturas / f"{largura}px_{nome}.png"), full_page=True)
                status = "OK" if excesso <= 0 else f"rolagem horizontal de {excesso}px na página"
                print(f"{largura}px {url}: {status}")
                if excesso > 0:
                    falhas.append(f"{largura}px {url}: {status}")
            pagina.goto(base + "/lotes/novo")
            pagina.fill("#f-peso_bruto", "1.000,000")
            pagina.fill("#f-rejeito", "400")
            texto = pagina.text_content("#peso-liquido output")
            print(f"{largura}px peso líquido em tempo real: '{texto}'")
            if "600,000 kg" not in texto or "acima do limite" not in texto:
                falhas.append(f"{largura}px: peso líquido em tempo real não atualizou ({texto})")
            pagina.close()
        navegador.close()
    print(f"Capturas em {capturas}")
    if falhas:
        print("FALHAS:\n  " + "\n  ".join(falhas))
        return 1
    print("Nenhuma falha encontrada nas verificações automatizadas em navegador.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
