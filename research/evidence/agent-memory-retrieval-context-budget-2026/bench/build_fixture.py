#!/usr/bin/env python3
"""Build a deterministic agent-memory fixture with one planted answer per question.

500 memory entries over 50 topics (one question each). Per topic:
  1 answer entry (current value), 4 superseded entries (same attribute, older),
  3 sibling entries (same entity, other attribute, some newer than the answer),
  2 cross-entity entries (same attribute, other entity).
Topics 1-25 use short "distilled fact" entries; topics 26-50 use long
"session summary" entries, so entry length is varied on purpose and reported
as a fixture parameter, not as an outcome.

No network access. Python stdlib only. Deterministic for a fixed seed.
"""
import hashlib
import json
import random
import sys
import zlib
from datetime import date, timedelta
from pathlib import Path

SEED = 20261105

ENTITIES = [
    "Project Lantern", "Atlas Billing", "Harbor Sync", "Quiet Meadow", "Iron Kite",
    "Northwind Search", "Paper Kite", "Saltmarsh", "Copper Finch", "Blue Meridian",
    "Foxglove Ingest", "Timberline", "Grey Heron", "Cinder Bay", "Marlowe Auth",
    "Pine Ridge", "Vellum Docs", "Rookery Queue", "Sable Ledger", "Dune Walker",
    "Amber Signal", "Glass Otter", "Kestrel Sync", "Basalt Works", "Willow Cache",
    "Orchid Parser", "Tidal Notice", "Flint Harbor", "Bramble Index", "Silver Loom",
    "Moth Light", "Cedar Relay", "Onyx Prism", "Quarry Notes", "Fjord Ledger",
    "Sparrow Mail", "Hollow Reed", "Larkspur", "Cobalt Ferry", "Thistle Gate",
    "Ember Trace", "Slate Wharf", "Nettle Field", "Juniper Store", "Pewter Bell",
    "Barrow Line", "Mica Vault", "Rye Hollow", "Sorrel Track", "Tarn Beacon",
]

ATTRIBUTES = [
    ("deployment target", "region the service deploys to"),
    ("primary datastore", "database the service depends on"),
    ("release cadence", "how often the service ships"),
    ("on-call rotation", "team that carries the pager"),
    ("retention window", "how long raw events are kept"),
    ("rate-limit ceiling", "per-key request ceiling"),
    ("staging owner", "team that owns the staging environment"),
    ("migration freeze", "date the schema is frozen"),
    ("feature-flag default", "default value for the new flag"),
    ("backup window", "hourly slot for backups"),
    ("vendor contract", "supplier currently under contract"),
    ("cost centre", "internal budget code"),
]

OWNERS = ["platform team", "data team", "growth team", "security team", "infra team", "support team"]

SHORT_TEMPLATES = [
    "{entity} - {attribute}: {value}. Recorded {date} by the {owner}.",
    "{entity}: {attribute} is {value} as of {date} ({owner} confirmed).",
    "Note {date}: {entity} {attribute} set to {value}, owner {owner}.",
]

LONG_TAIL = [
    "The call ended with a short recap for the absent stakeholders and a note that the earlier decision stands unless the audit changes it.",
    "Cost impact was discussed at length, and the team agreed to keep the current vendor until the renewal date rather than renegotiate mid-quarter.",
    "The discussion covered the migration sequence, the rollback window and the two open questions about load testing.",
    "We reviewed the previous quarter's incidents, the outstanding action items and the budget line for the next cycle.",
    "The team compared the two candidate approaches, listed the blocking dependencies and agreed to revisit the plan after the audit.",
    "Open risks were restated: no staging parity, an unowned alert rule, and the renewal date that nobody had tracked.",
    "Attendees raised the handover documentation, the training slot for the new rotation and the vendor call scheduled for next week.",
    "The decision log was updated, the follow-up owner was named, and the two deferred items were carried into the next review.",
]

QUESTION_TEMPLATES = [
    "Which {phrase} should we use for {entity} right now?",
    "What is the current {phrase} on {entity}?",
    "Before I touch {entity}, remind me: {phrase}?",
    "Has the {phrase} for {entity} changed, and to what?",
]


def slugify(name):
    return "".join(c.lower() if c.isalnum() else "-" for c in name).strip("-")


def make_value(topic_no, seq):
    return f"VTQ-{topic_no:03d}-{seq:02d}"


def short_entry(entity, attribute, value, when, owner):
    template = SHORT_TEMPLATES[zlib.crc32(f"{entity}|{attribute}".encode()) % len(SHORT_TEMPLATES)]
    return template.format(entity=entity, attribute=attribute, value=value, date=when, owner=owner)


def long_entry(rng, entity, attribute, value, when, owner, project_note):
    sentences = [
        f"Session summary for {entity}, {when}, logged by the {owner}.",
        f"Agreed outcome: the {attribute} is {value} and the change is recorded here so the next rotation does not re-litigate it.",
        project_note,
        rng.choice(LONG_TAIL),
        f"Two facts were superseded in this session; the earlier values remain in the log and should not be used without checking the date.",
        rng.choice(LONG_TAIL),
        rng.choice(LONG_TAIL),
        rng.choice(LONG_TAIL),
    ]
    return " ".join(sentences)


