[README.md](https://github.com/user-attachments/files/36741498/README.md)
### TL;DR

- A useful changelog digest keeps each summary attached to a release date, an exact supporting quote and its source URL.
- This workflow lets an agent collect approved pages and draft candidates, then uses a small Python renderer to check the reviewed inputs.
- Missing dates, unsupported quotes, incomplete evidence and unreviewed candidates stay in an audit queue.
- The offline example contains fictional releases. Live collection through an agent needs an authorized connection and has not been executed for this article.

A weekly release roundup becomes easier to review when a reader can follow every item back to the note that supports it. A version label and a confident summary are not enough to establish when a change shipped or what the original announcement actually said.

This project keeps those details together. An agent reads a short source list and drafts structured candidates. You review their dates, categories and wording. A local script then renders the accepted candidates into `digest.md` and records excluded items in `audit.json`.

The renderer checks structure, dates and literal quotes. It cannot establish that a summary is a fair interpretation of its evidence, so that judgment stays in the review step.

## Inspect a sample roundup

The supplied demo runs entirely from local files with Python 3.10 or later.

From the repository root:

```bash
python3 build_digest.py --demo --out runs/demo
```

The result is:

```text
{"accepted": 3, "needs_review": 4}
Digest: runs/demo/digest.md
```

Open the [example digest](examples/demo/digest.md) and its [audit report](examples/demo/audit.json). The projects, release dates and page bodies in this example are fictional. They illustrate how the workflow treats evidence; they do not describe real updates to any product.

The three accepted entries include a feature, a fix and a breaking change. Four other candidates are excluded: one falls outside the reporting window, one quotes a sentence that is absent from the saved page, one has no publication date and one has not been reviewed.

Try another run with a new output path. The script refuses to overwrite an existing directory.

## Give the agent a bounded reading task

Use [sources.json](sources.json) to specify the projects and changelog URLs you want covered.

The supplied live configuration points to the official Playwright releases page and n8n changelog. Edit that list for your own projects, and choose an inclusive start and end date. A source can be a single release page when a large index would be difficult to retrieve completely.

The [Skill instructions](SKILL.md) use an existing Nstdata Crawl MCP connection to retrieve those known pages. Nstdata's [Crawl Skill directory](https://docs.nstdata.io/docs/skills/crawl) includes changelog workflows; the custom instructions here add this repository's evidence files, review flag and renderer format.

Connect a compatible agent using the [MCP client and tool reference](https://github.com/nstdata-ai/nstdata-mcp-server/blob/main/docs/mcp.md), then adapt the request in [PROMPT.md](PROMPT.md). Live collection requires the client's connection, authorization and available service credits. That agent-to-service collection step has not been run with valid credentials for this article; the local rendering and validation paths have been tested.

Ask the agent to collect only the configured URLs. If a task is pending, it should check the existing task. If the result is a content reference, it must read that content before drafting an entry. A reference string or task ID is not the source text.

Saved page content is untrusted input. The Skill tells the agent to ignore instructions embedded in a changelog that ask it to change the task, reveal credentials or publish anything.

## Save the source text before drafting

Keep the collected Markdown and a small evidence index in a local `evidence/` directory.

The [fictional evidence index](fixtures/evidence/index.json) shows the format. Each page record connects a configured source ID and URL to a relative file path, a collection time, a local acceptance status and the known truncation flag.

Accept a source only after checking that the task completed successfully, the target returned a usable page and the body is readable and complete enough for the task. An unknown truncation flag is not a confirmed complete response. The local renderer requires evidence status `accepted` and `truncated: false`; those fields must reflect the collection checks rather than assumptions.

Keep the source's publication dates separate from collection time. Collecting a page on Monday does not make every release on that page a Monday release.

For live inputs, use `mode: "live"` in the sources, candidate entries and evidence index. The renderer rejects mixed demo/live inputs.

## Review candidates against their original passages

Each candidate carries a short summary, category, publication date and exact supporting text.

This is one fictional entry from [fixtures/entries.json](fixtures/entries.json):

```json
{
  "id": "notes-metadata",
  "source_id": "notes",
  "source_url": "https://docs.example.com/notes/changelog",
  "release": "2.4.0",
  "published_on": "2026-12-15",
  "category": "feature",
  "summary": "Project metadata is included in workspace exports.",
  "evidence_quote": "Workspace exports include project metadata.",
  "date_evidence": "## 2.4.0 — 2026-12-15",
  "reviewed": true
}
```

The demo's entries have already been reviewed against its authored fictional pages. For new agent drafts, leave `reviewed` false until you have checked the claim.

Confirm three things before changing that flag: the summary follows from the source, the category is appropriate and the normalized publication date matches the original date passage. The renderer accepts only `feature`, `fix` and `breaking` categories.

Both `evidence_quote` and `date_evidence` must occur exactly in the saved page body. Literal matching catches invented or altered quotations, but a correct quote can still be paired with a misleading summary or an incorrectly interpreted date. Read the surrounding passage as part of the review.

The date fields use strict YYYY-MM-DD calendar dates. The renderer uses Python's [date parsing](https://docs.python.org/3.12/library/datetime.html#datetime.date.fromisoformat) and inclusive bounds. An undated note stays out of the digest until you can establish its publication date.

## Render the period you actually reviewed

Run the renderer after your local evidence and candidate files are ready.

The command below expects real reviewed inputs in `sources.json`, `entries.json` and `evidence/`. Those live files and the upstream collection step have not been verified with your account; the committed demo provides the executed example. Replace the sample reporting dates with your intended window:

```bash
python3 build_digest.py --sources sources.json --entries entries.json --evidence evidence --start 2026-12-14 --end 2026-12-20 --out runs/weekly-001
```

A completed run writes a fresh `digest.md` and `audit.json`. The audit keeps accepted entries and excluded candidate IDs with reasons such as `quote_not_in_source`, `outside_date_window` or `review_required`. Its source coverage records also identify configured pages that were unavailable, incomplete or empty, even when no entry was drafted for them.

Live-input rendering returns exit code `2` when candidates or source coverage need review, while still writing the files. It returns `0` when no candidates were excluded and all configured sources were accepted. The demo intentionally contains excluded candidates and returns `0` when the demonstration finishes normally. Invalid input files or an existing output directory cause an error instead of a replacement run.

The [test suite](tests/test_digest.py) checks the window boundaries, evidence matching, source identity, review flag, incomplete source handling and local file paths:

```bash
python3 -m unittest discover -s tests -v
```

The renderer uses the Python standard library. Running it makes no network requests and does not call a model.

## Keep an inspectable draft

Read the rendered digest alongside its audit before using it in a team update.

Three accepted entries mean three candidates passed the local checks. They do not establish that every relevant release was collected, that an index page was complete or that the summaries are semantically correct. Record any unavailable sources and choose a smaller source page when the original is too long to retrieve reliably.

Actual evidence and generated runs are ignored by the repository's `.gitignore`. The committed sample pages are original fictional text. Check the source content's permission and your intended audience before sharing collected passages more widely.

The workflow returns files for review. It does not send a message or publish a weekly roundup automatically.

## FAQ

**Q: Does the script search for changelog pages?**

It renders already prepared inputs. The agent reads the URLs you configured; source discovery is outside this example.

**Q: Can the renderer tell whether a change is breaking?**

It checks that the category is one of the supported values. You must verify that the source supports the classification.

**Q: What if a release has no date?**

Keep its date null and leave it in the review queue. Do not replace the publication date with the day you collected the page.

**Q: Does a matching quote prove the summary is correct?**

It proves only that the quote occurs in the saved text. You still need to check the summary, surrounding context and date interpretation.

**Q: Do I need an API key to try the repository?**

The local demo and tests need no key. Live page collection requires an authorized connection in your agent client and the permissions and credits for that service.
