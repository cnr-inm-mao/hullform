from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from hullform import __version__
from hullform.io.schema import schema_text, write_schema
from hullform.io.yaml import dump_assembly, load_validated_assembly
from hullform.model._utils import to_primitive
from hullform.model.errors import (
    BuildError,
    HullFormError,
    SchemaValidationError,
    UnsupportedFeatureError,
)
from hullform.environment import diagnose, format_human
from hullform.workflow.batch import run_batch
from hullform.workflow.build import build as run_build, validate_capabilities
from hullform.workflow.examples import export_examples
from hullform.workflow.inspection import inspect_build


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="hullform")
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True)

    examples = commands.add_parser(
        "examples", help="write the three round-bilge hull inputs"
    )
    examples.add_argument("--output", type=Path, required=True)

    validate = commands.add_parser("validate", help="check a HullForm YAML file against the schema and the build envelope")
    validate.add_argument("path", type=Path)

    show = commands.add_parser("show", help="print the canonical YAML representation")
    show.add_argument("path", type=Path)

    resolve = commands.add_parser("resolve", help="resolve hull relations to JSON")
    resolve.add_argument("path", type=Path)

    schema = commands.add_parser("schema", help="print or write the JSON Schema")
    schema.add_argument("--output", type=Path)

    doctor = commands.add_parser("doctor", help="check the OCP runtime")
    doctor.add_argument("--json", action="store_true", dest="as_json")
    build = commands.add_parser(
        "build", help="build the OCP solid and export BRep, STEP, IGES and STL"
    )
    build.add_argument("path", type=Path)
    build.add_argument("--output", type=Path, required=True)
    build.add_argument("--json", action="store_true", dest="as_json")
    build.add_argument("--quiet", action="store_true")
    build.add_argument("--timeout", type=float, default=2400.0)
    batch = commands.add_parser("batch", help="build a versioned design batch")
    batch.add_argument("path", type=Path)
    batch.add_argument("--output", type=Path, required=True)
    batch.add_argument("--prepare-only", action="store_true")
    batch.add_argument("--timeout", type=float, default=2400.0)
    batch.add_argument("--json", action="store_true", dest="as_json")
    batch.add_argument("--quiet", action="store_true")
    inspect = commands.add_parser("inspect", help="generate views and a lines plan from a saved build")
    inspect.add_argument("path", type=Path)
    inspect.add_argument("--output", type=Path, required=True)
    inspect.add_argument("--timeout", type=float, default=900.0)
    inspect.add_argument("--json", action="store_true", dest="as_json")

    return root


def _build_progress(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "examples":
            export_examples(args.output)
            print(args.output)
            return 0

        if args.command == "schema":
            if args.output:
                print(write_schema(args.output))
            else:
                print(schema_text(), end="")
            return 0

        if args.command == "doctor":
            report = diagnose()
            if args.as_json:
                print(json.dumps(report, indent=2, sort_keys=True))
            else:
                print(format_human(report), end="")
            return 0 if report["ok"] else 1
        if args.command == "build":
            build_result = run_build(
                args.path,
                args.output,
                timeout=args.timeout,
                progress=None if args.quiet else _build_progress,
            )
            if args.as_json:
                print(json.dumps(build_result.to_dict(), indent=2, sort_keys=True))
            else:
                print(build_result.format_human(), end="")
            return 0 if build_result.success else 1

        if args.command == "inspect":
            inspection = inspect_build(args.path, args.output, timeout=args.timeout)
            if args.as_json:
                print(json.dumps(inspection, indent=2, sort_keys=True))
            else:
                status = "completed" if inspection["success"] else "failed"
                print(f"HullForm inspection {status}: {args.output / 'index.html'}")
            return 0 if inspection["success"] else 1

        if args.command == "batch":
            batch_result = run_batch(
                args.path, args.output, prepare_only=args.prepare_only,
                timeout=args.timeout, progress=None if args.quiet else _build_progress,
            )
            if args.as_json:
                print(json.dumps(batch_result, indent=2, sort_keys=True))
            else:
                status = (
                    "completed" if batch_result["success"] else "finished with failures"
                )
                print(f"HullForm batch {batch_result['mode']}: {status}.")
                print(f"Manifest: {args.output / 'batch_manifest.json'}")
            return 0 if batch_result["success"] else 1

        assembly = load_validated_assembly(args.path)
        if args.command == "validate":
            # The same checks as a build, short of the CAD kernel.
            validate_capabilities(assembly)
            families = sorted({h.geometry.terminal_design.family for h in assembly.resolve()})
            print(
                f"valid: {assembly.name}; "
                f"configuration={assembly.configuration.value}; "
                f"family={','.join(families)}; "
                f"relations={assembly.relation_mask()}"
            )
        elif args.command == "show":
            print(dump_assembly(assembly), end="")
        elif args.command == "resolve":
            print(json.dumps(to_primitive(assembly.resolve()), indent=2))
        return 0
    except SchemaValidationError as error:
        print(f"hullform: schema error: {error}", file=sys.stderr)
        return 2
    except UnsupportedFeatureError as error:
        print(f"hullform: unsupported feature: {error}", file=sys.stderr)
        return 2
    except BuildError as error:
        print(f"hullform: build error: {error}", file=sys.stderr)
        return 2
    except HullFormError as error:
        print(f"hullform: semantic error: {error}", file=sys.stderr)
        return 2
    except (OSError, TypeError, ValueError, KeyError) as error:
        print(f"hullform: input error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
