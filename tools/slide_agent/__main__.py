"""Run python -B -m tools.slide_agent --help from the repository root."""

import argparse
import sys

from .client import COMPOSITIONS, SlideClient, SlideError, encode
from .workspace import check_available, read, save, summary


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # Never echo a mistyped command carrying a credential or private data.
        raise SlideError("invalid_arguments_see_help")


def main():
    parser = Parser(
        description="Anti-FOMO project slide tools. Supply credentials only through the environment."
    )
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("status")
    actions.add_parser("probe").add_argument("--provider", required=True)
    for name in ("plan", "import", "validate", "export", "brand", "proof"):
        cmd = actions.add_parser(name)
        cmd.add_argument("--input", required=True, help="File name under AF_SLIDES_DIR")
        if name != "proof":
            cmd.add_argument("--out", required=name != "validate")
        if name == "brand":
            cmd.add_argument(
                "--template",
                required=True,
                help="Approved template .pptx under AF_SLIDES_DIR",
            )
            cmd.add_argument("--no-logo", action="store_true")
        if name == "plan":
            cmd.add_argument(
                "--source", help="Result file to edit without advancing its revision"
            )
            cmd.add_argument(
                "--composition",
                choices=COMPOSITIONS,
                help="Create one slide from a brief (no --source). Omit count or set it to 1.",
            )
            cmd.add_argument("--provider", help="Server-registered provider ID")
            cmd.add_argument("--allow-external", action="store_true")
        if name in ("import", "brand", "proof"):
            cmd.add_argument("--lang", choices=["zh", "en"], default="zh")
        if name == "export":
            cmd.add_argument("--include-notes", action="store_true")
    actions.add_parser("mcp", help="Run the optional MCP server over stdio")
    args = parser.parse_args()
    client = SlideClient()
    if args.action == "mcp":
        try:
            from .server import serve
        except ImportError:
            raise SlideError("install_optional_mcp_dependency") from None
        serve(client)
        return
    if args.action == "status":
        output = client.status()
    elif args.action == "probe":
        output = client.probe(args.provider)
    elif args.action == "proof":
        output = client.proof(read(args.input), lang=args.lang)
    else:
        if args.out:
            check_available(args.out, pptx=args.action == "export")
        value = read(args.input, pptx=args.action == "import")
        if args.action == "plan":
            requested = value.get("composition", args.composition)
            if args.composition and requested != args.composition:
                raise SlideError("conflicting_compositions")
            if args.composition:
                value["composition"] = args.composition
            result = client.plan(
                value,
                source=read(args.source) if args.source else None,
                provider_id=args.provider,
                allow_external=args.allow_external,
            )
        elif args.action == "import":
            result = client.import_pptx(value, args.lang)
        elif args.action == "brand":
            result = client.brand(
                value,
                read(args.template, pptx=True),
                include_logo=not args.no_logo,
                lang=args.lang,
            )
        elif args.action == "export":
            result = client.export(value, include_notes=args.include_notes)
        else:
            result = client.validate(value)
        output = save(args.out, result) if args.out else summary(result)
    sys.stdout.buffer.write(encode(output) + b"\n")


if __name__ == "__main__":
    try:
        main()
    except SlideError as err:
        print(str(err), file=sys.stderr)
        sys.exit(2)
    except Exception:  # noqa: BLE001 - shield paths, credentials and upstream error text
        print("slide_client_failed", file=sys.stderr)
        sys.exit(2)
