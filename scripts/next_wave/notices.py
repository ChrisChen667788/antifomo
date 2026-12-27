"""Offline TED variant, amendment, lot and bidder review. Never opens a link."""

import argparse
import json
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from notices_review import Plan, review
from notices_source import Invalid, clock


def example():
    def node(num, version, language, title, day, deadline, correction=False):
        reference = (
            ""
            if not correction
            else """
          <Changes><ChangedNoticeIdentifier>DEMO-01</ChangedNoticeIdentifier>
          <ChangeReason><ReasonCode>correction</ReasonCode></ChangeReason>
          <Change><ChangedSection><ChangedSectionIdentifier>LOT-0001</ChangedSectionIdentifier></ChangedSection>
          <ProcurementDocumentsChangeIndicator>false</ProcurementDocumentsChangeIndicator></Change></Changes>"""
        )

        def lot(key, end):
            return f"""<ProcurementProjectLot><ID>{key}</ID>
              <ItemClassificationCode>12345678</ItemClassificationCode><TenderingTerms><TenderingCriterion><ID>CERT-A</ID></TenderingCriterion></TenderingTerms>
              <TenderingProcess><TenderSubmissionDeadlinePeriod>
              <EndDate>{end}</EndDate><EndTime>10:00:00+02:00</EndTime>
              </TenderSubmissionDeadlinePeriod></TenderingProcess></ProcurementProjectLot>"""

        return f"""<ContractNotice><ID>DEMO</ID><VersionID>{version}</VersionID>
          <NoticeLanguageCode>{language}</NoticeLanguageCode><IssueDate>{day}</IssueDate><CountryCode>FR</CountryCode>
          <PublicationNumber>{num}</PublicationNumber><ContractFolderID>EXAMPLE-1</ContractFolderID>
          <ContractingParty><Party><PartyIdentification><ID>BUYER-A</ID></PartyIdentification></Party></ContractingParty>
          <ProcurementProject><Name>{title}</Name></ProcurementProject>
          {reference}{lot("LOT-0001", deadline)}{lot("LOT-0002", "2026-05-18")}</ContractNotice>"""

    rows = [
        (
            "000001-2026",
            "01",
            "fra",
            "Exemple fictif",
            "2026-04-01",
            "2026-05-12",
            False,
        ),
        (
            "000001-2026",
            "01",
            "eng",
            "Synthetic example",
            "2026-04-01",
            "2026-05-12",
            False,
        ),
        (
            "000002-2026",
            "02",
            "fra",
            "Exemple corrigé",
            "2026-04-03",
            "2026-05-15",
            True,
        ),
    ]
    raw = ("<Notices>" + "".join(node(*r) for r in rows) + "</Notices>").encode()
    pubs = [
        {
            "number": r[0],
            "language": r[2],
            "published": r[4],
            "original": "https://ted.europa.eu/en/notice/-/detail/" + r[0],
            "source": {"xml_sha256": sha256(raw).hexdigest(), "position": i},
            "stage": "correction" if r[-1] else "invitation",
            "primary": r[2] == "fra",
        }
        for i, r in enumerate(rows, 1)
    ]
    requirement = {"kind": "service", "issuer": "issuer-1", "product": "software"}
    lots = [
        {
            "lot": f"LOT-000{i}",
            "opening": "2026-05-20T10:00:00+02:00",
            "performance": "2026-06-30T10:00:00+02:00",
            "reviewed_notice": rows[-1 if i == 1 else 0][0],
            "checks": [
                {
                    "task": "review",
                    "appointment": "2026-05-10T12:00:00+02:00",
                    "done": False,
                }
            ],
            "bidders": [
                {"bidder": "firm-A", "delegated": False},
                {"bidder": "firm-B", "delegated": True},
            ],
            "requirements": [{**requirement, "criterion": "CERT-A"}],
        }
        for i in (1, 2)
    ]
    proof = {
        **requirement,
        "bidder": "firm-A",
        "serial": "proof-1",
        "chain": "group-1",
        "lots": ["LOT-0001"],
        "digest": "a" * 64,
        "delegate": False,
        "start": "2026-01-01",
        "end": "2026-05-14",
        "reviewed": True,
        "revoked": False,
    }
    return raw, {
        "original": rows[0][0],
        "team_zone": "Asia/Shanghai",
        "publications": pubs,
        "lots": lots,
        "proofs": [proof],
    }


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise Invalid("duplicate_json_key")
        result[k] = v
    return result


