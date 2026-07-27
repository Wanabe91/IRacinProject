"""Командная строка: импорт телеметрии, пересчёт анализа, сводка."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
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


def cmd_engineer(args: argparse.Namespace) -> int:
    """Разбор сессии инженером по сетапу: досье → диалог с моделью → сохранение.

    Пишущий путь (как и импорт), поэтому сохраняет тред и сообщения — это те же
    данные, из которых `journal.export` собирает датасет для будущего обучения.
    Ленивый импорт ИИ-слоя: без этой команды SDK-провайдеры не нужны.
    """
    from .ai import config as ai_config, dossier as ai_dossier, engineer, store
    from .ai.facts import FactsError, SessionFacts
    from .ai.provider import ProviderError

    cfg = ai_config.load()
    if cfg is None:
        print("ИИ-инженер не настроен: создай ai.toml (см. ai.example.toml)", file=sys.stderr)
        return 2
    try:
        provider = ai_config.build_provider(cfg)
    except ProviderError as exc:
        print(f"провайдер ИИ недоступен: {exc}", file=sys.stderr)
        return 2

    conn = db.connect(args.db)
    try:
        try:
            facts = SessionFacts(conn, args.session_id)
            doss = ai_dossier.build(facts)
        except FactsError as exc:
            print(f"не могу разобрать сессию {args.session_id}: {exc}", file=sys.stderr)
            return 2
        thread_id = store.create_thread(
            conn, args.session_id, provider.name, provider.model, doss
        )
        final = None
        for event in engineer.run(
            provider, facts, ai_dossier.render(doss), args.question, cfg.max_tool_rounds
        ):
            if isinstance(event, engineer.Say):
                print(event.text, end="", flush=True)
            elif isinstance(event, engineer.ToolInvoked):
                print(f"\n  · {event.name}({event.arguments})", file=sys.stderr)
            elif isinstance(event, engineer.Truncated):
                print(f"\n  · достигнут потолок раундов ({event.rounds})", file=sys.stderr)
            elif isinstance(event, engineer.Done):
                final = event
        print()
        if final is not None:
            store.save_messages(conn, thread_id, final.messages)
        print(f"тред {thread_id} сохранён", file=sys.stderr)
    finally:
        conn.close()
    return 0


def cmd_live(args: argparse.Namespace) -> int:
    """Живой стратег headless: гоняет тот же движок, печатает подсказки в stdout.

    `--replay <path.ibt>` проигрывает файл (разработка/демо без сима); без него —
    живой сим через IrsdkSource. Account-free, как весь локальный CLI. Голос
    подключится позже тем же AdviceChannel.
    """
    from .realtime import source as live_source
    from .realtime.engine import Engine

    if args.replay:
        src = live_source.ReplaySource(args.replay, interval_s=args.interval)
    else:
        src = live_source.IrsdkSource()
        if not src.connected():
            print("сим не запущен — нечего слушать (или укажи --replay)", file=sys.stderr)
            return 1

    advisor = None
    if args.advisor:
        from .ai import config as ai_config
        from .ai.provider import ProviderError
        from .realtime.advisor import Advisor

        try:
            cfg = ai_config.load()
            if cfg is not None:
                advisor = Advisor(ai_config.build_provider(cfg))
            else:
                print("провайдер не настроен (ai.toml) — иду на шаблонах", file=sys.stderr)
        except ProviderError as exc:
            print(f"провайдер недоступен ({exc}) — иду на шаблонах", file=sys.stderr)

    cfg_s = app_settings.load()
    eng = Engine(
        src,
        advisor=advisor,
        avg_laps=cfg_s.live_fuel_avg_laps,
        margin_laps=cfg_s.live_fuel_margin_laps,
    )
    sub = eng.subscribe()
    eng.start()
    while True:
        try:
            frame = sub.get(timeout=5.0)
        except Exception:  # noqa: BLE001 — таймаут очереди: живой поток мог замолчать
            if eng.finished:
                break
            continue
        if frame["type"] == "telemetry":
            # `laps_remain` — None в сессии без лимита кругов; печатать «None»
            # честнее заменить прочерком, а не выдумывать число.
            remain = frame["laps_remain"]
            print(
                f"топливо {frame['fuel']:.1f} л | круг {frame['lap_completed']}"
                f" | осталось {'—' if remain is None else f'{remain:.0f}'}"
                f" | последний {frame['last_lap_time']:.3f}"
            )
        elif frame["type"] == "advice":
            print(f"  » {frame['text']}")
        elif frame["type"] == "status" and frame.get("phase") == "disconnected":
            # Живой источник отвалился; движок сам поднимется. Молчать нельзя —
            # иначе команда выглядит зависшей.
            print("связь с симом потеряна — жду переподключения", file=sys.stderr)
        elif frame["type"] == "status" and frame.get("phase") == "finished":
            print("стинт завершён")
            break
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    """Синхронизация онлайн-кэша: каталоги, ассеты, профиль пилота.

    Пишущий путь — мигрирует базу штатно. Вход — через refresh-токен (`auth.client`),
    пароль CLI не касается. Нет учётки → инструкция и код 2; нет сети / refresh не
    прошёл → код 1, кэш не тронут.
    """
    from .webdata import auth as webdata_auth, sync as webdata_sync

    live = webdata_auth.client()
    if live is None:
        if not webdata_auth.has_credentials():
            print("нет учётки iRacing: войди через дашборд", file=sys.stderr)
            return 2
        print("iRacing недоступен — синхронизация пропущена", file=sys.stderr)
        return 1

    result = webdata_sync.sync(live, db_path=args.db)
    print(
        f"машин {result.cars} (связано {result.matched_cars}),"
        f" трасс {result.tracks} (связано {result.matched_tracks}),"
        f" профиль {'да' if result.profile else 'нет'}"
    )
    return 0


def cmd_gen_types(args: argparse.Namespace) -> int:
    """Перегенерировать `web/api-types.d.ts` из pydantic Response-моделей.

    Этап 2 плана web-typesafety. Самописный рендерер `iracing_coach.codegen`
    обходит `api_models` (без внешних CLI типа `json2ts` — uv-only инвариант),
    рендерит `.d.ts` и пишет по умолчанию в `web/api-types.d.ts`. Файл
    коммитится; расхождение с тестом `tests/test_codegen.py` без перегенерации
    падает.
    """
    from .codegen import DEFAULT_OUTPUT, generate

    out = generate(Path(args.output) if args.output else DEFAULT_OUTPUT)
    print(f"типы обновлены: {out}")
    return 0


def _refresh_expiry_line(settings: app_settings.AppSettings) -> str | None:
    """Строка-предупреждение о сроке жизни refresh-токена iRacing, если он известен.

    Регистрация новых OAuth-приложений iRacing заморожена (см. CLAUDE.md/README):
    когда этот срок пройдёт (или придёт `invalid_grant`), повторный вход
    невозможен без валидного приложения — стоит видеть дедлайн заранее. Если
    срока нет (входа не было или iRacing его не прислал) — молчим."""
    if not settings.iracing_refresh_expires_at:
        return None
    try:
        expires_at = datetime.fromisoformat(settings.iracing_refresh_expires_at)
    except ValueError:
        return None
    if expires_at.tzinfo is None:
        # Наивная дата — битые/неожиданные данные, деградируем молча, а не падаем
        # на сравнении aware/naive ниже (TypeError).
        return None
    when = expires_at.strftime("%Y-%m-%d %H:%M UTC")
    if expires_at <= datetime.now(timezone.utc):
        return (f"внимание: online-доступ к iRacing истёк {when} — вход по паролю "
                f"невозможен без валидного OAuth-приложения (регистрация новых заморожена)")
    return f"online-доступ к iRacing (refresh-токен) действителен до {when}"


def cmd_stats(args: argparse.Namespace) -> int:
    conn = db.connect(args.db)

    expiry_line = _refresh_expiry_line(app_settings.load())
    if expiry_line:
        print(expiry_line)
        print()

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

    syncer = sub.add_parser("sync", help="синхронизировать онлайн-кэш iRacing (нужна учётка)")
    syncer.set_defaults(func=cmd_sync)

    gen = sub.add_parser(
        "gen-types",
        help="перегенерировать web/api-types.d.ts из pydantic Response-моделей",
    )
    gen.add_argument(
        "--output", default=None,
        help="путь к .d.ts (по умолчанию web/api-types.d.ts рядом с репозиторием)",
    )
    gen.set_defaults(func=cmd_gen_types)

    eng = sub.add_parser("engineer", help="разбор сессии инженером по сетапу (нужен ai.toml)")
    eng.add_argument("session_id", type=int, help="id сессии (см. дашборд или базу)")
    eng.add_argument(
        "-q", "--question", default=None,
        help="конкретный вопрос инженеру; без него — общий разбор машины",
    )
    eng.set_defaults(func=cmd_engineer)

    live = sub.add_parser("live", help="живой топливный стратег (сим или --replay)")
    live.add_argument("--replay", default=None, help="проиграть .ibt вместо живого сима")
    live.add_argument(
        "--interval", type=float, default=0.0,
        help="пауза между кадрами реплея, с (0 — максимально быстро)",
    )
    live.add_argument(
        "--advisor", action="store_true",
        help="озвучивать подсказки LLM (нужен ai.toml); без флага — шаблоны",
    )
    live.set_defaults(func=cmd_live)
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
