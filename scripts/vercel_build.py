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
    # O migrate usa a conexão direta (sem pooler), se houver.
    conexao = env.get("DATABASE_URL_DIRETA") or env.get("DATABASE_URL")
    if not conexao:
        raise SystemExit(
            f"Falta a variável DATABASE_URL no ambiente {env['VERCEL_ENV'].capitalize()} da "
            "Vercel (Settings → Environment Variables). Sem ela, o build não migra o banco."
        )
    ambiente = dict(env)
    ambiente["DATABASE_URL"] = conexao
    # O manage.py cai nas configurações locais, que não rodam na Vercel.
    ambiente.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.producao")
    rodar(
        [sys.executable, "manage.py", "migrate", "--noinput"],
        env=ambiente,
        check=True,
        cwd=Path(__file__).resolve().parents[1],
    )


if __name__ == "__main__":
    main(os.environ)
