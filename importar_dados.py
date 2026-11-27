from pathlib import Path
import shutil
import subprocess
import sys

BASE_MUN = "https://balanca.mdic.gov.br/balanca/bd/comexstat-bd/mun"
BASE_TABELAS = "https://balanca.mdic.gov.br/balanca/bd/tabelas"
ANOS = range(2010, 2027)
TABELAS_AUX = ("NCM_SH.csv", "PAIS.csv", "UF_MUN.csv")
DESTINO = Path(__file__).resolve().parent / "dados"
CURL = shutil.which("curl.exe") or shutil.which("curl")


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
    if not CURL:
        raise RuntimeError("curl não encontrado no sistema")

    tmp = destino.with_suffix(destino.suffix + ".part")
    try:
        # Usa o curl nativo do Windows (Schannel) para validar a cadeia SSL ICP-Brasil do MDIC.
        subprocess.run(
            [CURL, "-fsSL", "--retry", "3", "--connect-timeout", "30", "-A", "Mozilla/5.0", "-o", str(tmp), url],
            check=True,
        )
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
        except (subprocess.CalledProcessError, OSError, ValueError, RuntimeError) as exc:
            print(f"[ERRO] {nome}: {exc}", file=sys.stderr)
            falhas.append(nome)

    if falhas:
        print(f"\nConcluído com {len(falhas)} falha(s): {', '.join(falhas)}", file=sys.stderr)
        sys.exit(1)
    print("\nTodos os arquivos foram baixados com sucesso.")


if __name__ == "__main__":
    main()
