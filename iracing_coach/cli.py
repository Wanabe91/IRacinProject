"""Командная строка: импорт телеметрии, пересчёт анализа, сводка."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import db, ingest
from . import settings as app_settings
from .traces import DEFAULT_TRACE_DIR


def _use_utf8() -> None:
    """Консоль Windows по умолчанию в cp1252 и падает на кириллице."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def cmd_import(args: argparse.Namespace) -> int:
    conn = db.connect(args.db)
    # Без явного пути берём папку телеметрии из настроек (её задаёт страница
    # настроек), а не только зашитый домашний путь.
    source = Path(args.path) if args.path else app_settings.telemetry_dir()
    results = (
        [ingest.import_file(conn, source, args.traces)]
        if source.is_file()
        else ingest.import_directory(conn, source, args.traces)
    )
    imported = [r for r in results if not r.skipped]
    skipped = [r for r in results if r.skipped]

    for result in results:
        mark = "+" if not result.skipped else "."
        detail = f"{result.laps_imported} кругов" if not result.skipped else result.reason
        print(f" {mark} {result.path.name:<46} {detail}")
    print(f"\nимпортировано файлов: {len(imported)}, пропущено: {len(skipped)}")
    print(f"кругов добавлено: {sum(r.laps_imported for r in imported)}")

    if imported or args.force_analyse:
        stats = ingest.analyse(conn)
        print(
            f"анализ: трасс {stats['tracks']}, кругов {stats['laps']},"
            f" подсказок {stats['findings']}"
        )
    conn.close()
    return 0


def cmd_analyse(args: argparse.Namespace) -> int:
    conn = db.connect(args.db)
    stats = ingest.analyse(conn)
    print(f"трасс {stats['tracks']}, кругов {stats['laps']}, подсказок {stats['findings']}")
    conn.close()
    return 0


def cmd_reparse(args: argparse.Namespace) -> int:
    conn = db.connect(args.db)
    results = ingest.reparse(conn, args.traces)
    for result in results:
        mark = "." if result.skipped else "+"
        detail = (
            result.reason
            if result.skipped
            else f"сетап {result.setup_params}, трассировок {result.traces_rewritten}"
        )
        print(f" {mark} {result.path.name:<46} {detail}")
    done = [r for r in results if not r.skipped]
    skipped = [r for r in results if r.skipped]
    print(f"\nперечитано сессий: {len(done)}, пропущено: {len(skipped)}")
    conn.close()
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    conn = db.connect(args.db)
    rows = conn.execute(
        "SELECT t.display_name AS track, c.screen_name AS car,"
        " COUNT(*) AS laps,"
        " SUM(l.is_clean) AS clean,"
        " MIN(CASE WHEN l.is_clean THEN l.lap_time END) AS best"
        " FROM laps l"
        " JOIN sessions s ON s.id = l.session_id"
        " JOIN tracks t ON t.id = s.track_id"
        " JOIN cars c ON c.id = s.car_id"
        " GROUP BY t.id, c.id ORDER BY t.display_name, c.screen_name"
    ).fetchall()

    if not rows:
        print("база пуста — запусти сначала import")
        conn.close()
        return 0

    print(f"{'трасса':<32} {'машина':<24} {'кругов':>7} {'чистых':>7} {'лучший':>10}")
    for row in rows:
        best = f"{row['best']:.3f}" if row["best"] else "—"
        print(
            f"{row['track'][:31]:<32} {row['car'][:23]:<24}"
            f" {row['laps']:>7} {row['clean'] or 0:>7} {best:>10}"
        )

    # Повороты размечены на трасса+машина, поэтому у трассы с двумя машинами
    # строк вдвое больше; для сводки считаем различные номера поворотов.
    turns = conn.execute(
        "SELECT t.display_name AS track, t.num_turns AS declared,"
        " COUNT(DISTINCT tu.turn_no) AS detected FROM tracks t"
        " LEFT JOIN turns tu ON tu.track_id = t.id GROUP BY t.id"
    ).fetchall()
    print()
    for row in turns:
        mark = "OK" if row["detected"] == row["declared"] else "расхождение"
        print(
            f"{row['track'][:31]:<32} поворотов размечено {row['detected']}"
            f" из {row['declared']} по данным сима — {mark}"
        )
    conn.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="iracing_coach", description=__doc__)
    parser.add_argument("--db", default=str(db.DEFAULT_DB_PATH), help="путь к базе")
    parser.add_argument("--traces", default=str(DEFAULT_TRACE_DIR), help="папка трассировок")
    sub = parser.add_subparsers(dest="command", required=True)

    importer = sub.add_parser("import", help="импортировать .ibt (файл или папку)")
    # Без аргумента путь берётся из настроек (папка телеметрии), см. cmd_import.
    importer.add_argument("path", nargs="?", default=None)
    importer.add_argument(
        "--force-analyse", action="store_true", help="пересчитать анализ даже без новых файлов"
    )
    importer.set_defaults(func=cmd_import)

    analyser = sub.add_parser("analyse", help="пересчитать повороты, эталоны и подсказки")
    analyser.set_defaults(func=cmd_analyse)

    reparser = sub.add_parser(
        "reparse", help="перечитать .ibt сессий: сетап и трассировки с новыми каналами"
    )
    reparser.set_defaults(func=cmd_reparse)

    stats = sub.add_parser("stats", help="что накоплено в базе")
    stats.set_defaults(func=cmd_stats)
    return parser


def main(argv: list[str] | None = None) -> int:
    _use_utf8()
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except db.SchemaError as exc:
        # Схема базы — не то, на чём полезен traceback: тут нужно понятное
        # «что случилось и что делать», а сама база осталась нетронутой.
        print(f"ошибка схемы базы: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
