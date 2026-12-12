---
title: "Unicode Normalization in Agent Memory: One Person, Two Rows, Zero Matches"
date: 2026-12-11T01:00:00+00:00
lastmod: 2026-12-11T01:00:00+00:00
description: "An 11-entity, 44-insert SQLite fixture: raw string keys produced 36 rows for 11 people and missed 25 of 44 surface forms, NFC left every entity split, and NFKC plus casefold cut it to 16 rows and 5 misses — while FTS5's default tokenizer merged two different people into one match and returned nothing for 'strasse'. Includes the two-key ingest fix and the script."
draft: false
tags:
  - unicode normalization agent memory
  - nfc vs nfd database key
  - sqlite nocase unicode
  - fts5 unicode61 remove_diacritics
  - entity split duplicate record
  - turkish dotted i casefold
  - agent memory identity key
  - nfkc casefold entity matching
  - accent-insensitive search key
  - string identity silent failure
schema: "schema-agent-memory-unicode-normalization-entity-split-2026"
cover:
  image: "/images/agent-memory-unicode-normalization-entity-split-2026-presentation.png"
  alt: "Three-panel chart from an 11-entity, 44-insert SQLite fixture. Rows after 44 inserts are 36 raw, 31 under NFC and 16 under NFKC plus casefold, against a dashed line at 11 real people. Exact-lookup misses are 25, 20 and 5 of 44 surface forms. FTS5 returns two distinct people for 'jose' at remove_diacritics=1 and one at 0, and zero rows for 'strasse' at both settings."
  caption: "Recorded counts from one private local fixture: row splits, exact-lookup misses, and the keyword index's opposite error."
images:
  - "/images/agent-memory-unicode-normalization-entity-split-2026-presentation.png"
---

An agent memory store keys people, projects and files by a string. The string arrives from whatever produced it — a macOS path, a pasted PDF, a web form, a tool response — and those producers do not always encode the same name the same way. The row is written, the agent looks it up the next day with an exact-match query, gets nothing back, concludes it has never met the person, and writes a second record. The `UNIQUE` constraint never fires, because the two strings really are different byte sequences.

Nothing raises. That is the whole problem: the store is behaving exactly as specified, and the specification is the bug.

This article measures the failure on a small deterministic fixture, then states the fix that survived the measurement: one display string, one identity key, one search key, with three different policies.

## Same text, different bytes

The letter é has two legal encodings. In NFC it is the single code point U+00E9; in NFD it is U+0065 followed by the combining acute U+0301. Both render as é. Both are valid UTF-8. They are not equal under a binary comparison, and a database that compares bytes — which is what `=` and `UNIQUE` do — sees two different names.

Unicode Standard Annex #15 defines this precisely: normalization forms "make it possible to determine whether any two Unicode strings are equivalent", and "a binary comparison of the transformed strings will then determine equivalence" ([unicode.org/reports/tr15](https://www.unicode.org/reports/tr15/)). The same document notes that ASCII is left untouched by all forms — which is why a store developed on ASCII test data looks healthy.

Canonical equivalence is only the first layer. Compatibility characters are a second: the ligature ﬁ is U+FB01 in one source and the two letters "fi" in another, and fullwidth Ｑｗｅｎ is U+FF31 U+FF57 U+FF45 U+FF4E rather than "Qwen". Hangul has both spellings too: precomposed 한국어 is U+D55C U+AD6D U+C5B4, while the decomposed form is the conjoining Jamo U+1112 U+1161 U+11AB U+1100 U+116E U+11A8 U+110B U+1165. NFC recomposes the Jamo; it does not turn ﬁ into "fi" or fullwidth into ASCII, because those are compatibility mappings, not canonical ones.

This is not a hypothetical producer. Apple's volume-format technote states that HFS Plus "stores strings fully decomposed and in canonical order", and that its comparison is case-insensitive ([developer.apple.com TN1150](https://developer.apple.com/library/archive/technotes/tn/tn1150.html)). A path read from such a volume and a name typed into a web form can therefore be different byte sequences for the same person. I did not verify APFS behaviour in this run, so the article says HFS Plus and nothing broader.

## The fixture

Eleven entities drawn from name surfaces that real stacks actually produce: accented Latin (José Álvarez, Müller, ÅNGSTRÖM Labs, Nguyễn Thị Hoa), German ß (Straße GmbH), Turkish dotted İ (İlker Yılmaz), Korean (한국어), the ﬁ ligature, fullwidth Latin (Ｑｗｅｎ), and plain ASCII names. Each entity has four surface forms: the canonical spelling, a deliberately decomposed spelling, a fullwidth spelling, and the ASCII form a caller would type after dropping accents. That is 44 inserts.

