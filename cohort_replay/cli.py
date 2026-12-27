"""Command-line entry points for the import, verification and demo."""

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import uvicorn
from pydantic import ValidationError

from .api import create_app
from .fixtures import demonstrate_bad_inputs, replay, write_demo_csvs
from .ingest import IngestError, ingest
from .queries import OFFICIAL, count_patients, query_from_json, receipt
from .release import release_count
from .review import review_dataset, verify_source_mutations


def _serve(app, options):
    uvicorn.run(app, host="127.0.0.1", port=options.port, access_log=False)


def _parser():
    parser = argparse.ArgumentParser(prog="cohort-replay")
    commands = parser.add_subparsers(dest="command", required=True)
    load = commands.add_parser("ingest", help="Validate four CSVs and publish a local database")
    load.add_argument("--data-dir", type=Path, required=True)
    load.add_argument("--db", type=Path, required=True)
    review = commands.add_parser("review", help="Import a folder or ZIP, independently verify and release the official result")
    review.add_argument("--input", type=Path, required=True)
    review.add_argument("--db", type=Path, required=True)
    for importer in (load, review):
        importer.add_argument("--shift-dates", action="store_true", help="Shift each patient's dates consistently")
    verify = commands.add_parser("verify", help="Run the official preset or a saved typed definition")
    verify.add_argument("--db", type=Path, required=True)
    verify.add_argument("--query-file", type=Path)
    serve = commands.add_parser("serve", help="Open the local app with an imported snapshot")
    serve.add_argument("--db", type=Path, required=True)
    serve.add_argument("--port", type=int, default=8000)
    demo = commands.add_parser("demo", help="Open the local app with invented fixture data")
    demo.add_argument("--port", type=int, default=8000)
    checks = commands.add_parser("check-fixtures", help="Run the rule replay and malformed input cases")
    checks.add_argument("--input", type=Path, help="Derive the malformed cases from a local CSV folder or ZIP")
    return parser


def main():
    options = _parser().parse_args()
    try:
        if options.command == "ingest":
            result = ingest(options.data_dir, options.db, shift_dates=options.shift_dates)
        elif options.command == "review":
            result = review_dataset(options.input, options.db, shift_dates=options.shift_dates)
        elif options.command == "check-fixtures":
            bad_inputs = verify_source_mutations(options.input) if options.input else demonstrate_bad_inputs()
            result = {"replay": replay(), "bad_inputs": bad_inputs}
        elif options.command == "demo":
            with TemporaryDirectory(prefix="cohort-replay-demo-") as temp:
                root = Path(temp)
                write_demo_csvs(root)
                database = root / "demo.duckdb"
                ingest(root, database)
                _serve(create_app(database, demo_mode=True), options)
            return
        elif options.command == "serve":
            if not options.db.is_file():
                raise IngestError("Import the four CSVs before starting the server.")
            _serve(create_app(options.db), options)
            return
        else:
            definition = query_from_json(options.query_file) if options.query_file else OFFICIAL
            with duckdb.connect(str(options.db), read_only=True) as db:
                result = {**release_count(count_patients(db, definition)), "receipt": receipt(db, definition)}
        print(json.dumps(result, indent=2))
    except IngestError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2) from None
    except (duckdb.Error, OSError, ValidationError, ValueError):
        print("Could not complete the command. Check the dataset, snapshot and query definition.", file=sys.stderr)
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
