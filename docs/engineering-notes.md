# Engineering notes

Problems met while building and running ATLAS, and what they taught.

## 1. A fairness bug that hid behind parity

**Symptom:** research results were heavily skewed: some industries never came from the company register, and two never had any source at all.

**Cause:** the industry rotation and the data-source choice shared one cursor. With an even number of industries, the source chosen by cursor parity was always the same for a given industry.

**Fix:**
- schedule each dimension independently (industry by deficit against its target share of work done, source by least use relative to weight, area by its own round-robin);
- keep provider health and back-off separate from both;
- persist the state after every step.

**Lesson:** when two schedules share a counter, check for coupling. And measure fairness on outcomes (businesses researched), not on inputs (queries issued).

**A follow-up found in review:** measuring only outcomes has its own trap. A category whose queries return nothing never catches up, so it stays first in line and can take most of the queries. The sample scheduler charges an empty query the average of the productive ones. It also bounds the back-off exponent, because doubling without a limit eventually overflows during a very long outage.

## 2. A safety check that read stale data

The final check before sending is meant to see a pause or opt-out committed by any process up to the last moment. The ORM session was configured not to expire objects on commit, so the check could have read cached workspace settings.

A test that injects a pause at each step of the send path (registry check, message preparation, after reservation, just before SMTP) caught it. The check now commits, expires and re-reads.

**Lesson:** safety checks need tests that change state from outside at every step, not only before the step starts.

## 3. Capacity belongs in the database

A daily email cap enforced by "count, then insert" breaks under concurrency and retries. The ledger instead gives every send a numbered slot. `UNIQUE(day, slot)` means two senders can never hold the same slot, and `UNIQUE(domain)` means a website domain is contacted once, ever. The loser of a race gets an integrity error and tries the next slot.

The size of the cap is a separate rule. In production, application code refuses to go past the last permitted slot; the database doesn't know the limit. The sample ledger also puts it in the database, with a `CHECK` on the slot number.

A domain is not an organisation, though: one company can run several websites. The sample ledger therefore also has `UNIQUE(company_number)`, normalises both values first (`WWW.Acme.example` and `acme.example` are one domain), and takes the write lock before it reads. Neither limit can tell that two separate companies belong to the same group.

Slot numbers are `max + 1`, not `count + 1`, so a slot released before any send was attempted can't leave a gap that blocks the rest of the day.

## 4. Never retry an uncertain send

A timeout during SMTP submission doesn't mean the message wasn't accepted. The message is committed as "sending" before the call. Any outcome other than a clear acceptance or a clear refusal pauses the system for a human to check, and the message is never retried automatically.

## 5. Proving identity without guessing

Linking a website to a company on the register by a similar name produces confident errors. The rule is that the site must itself print the company number, or the exact registered name with its suffix:
- the matching tolerates case, `&`/"and", brackets and punctuation;
- every word must still appear, in order and as a separate word: "Smith Roofing Ltd" is never "Smith & Sons Roofing Ltd", nor "SmithRoofing Ltd";
- the suffix must be the same kind (Ltd, PLC or LLP), and a site that names two companies proves neither.

When a site redirects to another domain, the destination has to prove identity on its own. An unrelated destination (a parking page or a different business) is never trusted.

## 6. Data you can't afford to keep

- Website research stores facts and the URL each came from, never page text. Pages can contain hidden instructions aimed at AI systems, and quoting third-party text back to the recipient would be poor practice anyway.
- Company size is taken only from machine-readable annual accounts, checked against the reporting period. When it's missing, size is "unknown" and is never estimated, and unknown size never scores better than a known size.

## 7. Small machine, explicit budgets

The services share a 4 GB VPS with another production workload, and Docker was ruled out because of its memory overhead. Every systemd unit has memory and CPU caps, low CPU weight, idle IO priority and a raised OOM score.

The monthly import of the company register (about 5.7M rows) streams one compressed part at a time and keeps only the rows it needs. It writes a new SQLite file and swaps it in atomically. It finishes in about 12 minutes of wall time and 3 minutes of CPU, within a 300 MB cap.

## 8. Measure the funnel before tuning it

A structured, multi-reason rejection log showed that most prospects were lost to "no generic address published on the company's own site", not to the commercial score. Lowering thresholds would barely have changed the yield.

Alternative scoring models are now evaluated in shadow, on the same researched businesses, before any rule changes. Shadow results can never trigger a send.
