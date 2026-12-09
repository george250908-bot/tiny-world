# Tiny World v2

A deterministic, event-logged village simulation in pure Python (stdlib only).
No script, no stage directions — the engine only builds conditions; whatever
happens is whatever the record says happened.

Every resident has six heritable, slowly drifting traits, a livelihood that
emerges from skills × resources × demand, wishes that change over a lifetime,
an emotional ledger, and relationships with texture — favouritism, grudges,
elder care included. The village digs a canal together, loses it to floods,
and digs it again.

## Run

```bash
python3 run2.py <data-dir> <turns> <seed>
```

State checkpoints to `<data-dir>`; the full event stream is appended to
`events.jsonl` and is the single source of truth for every story told about
this world.

## The rules of the house

See [CHARTER.md](CHARTER.md) — small people, taken seriously; the archive
must be true; nobody is chosen for a story because they "made it".

## Status

First seeded 2026-12-08. As of this upload the world has lived 7,000 turns
(years) across three volumes — 5.9M+ events, 130k+ lives — and is still
running. The event archive itself is not in this repo (it is ~1 GB and
growing); the engine that produces it is.
