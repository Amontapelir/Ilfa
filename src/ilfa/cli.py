"""Команды: ingest, build, recommend, demo, report, serve."""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from ilfa import config
from ilfa.db import connect
from ilfa.ingest.loader import ingest
from ilfa.pipeline import quality_report, run_build, run_recommend


def cmd_ingest(args: argparse.Namespace) -> int:
    """Загружает новые .xls из inbox в raw."""
    con = connect()
    r = ingest(con, Path(args.inbox) if args.inbox else None)
    print(f"найдено файлов: {r.total}, загружено: {r.loaded}, пропущено (уже были): {r.skipped}, ошибок: {r.failed}")
    for line in r.errors[:20]:
        print("  ошибка:", line)
    return 1 if r.failed else 0


def cmd_build(args: argparse.Namespace) -> int:
    """Очистка, признаки, сегменты, LTV, витрины."""
    con = connect()
    as_of = date.fromisoformat(args.as_of) if args.as_of else None
    rep, as_of = run_build(con, as_of)
    print(f"дата расчёта: {as_of}; визитов: {rep.visits}, строк услуг: {rep.lines}, пациентов: {rep.patients}, "
          f"в карантине: {rep.quarantined}, заменено исправленных: {rep.superseded}, конфликтов пола: {rep.gender_conflicts}")
    return 0


def cmd_recommend(args: argparse.Namespace) -> int:
    """Строит очередь рекомендаций."""
    res = run_recommend(connect(), demo_consent=args.demo_consent)
    print(f"рекомендаций создано: {res['created']}" + (" (демо: согласие считается данным)" if args.demo_consent else ""))
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    """Весь путь на синтетических данных: ingest → build → recommend."""
    args.inbox, args.as_of, args.demo_consent = str(config.sample_dir()), None, True
    if not any(config.sample_dir().glob("*.xls")):
        print("Нет data/sample/*.xls: сначала `python scripts/make_sample.py`", file=sys.stderr)
        return 2
    return cmd_ingest(args) or cmd_build(args) or cmd_recommend(args)


def cmd_report(_: argparse.Namespace) -> int:
    """Печатает отчёт о качестве данных."""
    for key, value in quality_report(connect()).items():
        print(f"{key}: {value}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    """Запускает API."""
    import uvicorn
    uvicorn.run("ilfa.api.main:app", host=args.host, port=args.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    """Точка входа `ilfa`."""
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="ilfa", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ingest", help=cmd_ingest.__doc__)
    p.add_argument("--inbox")
    p.set_defaults(func=cmd_ingest)
    p = sub.add_parser("build", help=cmd_build.__doc__)
    p.add_argument("--as-of", help="дата расчёта ГГГГ-ММ-ДД, по умолчанию последний визит")
    p.set_defaults(func=cmd_build)
    p = sub.add_parser("recommend", help=cmd_recommend.__doc__)
    p.add_argument("--demo-consent", action="store_true", help="только для синтетики: считать согласие данным")
    p.set_defaults(func=cmd_recommend)
    sub.add_parser("demo", help=cmd_demo.__doc__).set_defaults(func=cmd_demo)
    sub.add_parser("report", help=cmd_report.__doc__).set_defaults(func=cmd_report)
    p = sub.add_parser("serve", help=cmd_serve.__doc__)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8010)
    p.set_defaults(func=cmd_serve)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
