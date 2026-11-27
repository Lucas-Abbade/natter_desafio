import os
from pathlib import Path
import sys

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv

PASTA_BASE = Path(__file__).resolve().parent
PASTA_DADOS = PASTA_BASE / "dados"
DADOS_MESTRES = {"NCM_SH.csv", "PAIS.csv", "UF_MUN.csv"}


def chave_s3(nome_arquivo: str, prefixo_base: str) -> str | None:
    if nome_arquivo in DADOS_MESTRES:
        subpasta = "dados_mestres"
    elif nome_arquivo.startswith("EXP_") and nome_arquivo.endswith("_MUN.csv"):
        subpasta = "exportacoes"
    elif nome_arquivo.startswith("IMP_") and nome_arquivo.endswith("_MUN.csv"):
        subpasta = "importacoes"
    else:
        return None
    return f"{prefixo_base}/{subpasta}/{nome_arquivo}"


def main() -> None:
    assert chave_s3("EXP_2010_MUN.csv", "prefixo") == "prefixo/exportacoes/EXP_2010_MUN.csv"
    assert chave_s3("IMP_2026_MUN.csv", "prefixo") == "prefixo/importacoes/IMP_2026_MUN.csv"
    assert chave_s3("PAIS.csv", "prefixo") == "prefixo/dados_mestres/PAIS.csv"

    load_dotenv(PASTA_BASE / ".env")
    bucket = os.getenv("AWS_S3_BUCKET", "").strip()
    prefixo_base = os.getenv("AWS_S3_PREFIX", "").strip().strip("/")

    arquivos = [
        (caminho, destino)
        for caminho in sorted(PASTA_DADOS.glob("*.csv"))
        if (destino := chave_s3(caminho.name, prefixo_base)) is not None
    ]
    if not arquivos:
        sys.exit(f"[ERRO] Nenhum CSV válido encontrado em {PASTA_DADOS}")

    sessao = boto3.Session(region_name=os.getenv("AWS_DEFAULT_REGION") or None)
    
    s3 = sessao.client("s3")

    # shortcut: reenvia todos os CSVs sem checar HeadObject, evita depender de permissão s3:ListBucket/s3:GetObject
    falhas = []
    for i, (caminho, destino) in enumerate(arquivos, 1):
        # Trava de segurança: garante escrita exclusiva dentro do prefixo configurado
        assert destino.startswith(f"{prefixo_base}/"), f"Prefixo inválido: {destino}"
        print(f"[{i}/{len(arquivos)}] Enviando {caminho.name} -> s3://{bucket}/{destino}")
        try:
            s3.upload_file(str(caminho), bucket, destino)
        except (BotoCoreError, ClientError, OSError) as exc:
            print(f"[ERRO] {caminho.name}: {exc}", file=sys.stderr)
            falhas.append(caminho.name)

    if falhas:
        print(f"\nConcluído com {len(falhas)} falha(s): {', '.join(falhas)}", file=sys.stderr)
        sys.exit(1)
    print(f"\nTodos os {len(arquivos)} arquivos foram enviados com sucesso.")


if __name__ == "__main__":
    main()