Each policy is applied identically at write and at read:

```python
P = {"raw": lambda s: s,
     "nfc": lambda s: unicodedata.normalize("NFC", s),
     "nfkc_casefold": lambda s: unicodedata.normalize("NFKC", s).casefold()}
```

The table is the shape a naive agent store uses: `CREATE TABLE e(id INTEGER PRIMARY KEY, name TEXT, key TEXT UNIQUE)`. Two measurements follow from it. First, how many rows survive when the same 11 people arrive through all 44 surfaces. Second, how many of those 44 forms an exact lookup finds when the store holds only the canonical spelling — the realistic case where the agent wrote the name it was given and later asks with whatever the caller typed.

Everything runs on CPython 3.12.3 with SQLite 3.45.1 and FTS5, no ICU extension, no network, no GPU, in under two seconds. The script, its output, and the method note are in this article's evidence directory: [fixture.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-unicode-normalization-entity-split-2026/fixture.py), [write_run_2026-12-11.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-unicode-normalization-entity-split-2026/write_run_2026-12-11.json), [casefold_only_probe_2026-12-11.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-unicode-normalization-entity-split-2026/casefold_only_probe_2026-12-11.json), [identity_search_key_check_2026-12-11.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-unicode-normalization-entity-split-2026/identity_search_key_check_2026-12-11.json), [method.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-unicode-normalization-entity-split-2026/method.md). The output file is the exact JSON this run printed; the script hash is `dd5c62a6…794fe`, unchanged from the research run that preceded it.

## Measurement 1: 44 inserts, three row counts

Raw keying produces 36 rows from 44 inserts. NFC produces 31. NFKC plus casefold produces 16.

| Policy | Rows after 44 inserts | Key collisions | Entities still split |
|---|---|---|---|
| raw (byte-identical) | 36 | 8 | 11 of 11 |
| NFC at write and read | 31 | 13 | 11 of 11 |
| NFKC + casefold | 16 | 28 | 6 of 11 |

The collisions are the only thing preventing a worse outcome: 8 surfaces happened to coincide under raw keying, so the split was already partially masked. One of those eight is itself a false merge: the ASCII spelling of José Álvarez is byte-identical to the separately stored Jose Alvarez, so raw keying splits one person and merges two at the same time. Under NFC, 13 inserts collided — the decomposed spellings snapped onto their precomposed twins — and the row count fell by five. But every single entity still owned more than one key, because NFC does nothing about width, ligature or ASCII respelling. Under NFKC plus casefold, 28 of the 44 inserts collided and six entities still split: José Álvarez, İlker Yılmaz, Müller, ÅNGSTRÖM Labs, 한국어 and Nguyễn Thị Hoa.

Those six residual splits are not normalization bugs, and that distinction matters. Each of them splits because one of the four surfaces is not an encoding of the name at all: "Jose Alvarez", "ilker yilmaz", "Muller", "Angstrom Labs", "Korean" and "Nguyen Thi Hoa" are different strings that a caller might reasonably type. Normalization can only unify forms that Unicode itself declares equivalent. It cannot unify a spelling that dropped the accent.

## Measurement 2: exact lookup over 44 forms

With only the canonical spelling stored, the raw-keyed store finds 19 of the 44 surface forms and silently misses 25. NFC finds 24 and misses 20. NFKC plus casefold finds 39 and misses 5.

The misses are zero-row results, not errors — the agent gets an empty list and no signal that anything went wrong. Under NFKC plus casefold the five remaining misses are exactly the respellings just listed: `ilker yilmaz`, `Muller`, `Angstrom Labs`, `Korean`, `Nguyen Thi Hoa`.

So normalization buys a great deal and still leaves the caller who types without accents with nothing. That is why a single key cannot be the whole answer, and it is why the fix below has two keys instead of one.

## Why casefold alone is not enough

