#!/usr/bin/env python3
"""Validate reviewed changelog entries against saved evidence and render a digest."""

import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
import re
import sys
from urllib.parse import quote, urlsplit


CATEGORIES = ("breaking", "feature", "fix")
MAX_ENTRIES = 100


class InputError(ValueError):
    pass


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def safe_url(text):
    if not isinstance(text, str) or any(c.isspace() or ord(c) < 32 for c in text):
        raise InputError("Source URLs must be public HTTPS addresses")
    parts = urlsplit(text)
    if parts.scheme != "https" or not parts.hostname or parts.username is not None or parts.password is not None:
        raise InputError("Source URLs must use HTTPS and contain no credentials")
    return text


def exact_date(text):
    if not isinstance(text, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        raise InputError("Use a YYYY-MM-DD date")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise InputError("Invalid calendar date") from None


def local_file(root, name):
    root = Path(root).resolve()
    if not isinstance(name, str) or not name or Path(name).is_absolute():
        raise InputError("Evidence files must use relative paths")
    path = (root / name).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        raise InputError("Evidence file escapes its directory") from None
    if not path.is_file():
        raise InputError("Evidence file is missing")
    return path


def text_field(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 1200


def markdown_text(value):
    return re.sub(r"([\\`*_{}\[\]()<>#!|])", r"\\\1", " ".join(value.split()))


def load_inputs(sources_path, entries_path, evidence_root):
    sources, entries = read_json(sources_path), read_json(entries_path)
    index = read_json(Path(evidence_root) / "index.json")
    for document in (sources, entries, index):
        if not isinstance(document, dict) or type(document.get("schema_version")) is not int or document["schema_version"] != 1:
            raise InputError("Unsupported input schema")
        if not isinstance(document.get("mode"), str) or document["mode"] not in {"demo", "live"}:
            raise InputError("Input mode must be demo or live")
    if len({sources["mode"], entries["mode"], index["mode"]}) != 1:
        raise InputError("Sources, entries and evidence must use the same mode")
    if not isinstance(sources.get("sources"), list) or not 1 <= len(sources["sources"]) <= 20:
        raise InputError("Configure between 1 and 20 sources")
    source_map = {}
    for source in sources["sources"]:
        if not isinstance(source, dict) or not text_field(source.get("id")) or not text_field(source.get("project")):
            raise InputError("Malformed source record")
        identifier = source["id"]
        if identifier in source_map:
            raise InputError("Source IDs must be unique")
        safe_url(source.get("url"))
        source_map[identifier] = source
    if not isinstance(index.get("pages"), list):
        raise InputError("Evidence index needs a pages list")
    pages = {}
    for record in index["pages"]:
        if not isinstance(record, dict) or not isinstance(record.get("source_id"), str):
            raise InputError("Malformed evidence record")
        identifier = record["source_id"]
        if identifier in pages or identifier not in source_map:
            raise InputError("Evidence source IDs must be known and unique")
        if record.get("url") != source_map[identifier]["url"]:
            raise InputError("Evidence URL does not match the configured source")
        pages[identifier] = record
    if not isinstance(entries.get("entries"), list) or len(entries["entries"]) > MAX_ENTRIES:
        raise InputError("Supply at most 100 entry candidates")
    return sources["mode"], source_map, pages, entries["entries"]


def render(sources_path, entries_path, evidence_root, start, end, out):
    start_date, end_date = exact_date(start), exact_date(end)
    if start_date > end_date:
        raise InputError("The start date must not follow the end date")
    mode, sources, pages, candidates = load_inputs(sources_path, entries_path, evidence_root)
    source_texts, coverage = {}, []
    for source_id, source in sources.items():
        page = pages.get(source_id)
        if page is None:
            reason = "missing_evidence"
        elif page.get("status") != "accepted" or page.get("truncated") is not False:
            reason = "unaccepted_source_content"
        else:
            text = local_file(evidence_root, page.get("file")).read_text(encoding="utf-8")
            reason = None if text.strip() else "empty_source_content"
            if reason is None:
                source_texts[source_id] = text
        coverage.append({"source_id": source_id, "url": source["url"],
                         "status": "accepted" if reason is None else "needs_review", "reason": reason})
    accepted, review = [], []
    seen = set()
    for position, entry in enumerate(candidates, 1):
        reason = None
        if not isinstance(entry, dict):
            reason = "malformed_entry"
            entry = {}
        identifier = entry.get("id")
        if reason is None and (not text_field(identifier) or identifier in seen):
            reason = "missing_or_duplicate_id"
        if text_field(identifier):
            seen.add(identifier)
        source_id = entry.get("source_id")
        source = sources.get(source_id) if isinstance(source_id, str) else None
        page = pages.get(source_id) if isinstance(source_id, str) else None
        if reason is None and (source is None or entry.get("source_url") != source["url"]):
            reason = "unknown_source_or_url"
        if reason is None and entry.get("reviewed") is not True:
            reason = "review_required"
        try:
            published = exact_date(entry.get("published_on"))
        except InputError:
            published = None
        if reason is None and published is None:
            reason = "missing_or_invalid_date"
        if reason is None and not start_date <= published <= end_date:
            reason = "outside_date_window"
        if reason is None and (not isinstance(entry.get("category"), str) or entry["category"] not in CATEGORIES):
            reason = "unknown_category"
        if reason is None and not all(text_field(entry.get(key)) for key in ("release", "summary", "evidence_quote", "date_evidence")):
            reason = "missing_entry_text"
        if reason is None and source_id not in source_texts:
            reason = "unaccepted_source_content"
        if reason is None:
            source_text = source_texts[source_id]
            if entry["evidence_quote"] not in source_text:
                reason = "quote_not_in_source"
            elif entry["date_evidence"] not in source_text:
                reason = "date_evidence_not_in_source"
        if reason:
            review.append({"position": position, "id": identifier if isinstance(identifier, str) else None, "reason": reason})
        else:
            accepted.append(dict(entry, project=source["project"]))
    accepted.sort(key=lambda item: (item["published_on"], item["project"], item["id"]))
    report = {"schema_version": 1, "mode": mode,
              "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "window": {"start": start, "end": end, "inclusive": True},
              "counts": {"accepted": len(accepted), "needs_review": len(review)},
              "accepted": accepted, "needs_review": review, "source_coverage": coverage,
              "note": "Literal quote and date-window checks do not prove semantic accuracy; review summaries and date interpretation."}
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    lines = ["# Changelog digest", "", "Period: {} through {} (inclusive).".format(start, end), "",
             "Data mode: **{}**.".format(mode), ""]
    if mode == "demo":
        lines += ["This digest uses original fictional releases and local evidence. It is not a report of real product updates.", ""]
    for category in CATEGORIES:
        lines += ["## " + {"breaking": "Breaking changes", "feature": "Features", "fix": "Fixes"}[category], ""]
        items = [item for item in accepted if item["category"] == category]
        if not items:
            lines += ["No reviewed entries in this category.", ""]
        for entry in items:
            label = markdown_text(entry["project"] + " " + entry["release"])
            url = quote(entry["source_url"], safe=":/?&=#%+-,._~")
            lines += ["- [{}]({}) — {}: {}".format(label, url, entry["published_on"], markdown_text(entry["summary"])),
                      "  > " + markdown_text(entry["evidence_quote"]), ""]
    missing = sum(item["status"] != "accepted" for item in coverage)
    lines += ["## Review queue", "", "{} candidate(s) were excluded; {} configured source(s) need review. Inspect audit.json before publishing.".format(len(review), missing), ""]
    (out / "digest.md").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    (out / "audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--entries", type=Path)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.demo:
            if any(x is not None for x in (args.sources, args.entries, args.evidence, args.start, args.end)):
                raise InputError("Use --demo alone with --out")
            fixtures = Path(__file__).with_name("fixtures")
            sources, entries, evidence = fixtures / "sources.json", fixtures / "entries.json", fixtures / "evidence"
            start, end = "2026-12-14", "2026-12-20"
        else:
            if any(x is None for x in (args.sources, args.entries, args.evidence, args.start, args.end)):
                raise InputError("Provide sources, entries, evidence, start and end")
            sources, entries, evidence, start, end = args.sources, args.entries, args.evidence, args.start, args.end
        report = render(sources, entries, evidence, start, end, args.out)
    except InputError as error:
        print("Invalid input: " + str(error), file=sys.stderr)
        return 1
    except (OSError, ValueError, TypeError):
        print("Unable to render. Check input JSON, evidence paths and a new output directory.", file=sys.stderr)
        return 1
    print(json.dumps(report["counts"], sort_keys=True))
    print("Digest: " + str(args.out / "digest.md"))
    clean = not report["needs_review"] and all(item["status"] == "accepted" for item in report["source_coverage"])
    return 0 if args.demo or clean else 2


if __name__ == "__main__":
    raise SystemExit(main())
