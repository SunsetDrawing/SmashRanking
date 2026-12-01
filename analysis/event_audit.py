"""Conservative, read-only quality audit for a SmashRanking SQLite player index.

This module labels event names for review; it never deletes data or changes scores.
Name-based labels are heuristic and must not be treated as authoritative eligibility.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Order matters: more specific formats are checked before generic singles/doubles.
RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("waiting_list", (r"\\bwaiting\\s*list\\b", r"\\bliste\\s+d['’]?attente\\b", r"待機")),
    ("squad_strike", (r"\\bsquad\\s*strike\\b",)),
    ("redemption", (r"\\bredemption\\b", r"\\bredenci[oó]n\\b", r"\\bbracket\\s+de\\s+redenci[oó]n\\b")),
    ("amateur", (r"\\bamateur\\b", r"\\bnovice\\b")),
    ("ladder", (r"\\bladder\\b",)),
    ("doubles", (r"\\bdoubles?\\b", r"\\bduos?\\b", r"\\bdobles\\b", r"\\b2v2\\b", r"\\b2\\s*on\\s*2\\b")),
    ("singles", (r"\\bsingles?\\b", r"\\bsingle\\b", r"\\b1v1\\b", r"\\b1\\s*on\\s*1\\b", r"\\b1on1\\b", r"1on1", r"シングルス", r"１on１")),
)


def classify_event(name: str | None) -> str:
    """Return a conservative format label; ambiguous names remain unknown."""
    normalized = (name or "").casefold()
    for label, patterns in RULES:
        if any(re.search(pattern, normalized, flags=re.IGNORECASE) for pattern in patterns):
            return label
    return "unknown"


def tournament_flags(name: str | None, start_at: int | None, end_at: int | None) -> list[str]:
    flags: list[str] = []
    normalized = (name or "").casefold()
    if re.search(r"\\b(cancel(?:ed|led|lation)?|annul[ée]?|cancellato|cancelado)\\b", normalized):
        flags.append("cancellation_name")
    if start_at is None or end_at is None:
        flags.append("missing_date")
    elif end_at < start_at:
        flags.append("end_before_start")
    elif end_at - start_at > 14 * 24 * 60 * 60:
        flags.append("duration_over_14_days")
    return flags


def _date(timestamp: int | None) -> str | None:
    return datetime.fromtimestamp(timestamp, timezone.utc).date().isoformat() if timestamp is not None else None


def build_audit(db_path: str | Path) -> dict[str, Any]:
    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    try:
        events = db.execute("""
            SELECT e.event_id, e.name AS event_name, e.tournament_id,
                   t.name AS tournament_name, t.start_at, t.end_at,
                   COUNT(a.participant_id) AS appearances
            FROM events e JOIN tournaments t USING(tournament_id)
            LEFT JOIN player_appearances a USING(event_id)
            GROUP BY e.event_id
            ORDER BY t.name, e.name
        """).fetchall()
        tournaments = db.execute("""
            SELECT t.tournament_id, t.name, t.start_at, t.end_at,
                   (SELECT COUNT(*) FROM events e WHERE e.tournament_id=t.tournament_id) AS event_count,
                   (SELECT COUNT(*) FROM player_appearances a JOIN events e USING(event_id)
                    WHERE e.tournament_id=t.tournament_id) AS appearances
            FROM tournaments t ORDER BY t.name
        """).fetchall()
    finally:
        db.close()

    event_rows = []
    counts: Counter[str] = Counter()
    for row in events:
        label = classify_event(row["event_name"])
        counts[label] += 1
        event_rows.append({
            "event_id": row["event_id"], "event_name": row["event_name"],
            "tournament_id": row["tournament_id"], "tournament_name": row["tournament_name"],
            "format_label": label, "appearances": row["appearances"],
        })

    tournament_rows = []
    for row in tournaments:
        flags = tournament_flags(row["name"], row["start_at"], row["end_at"])
        if flags:
            tournament_rows.append({
                "tournament_id": row["tournament_id"], "tournament_name": row["name"],
                "start_at_utc": _date(row["start_at"]), "end_at_utc": _date(row["end_at"]),
                "event_count": row["event_count"], "appearances": row["appearances"],
                "flags": flags,
            })

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "policy": "Heuristic review labels only; no data is deleted and no score is changed.",
        "event_count": len(event_rows),
        "format_counts": dict(sorted(counts.items())),
        "tournament_flag_count": len(tournament_rows),
        "events": event_rows,
        "tournament_flags": tournament_rows,
    }


def write_outputs(audit: dict[str, Any], output_dir: str | Path) -> None:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    (output / "event-audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    with (output / "event-audit.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["event_id", "event_name", "tournament_id", "tournament_name", "format_label", "appearances"])
        writer.writeheader()
        writer.writerows(audit["events"])
    with (output / "tournament-review.csv").open("w", newline="", encoding="utf-8") as handle:
        fields = ["tournament_id", "tournament_name", "start_at_utc", "end_at_utc", "event_count", "appearances", "flags"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in audit["tournament_flags"]:
            writer.writerow({**row, "flags": ";".join(row["flags"])})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/index/smashranking_players.sqlite3")
    parser.add_argument("--output-dir", default="exports/event-audit")
    args = parser.parse_args(argv)
    audit = build_audit(args.db)
    write_outputs(audit, args.output_dir)
    print(f"Events audited: {audit['event_count']}")
    for label, count in audit["format_counts"].items():
        print(f"{label}: {count}")
    print(f"Tournaments flagged for review: {audit['tournament_flag_count']}")
    print(f"Reports written to: {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
