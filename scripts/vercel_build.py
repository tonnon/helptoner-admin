"""Etapa de build da Vercel. A Vercel roda o collectstatic sozinha; aqui só se migra o banco.

A Vercel publica a cada push (decisão 29): a `main` vai para a produção e as outras branches viram
prévias. O build migra o banco do ambiente antes de a versão nova entrar no ar; se o migrate
falhar, o build falha e a versão anterior continua no ar.
"""

import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

AMBIENTES_QUE_MIGRAM = ("preview", "production")


def main(env: Mapping[str, str], rodar=subprocess.run) -> None:
    if env.get("VERCEL_ENV") not in AMBIENTES_QUE_MIGRAM:
        return
    ambiente = dict(env)
    # O migrate usa a conexão direta (sem pooler), se houver.
    ambiente["DATABASE_URL"] = env.get("DATABASE_URL_DIRETA") or env["DATABASE_URL"]
    rodar(
        [sys.executable, "manage.py", "migrate", "--noinput"],
        env=ambiente,
        check=True,
        cwd=Path(__file__).resolve().parents[1],
    )


if __name__ == "__main__":
    main(os.environ)
