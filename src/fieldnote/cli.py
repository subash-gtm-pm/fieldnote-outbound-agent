"""Command line for the offline demo, the eval gate, batch CSV, and the API."""

import argparse
import json
from pathlib import Path

from fieldnote import __version__
from fieldnote.catalog import load_csv, write_csv
from fieldnote.config import Settings
from fieldnote.present import to_public_dict
from fieldnote.service import (
    append_clay_outbox,
    csv_rows,
    format_scorecard,
    research_prospect,
    run_scorecard,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fieldnote",
        description="Source-cited research briefs and cold emails. Demo and eval stay offline.",
    )
    parser.add_argument("--version", action="version", version=f"fieldnote {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="Run the fictional fixture set offline and print the scorecard.")
    demo.add_argument("--output-dir", default="build")

    evaluate = sub.add_parser("eval", help="Run the offline eval gate.")
    evaluate.add_argument("--fail-under", type=float, default=None)
    evaluate.add_argument(
        "--allow-live",
        action="store_true",
        help="Do not force mock mode. Refuses to be the default because CI must not call vendors.",
    )

    research = sub.add_parser("research", help="Read a prospect CSV and write a result CSV.")
    research.add_argument("--input", required=True, type=Path)
    research.add_argument("--output", required=True, type=Path)
    research.add_argument(
        "--live",
        action="store_true",
        help="Allow live HTTP. Requires FIELDNOTE_DATA_MODE-compatible keys in the environment.",
    )

    serve = sub.add_parser("serve", help="Serve the Clay HTTP API.")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8741)
    serve.add_argument("--live", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "demo":
        return _demo(Path(args.output_dir))
    if args.command == "eval":
        return _eval(fail_under=args.fail_under, allow_live=args.allow_live)
    if args.command == "research":
        return _research(args.input, args.output, live=args.live)
    if args.command == "serve":
        return _serve(args.host, args.port, live=args.live)
    return 2


def _demo(output_dir: Path) -> int:
    settings = Settings(_env_file=None).force_offline()
    card, results = run_scorecard(settings)
    output_dir.mkdir(parents=True, exist_ok=True)
    by_id = {result.prospect.prospect_id: result for result in results}
    featured = by_id["avery-chen"]
    report = {
        "disclaimer": featured.disclaimer,
        "mode": "offline-mock",
        "synthetic": True,
        "scorecard": card.model_dump(),
        "featured_prospect_id": "avery-chen",
        "featured": to_public_dict(featured),
    }
    (output_dir / "demo_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    write_csv(output_dir / "demo_out.csv", csv_rows(results))
    outbox = output_dir / "clay_outbox.jsonl"
    if outbox.exists():
        outbox.unlink()
    for result in results:
        append_clay_outbox(result, outbox)
    print(format_scorecard(card))
    print("Featured fictional prospect: Avery Chen")
    print(f"Subject: {featured.draft.subject}")
    print(featured.draft.body)
    print(f"Wrote {output_dir / 'demo_report.json'}")
    return 0 if card.gate_passed else 1


def _eval(*, fail_under: float | None, allow_live: bool) -> int:
    settings = Settings(_env_file=None)
    if not allow_live:
        settings = settings.force_offline()
    if fail_under is not None:
        settings = settings.model_copy(update={"eval_fail_under": fail_under})
    card, _results = run_scorecard(settings)
    print(format_scorecard(card))
    return 0 if card.gate_passed else 1


def _research(input_path: Path, output_path: Path, *, live: bool) -> int:
    settings = Settings(_env_file=None)
    settings = settings if live else settings.force_offline()
    if live:
        settings = settings.model_copy(update={"data_mode": "live"})
    prospects = load_csv(input_path)
    results = [research_prospect(prospect, settings) for prospect in prospects]
    write_csv(output_path, csv_rows(results))
    print(f"Wrote {len(results)} rows to {output_path}")
    return 0


def _serve(host: str, port: int, *, live: bool) -> int:
    import uvicorn

    from fieldnote.api import create_app

    settings = Settings(_env_file=None)
    settings = settings.model_copy(update={"data_mode": "live"}) if live else settings.force_offline()
    uvicorn.run(create_app(settings), host=host, port=port)
    return 0