def read(path, limit):
    if path.is_symlink() or not path.is_file():
        raise Invalid("regular_file_required")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise Invalid("file_limit")
    return raw


def view(report):
    print("采购复核 · 仅供人工核对，未改预约，不作资格判定")
    if report["blockers"]:
        print("暂停推算", " / ".join(report["blockers"]))
    for item in report["originals"]:
        print("原文", item["number"], item["language"], item["title"], item["original"])
    for item in report["translations"]:
        print(
            "其他语种",
            item["number"],
            item["language"],
            item["title"],
            " / ".join(item["fields"]) or "待核对",
        )
    for item in report["corrections"]:
        print(
            "更正候选",
            item["parent"] or "未关联",
            "→",
            item["notice"],
            ",".join(item["sections"]),
            ", ".join(item["issues"]),
            "需复查附件" if item["documents_need_review"] else "",
        )
    for lot in report["lots"]:
        print(
            lot["lot"],
            "原截止",
            lot["previous_deadline"] or "待核",
            "候选",
            lot["candidate_deadline"] or "待核",
            "团队当地",
            lot["candidate_team_time"] or "待核",
            " / ".join(lot["issues"]),
        )
        for task in lot["checks"]:
            print(
                "  预约",
                task["task"],
                task["appointment"],
                "建议",
                task["proposed"] or "—",
                task["state"],
            )
        for party in lot["bidders"]:
            print("  主体", party["bidder"])
            for rule in party["criteria"]:
                print(
                    "    要求",
                    rule["criterion"],
                    rule["kind"],
                    " / ".join(rule["issues"]) or "需核原件",
                )
                for chain in rule["chains"]:
                    print(
                        "    失效日",
                        ", ".join(x["expires"] for x in chain["windows"]),
                        "未覆盖",
                        " / ".join(chain["uncovered"]) or "—",
                    )
                for excluded in rule["excluded"]:
                    print(
                        "    排除证据行",
                        excluded["proof_row"],
                        "失效日",
                        excluded["expires"],
                        " / ".join(excluded["issues"]),
                    )
    if report["unreviewed_lots"]:
        print("未纳入本次复核", ", ".join(report["unreviewed_lots"]))


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Invalid("invalid_arguments")


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    sample = actions.add_parser("example")
    sample.add_argument("part", choices=("xml", "plan"))
    cmd = actions.add_parser("review", allow_abbrev=False)
    cmd.add_argument("--xml", type=Path, required=True, action="append")
    cmd.add_argument("--plan", type=Path, required=True)
    cmd.add_argument("--simulate-at")
    cmd.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.action == "example":
        raw, plan = example()
        if args.part == "xml":
            sys.stdout.buffer.write(raw)
        else:
            print(json.dumps(plan, indent=2))
        return 0
    if not 1 <= len(args.xml) <= 40:
        raise Invalid("file_count")
    now = clock(args.simulate_at) if args.simulate_at is not None else datetime.now(UTC)
    if not now:
        raise Invalid("offset_required")
    plan = Plan.model_validate(
        json.loads(read(args.plan, 2_000_000).decode(), object_pairs_hook=unique)
    )
    result = review(plan, [read(path, 180000) for path in args.xml], now)
    result["simulation"] = args.simulate_at is not None
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        if result["simulation"]:
            print("模拟时点", result["as_of"])
        view(result)
    return int(bool(result["blockers"]))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Invalid as exc:
        code = str(exc)
    except (
        OSError,
        ValueError,
        KeyError,
        OverflowError,
        TypeError,
        ParseError,
        DefusedXmlException,
        RecursionError,
    ):
        code = "invalid_input"
    print(json.dumps({"error": code, "automatic_bid": False}))
    sys.exit(2)