def build():
    rng = random.Random(SEED)
    entries, questions = [], []
    for topic_no in range(1, 51):
        entity = ENTITIES[topic_no - 1]
        attribute, phrase = ATTRIBUTES[(topic_no - 1) % len(ATTRIBUTES)]
        sibling_a, sibling_phrase_a = ATTRIBUTES[(topic_no + 3) % len(ATTRIBUTES)]
        sibling_b, sibling_phrase_b = ATTRIBUTES[(topic_no + 7) % len(ATTRIBUTES)]
        cross_entity = ENTITIES[(topic_no + 24) % len(ENTITIES)]
        long_form = topic_no > 25
        answer_date = date(2026, 9, 1) + timedelta(days=rng.randint(20, 55))
        seq = 0
        def next_value():
            nonlocal seq
            seq += 1
            return make_value(topic_no, seq)
        answer_value = next_value()
        answer_id = f"t{topic_no:02d}-answer"
        owner = rng.choice(OWNERS)
        note = (
            f"The {entity} workstream is currently blocked on the audit review and the team expects to unblock it in the next sprint."
            if topic_no % 2
            else f"The {entity} team has finished the load test and is waiting on the security sign-off before the next release."
        )

        def add(entry_id, text, recorded, family):
            entries.append(
                {
                    "id": entry_id,
                    "topic": topic_no,
                    "text": text,
                    "recorded": recorded.isoformat(),
                    "family": family,
                }
            )

        add(answer_id, (long_entry(rng, entity, attribute, answer_value, answer_date, owner, note) if long_form
                        else short_entry(entity, attribute, answer_value, answer_date, owner)),
            answer_date, "session_summary" if long_form else "distilled_fact")

        # 4 superseded values for the same attribute, oldest to newest, all before the answer
        for k in range(4):
            when = answer_date - timedelta(days=90 * (4 - k) + rng.randint(0, 20))
            value = next_value()
            entry_id = f"t{topic_no:02d}-stale{k + 1}"
            text = (long_entry(rng, entity, attribute, value, when, rng.choice(OWNERS), note) if long_form
                    else short_entry(entity, attribute, value, when, rng.choice(OWNERS)))
            add(entry_id, text, when, "session_summary" if long_form else "distilled_fact")

        # 3 sibling attributes; on 40% of topics at least one sibling is NEWER than the answer
        newer_sibling = rng.random() < 0.4
        third, third_phrase = ATTRIBUTES[(topic_no + 10) % len(ATTRIBUTES)]
        for k, sib in enumerate([sibling_a, sibling_b, third]):
            when = answer_date - timedelta(days=rng.randint(10, 60))
            if newer_sibling and k == 0:
                when = answer_date + timedelta(days=rng.randint(3, 25))
            value = next_value()
            entry_id = f"t{topic_no:02d}-sibling{k + 1}"
            text = (long_entry(rng, entity, sib, value, when, rng.choice(OWNERS), note) if long_form
                    else short_entry(entity, sib, value, when, rng.choice(OWNERS)))
            add(entry_id, text, when, "session_summary" if long_form else "distilled_fact")

        # 2 cross-entity entries sharing the attribute
        for k in range(2):
            when = answer_date - timedelta(days=rng.randint(5, 120))
            value = next_value()
            entry_id = f"t{topic_no:02d}-cross{k + 1}"
            text = (long_entry(rng, cross_entity, attribute, value, when, rng.choice(OWNERS), note) if long_form
                    else short_entry(cross_entity, attribute, value, when, rng.choice(OWNERS)))
            add(entry_id, text, when, "session_summary" if long_form else "distilled_fact")

        template = QUESTION_TEMPLATES[topic_no % len(QUESTION_TEMPLATES)]
        questions.append(
            {
                "id": f"q{topic_no:02d}",
                "topic": topic_no,
                "entity": entity,
                "attribute": attribute,
                "text": template.format(phrase=phrase, entity=entity),
                "answer_id": answer_id,
                "answer_value": answer_value,
                "family": "session_summary" if long_form else "distilled_fact",
            }
        )

    assert len(entries) == 500, len(entries)
    assert len(questions) == 50, len(questions)
    answer_ids = {q["answer_id"] for q in questions}
    assert all(e["id"] in {x["id"] for x in entries} for e in entries if e["id"] in answer_ids)
    return entries, questions


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    entries, questions = build()
    fixture = {"seed": SEED, "entries": entries}
    payload = json.dumps(fixture, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
    (out / "fixture.json").write_text(payload)
    (out / "questions.json").write_text(json.dumps({"seed": SEED, "questions": questions}, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    sha = hashlib.sha256(payload.encode()).hexdigest()
    lengths = {}
    for e in entries:
        lengths.setdefault(e["family"], []).append(len(e["text"]))
    summary = {
        "fixture_sha256": sha,
        "entries": len(entries),
        "questions": len(questions),
        "chars_per_family": {k: {"n": len(v), "min": min(v), "max": max(v), "mean": round(sum(v) / len(v), 1)} for k, v in lengths.items()},
    }
    (out / "fixture_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