`str.casefold()` is the aggressive version of lowercasing, and the Python documentation is explicit that it is "similar to lowercasing but more aggressive" because it "is intended to remove all case distinctions", with ß as the canonical example ([docs.python.org/3/library/stdtypes.html](https://docs.python.org/3/library/stdtypes.html)). Measured on this host:

- `'Straße'.casefold()` → `strasse` (7 code points)
- `'İlker'.casefold()` → `0x69, 0x307, 0x6c, 0x6b, 0x65, 0x72` — that is i followed by a combining dot, not plain i
- `'ﬁ'.casefold()` → `fi`
- `'Ｑｗｅｎ'.casefold()` → `ｑｗｅｎ`, still fullwidth at U+FF51 and friends

The Turkish case is the one that matters most in practice. Unicode's default (non-Turkic) case folding maps U+0130 to U+0069 U+0307, and only the locale-specific `tr` and `az` rules map it to plain `i` ([SpecialCasing.txt](https://www.unicode.org/Public/UCD/latest/ucd/SpecialCasing.txt)). So `'İlker Yılmaz'` and the ASCII `'ilker yilmaz'` remain different strings after casefolding, for two separate reasons: the combining dot above the i, which NFKC does not remove, and the dotless U+0131 inside `'Yılmaz'`, which no case mapping touches. A store serving Turkish users has to make that choice deliberately rather than inherit the default.

The width case is the mirror image: casefold does not fold width, because fullwidth letters are a compatibility mapping, not a case mapping. `'Ｑｗｅｎ'` becomes `'qwen'` only when NFKC runs first. That is why the working policy is NFKC *then* casefold, in that order, and why casefold alone would have left the fullwidth surface as a separate row.

## The host library does not rescue you

SQLite's built-in text functions are ASCII-only, and the documentation says so directly: `lower(X)` converts "all ASCII characters to lower case", and "the default built-in lower() function works for ASCII characters only. To do case conversions on non-ASCII characters, load the ICU extension" ([sqlite.org/lang_corefunc.html](https://sqlite.org/lang_corefunc.html)). Measured output from this run's SQLite 3.45.1:

- `lower('ÉCOLE')` → `École` — the É is untouched, only the ASCII letters moved
- `lower('İSTANBUL')` → `İstanbul`
- `upper('straße')` → `STRAßE` — ß has no single-character uppercase here
- `'José' = 'Jose' COLLATE NOCASE` → false
- `'İlker' = 'ilker' COLLATE NOCASE` → false

So `lower(name)` as an indexed key does not fix any of the accented cases, and `COLLATE NOCASE` does not fold É, İ or ß. A store that indexes on either one is storing the illusion of a normalized key. Only an ICU build or an application-side NFKC-plus-casefold key changes the outcome.

## The keyword index fails in the other direction

The same strings that split the identity column merge in the full-text index. FTS5's default tokenizer is `unicode61`, which is case-insensitive under Unicode 6.1 rules and, by default, "diacritics are removed from all Latin script characters" so that "A", "a", "À", "à", "Â" and "â" are all equivalent; `remove_diacritics` accepts 0, 1 or 2 and defaults to 1 ([sqlite.org/fts5.html](https://sqlite.org/fts5.html)).

The fixture holds eleven canonical names in an FTS5 table — including two genuinely different people, José Álvarez and Jose Alvarez — and queries five strings at both settings:

| Query | remove_diacritics=1 | remove_diacritics=0 |
|---|---|---|
| `jose` | José Álvarez **and** Jose Alvarez | Jose Alvarez |
| `José` | José Álvarez and Jose Alvarez | José Álvarez |
| `muller` | Müller | (no rows) |
| `strasse` | (no rows) | (no rows) |
| `qwen local` | Qwen Local | Qwen Local |

At the default setting the keyword arm returns the wrong person's facts alongside the right one's, with no indication that two people were merged. At `remove_diacritics=0` it separates the two Josés correctly — and loses `muller` entirely, because ü carries a diacritic that is no longer folded. `strasse` returns nothing at either setting: ß is not a diacritic, so `unicode61` never folds it to "ss", and the canonical row is "Straße GmbH". A German customer searching for the ASCII spelling of a company name gets an empty result while the identity column, under NFKC plus casefold, holds `strasse gmbh` and matches fine.

One table, two keys, two opposite errors. That is the strongest argument against trying to make a single folded string serve both purposes — and it is the assumption that semantic-dedupe designs inherit when they treat a stored name as stable, as the [mem0 architecture guide](https://baeseokjae.github.io/posts/mem0-agent-memory-guide-2026/) describes for ADD/UPDATE/DELETE resolution.

## The fix: display, identity, search

Three strings, three policies, one row:

```python
import unicodedata

def display(s):                      # what a human reads; never rewritten
    return s

def identity(s):                     # UNIQUE key and exact lookups; equals only true equivalents
    return unicodedata.normalize("NFKC", s).casefold()

def search_key(s):                   # keyword index only; deliberately merges accented spellings
    folded = unicodedata.normalize("NFKD", s).casefold()
    return "".join(c for c in folded if not unicodedata.combining(c))
```

`identity()` is what the `UNIQUE` constraint and the point lookup use. It folds NFD onto NFC, width onto ASCII, the ligature onto its letters and ß onto ss, so the three encoding surfaces of José Álvarez — canonical, decomposed and fullwidth — collapse to one key. It deliberately keeps accent marks, so the ASCII respelling and José remain two keys, and José and the separate person Jose Alvarez stay apart: the safe direction, because a false split loses a link while a false merge attributes one person's facts to another.

`search_key()` is the only place that throws accents away. It is used for the FTS table and nothing else, and its output must never be an identity: `jose alvarez` is legitimately ambiguous. When a query hits two identities through the search key, return both and let the ranking or the user disambiguate; do not collapse them at write time.

`display()` stays exactly as received. Rewriting it to the folded form would trade a silent retrieval failure for visible data loss — the failure condition that would have killed this article, and the reason the three functions exist separately.

The one policy decision left is the ASCII respelling. Under `identity()` alone, five of the 44 surface forms still miss, `ilker yilmaz` among them. Running the same 44 forms through `search_key()` raises the hit count to 42: `Muller`, `Angstrom Labs` and `Nguyen Thi Hoa` now resolve. Two still do not, and both are instructive. `Korean` is a different word for the entity, not a spelling of it, and no key bridges that. `ilker yilmaz` fails for a subtler reason: Turkish has two i's, `'Yılmaz'` contains dotless U+0131, and a combining-mark filter does not touch it, so `search_key('İlker Yılmaz')` is `ilker yılmaz`. If your product needs that lookup, map U+0131 to `i` on the search key explicitly — where the merge is visible and testable — never on the identity key, where it would erase the distinction between two real people.

## The assertion to add to CI

The regression test is small and it is the part most stores skip: write a name in every surface form the stack actually produces, then assert one row and one hit per form.

```python
forms = [canonical, unicodedata.normalize("NFD", canonical), fullwidth(canonical), ascii_spelling]
assert store.ingest_all(forms) == 1
assert all(store.lookup_identity(f) == row_id for f in forms)
```

Run it with the fixtures that matter to you — a decomposed path, a fullwidth paste, a Turkish İ, a German ß, a Korean name — not with ASCII placeholders. The check catches a regression in one line, and it fails loudly the day someone swaps `identity()` for `lower()`.

## What this fixture does not measure

All numbers come from one deterministic fixture of 11 entities and 44 inserts, one replication per cell, on one host with CPython 3.12.3 and SQLite 3.45.1. It is not a survey of other databases, ICU-collated stores, Postgres `citext`, or embedding behaviour — no vector was computed, by design. The decomposed-filename producer is verified for HFS Plus only; APFS was not tested here. The ASCII surface of a name is a genuine ambiguity, not only an encoding artefact, which is exactly why it belongs on the search key rather than the identity key.

Finally, this is an editorial experiment, not a demand-backed article. A term scan of the retained search-console rows available for this site (400 of 443 Google rows and 400 of 2,600 Bing rows) found no query containing unicode, normalization, NFC, NFD, NFKC, casefold or diacritic. Nothing here is presented as a volume or traffic claim.

If retrieval failure is your problem, the key is only the first gate. After identity resolves, a similarity threshold can still drop a constraint ([agent-memory-similarity-threshold-drops-constraints-2026](https://baeseokjae.github.io/posts/agent-memory-similarity-threshold-drops-constraints-2026/)), deletion can still lie about what it removed ([agent-memory-delete-semantics-test-2026](https://baeseokjae.github.io/posts/agent-memory-delete-semantics-test-2026/)), and a monolingual embedder can return the wrong language's fact at 0.99 similarity ([agent-memory-multilingual-recall-collapse-2026](https://baeseokjae.github.io/posts/agent-memory-multilingual-recall-collapse-2026/)). This piece starts one layer earlier than all of them: the bytes decode, the strings are valid UTF-8, and they are still not equal. The byte-level sibling — outputs that fail to decode at all — is covered in [agent-tool-output-invalid-utf8-2026](https://baeseokjae.github.io/posts/agent-tool-output-invalid-utf8-2026/).

## Check your own store this week

Four queries, no instrumentation required. Compare `SELECT COUNT(*)` against `SELECT COUNT(DISTINCT identity_key)` for the same table — the gap is your split rate. Look up one known person using the NFD form of their name. Search the keyword index for an ASCII spelling of an accented name and see how many distinct identities come back. Then try `SELECT lower('ÉCOLE')` on your own SQLite build and confirm whether you are relying on a function that never folded anything.
