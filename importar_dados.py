from functools import cache
from pathlib import Path
import shutil
import ssl
import sys
import urllib.error
import urllib.request

BASE_MUN = "https://balanca.mdic.gov.br/balanca/bd/comexstat-bd/mun"
BASE_TABELAS = "https://balanca.mdic.gov.br/balanca/bd/tabelas"
CA_INTERMEDIARIA_MDIC = "https://secure.globalsign.com/cacert/acserproar46ovtlsca2025.crt"
ANOS = range(2010, 2027)
TABELAS_AUX = ("NCM_SH.csv", "PAIS.csv", "UF_MUN.csv")
DESTINO = Path(__file__).resolve().parent / "dados"


@cache
def contexto_ssl() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    # O servidor do MDIC omite o certificado intermediário SERPRO/GlobalSign no handshake TLS.
    with urllib.request.urlopen(CA_INTERMEDIARIA_MDIC, context=ctx, timeout=15) as resp:
        ctx.load_verify_locations(cadata=ssl.DER_cert_to_PEM_cert(resp.read()))
    return ctx


def listar_arquivos() -> list[tuple[str, str]]:
    arquivos = [
        (f"{fluxo}_{ano}_MUN.csv", f"{BASE_MUN}/{fluxo}_{ano}_MUN.csv")
        for ano in ANOS
        for fluxo in ("EXP", "IMP")
    ]
    arquivos.extend((nome, f"{BASE_TABELAS}/{nome}") for nome in TABELAS_AUX)
    return arquivos


def baixar(url: str, destino: Path) -> None:
    if destino.exists() and destino.stat().st_size > 0:  # pula o download se o arquivo já existe
        print(f"[PULADO] {destino.name} já existe.")
        return

    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    tmp = destino.with_suffix(destino.suffix + ".part")
    try:
        with urllib.request.urlopen(req, context=contexto_ssl(), timeout=120) as resp, tmp.open("wb") as out:
            shutil.copyfileobj(resp, out, length=1024 * 1024)
        if tmp.stat().st_size == 0:
            raise ValueError("arquivo vazio recebido")
        tmp.replace(destino)
        print(f"[OK] {destino.name} ({destino.stat().st_size / (1024 * 1024):.2f} MB)")
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def main() -> None:
    arquivos = listar_arquivos()
    assert len(arquivos) == 37 and arquivos[0][0] == "EXP_2010_MUN.csv" and arquivos[-1][0] == "UF_MUN.csv"
    DESTINO.mkdir(parents=True, exist_ok=True)

    falhas = []
    for i, (nome, url) in enumerate(arquivos, 1):
        print(f"[{i}/{len(arquivos)}] Baixando {nome}...")
        try:
            baixar(url, DESTINO / nome)
        except (urllib.error.URLError, ssl.SSLError, OSError, ValueError) as exc:
            print(f"[ERRO] {nome}: {exc}", file=sys.stderr)
            falhas.append(nome)

    if falhas:
        print(f"\nConcluído com {len(falhas)} falha(s): {', '.join(falhas)}", file=sys.stderr)
        sys.exit(1)
    print("\nTodos os arquivos foram baixados com sucesso.")


if __name__ == "__main__":
    main()
