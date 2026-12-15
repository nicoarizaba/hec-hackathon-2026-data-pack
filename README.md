# Mock Data Pack: a fictional move system of record

HEC Paris x HappyRobot x Draiver hackathon, December 2026 to January 2027.

Every group builds its voice agent against this pack. The agent is the channel. The pack stands in for the system of record behind it: moves, drivers, applicants, client accounts and the policies that govern them. The agent reads the record, writes to it, and every figure it says comes from the record, never from the model.

This is a starting point. HappyRobot's Program Guide sets how the hackathon runs and how it is judged, and wins wherever it differs from this repository.

## Everything here is fiction

- Every company, site, person, plate, address and email address is invented. Email and web domains end in `example.com` or `example.org`, which are reserved for examples and reach nobody. Phones are relay aliases (`relay:CT-001`) that the platform resolves to consenting testers: team members, instructors or the jury.
- **Every amount is invented EUR for the exercise. None of it is Draiver's prices, rates or driver pay.** The rate cards, cancellation fees, driver pay, premiums, caps and the bonus are teaching material, sized to look plausible.
- Any resemblance of an invented name to a real company is unintended. Tell the organizers and it will be renamed.

## The mock clock

**Now is Wednesday 16 December 2026, 10:00 CET (Europe/Madrid, UTC+1).** The data is a snapshot taken at that instant, and your tools treat it as now for the whole hackathon, including the January build weeks. Deadlines, "hours before pickup", calling hours and quiet hours are all computed against it.

- Spain and France: CET (UTC+1). Portugal: WET (UTC+0), one hour behind. Every timestamp in the pack carries its offset (`2026-12-18T09:00+01:00`); say local time to a person in Portugal.
- Calling hours are local to the person called.
- Each run starts at this instant, and time moves on from there during the run (a write at 10:07, a queue that answers three minutes later). Reset before each run, so it starts at 10:00 again.

## What is in the folder

| Path | What it is |
|---|---|
| `data/` | 17 tables (CSV, UTF-8) plus `policies.json` (every rule and amount) and `failures.json` (error codes and the failure switches) |
| `DATA-DICTIONARY.md` | Every table and column, with its allowed values and how the tables link |
| `CAPABILITIES.md` | The 14 capabilities the agent calls: inputs, outputs, rules, errors and the record view returned after every write |
| `PRACTICE-SCENARIOS.md` | Scenarios to rehearse on, one or two per case |
| `tools/verify_pack.py` | A checker that confirms the data still obeys its own rules after you extend it |
| `tools/to_postgres.py` | Turns `data/` into `db/load.sql`, which loads the pack into a PostgreSQL database |
| `db/load.sql` | The pack as SQL, in one transaction: every pack table created if missing, emptied and filled, plus `pack_documents` holding the policies and failure switches as JSONB |

## Load it into your organization's PostgreSQL

Each group's HappyRobot organization comes with its own PostgreSQL database. Load the pack into it, then build your tools and dashboard on top:

```
psql "$DATABASE_URL" -f db/load.sql
```

Running the same command again is the reset: every pack table goes back to the rows in the CSVs. Your own tables, views and extra columns are left alone. A foreign key from one of your tables to a pack table stops the reset and nothing changes, so keep pack ids in your tables as plain columns. The pack tables are linked by foreign keys (`DATA-DICTIONARY.md`, How the tables link): a write that points at a site, contact, driver or other row that does not exist fails with a database error, so have your agent look the id up before it writes, and handle the error when it does not. If you extend the CSVs, run the checker first, then `python tools/to_postgres.py` to rebuild `db/load.sql`. How to reach your organization's database is in HappyRobot's platform guide.

## How to use it

1. **One copy per group.** Create your group's copy with **Use this template** on GitHub and work there, so the original stays as it is for everyone.
2. **Reset** by loading `db/load.sql` again, or by replacing your `data/` with the original. Reset before every rehearsal of a scenario, so each run starts from the same state.
3. **Extend freely.** Add the rows, tables or rules your design needs (more contacts, a new site, a test applicant). Give your own records an id that shows they are yours, for example `MV-G03-001`.
4. **Run the checker** after any change:

   ```
   python tools/verify_pack.py --data data
   ```

   After a run, add the time the run reached, so the rows your tools wrote during it are accepted: `--now 2026-12-16T10:40+01:00`. It needs Python 3.9 or later and nothing else. It prints the rules it checked by family and ends with `OK: the pack is consistent.` or the list of broken rows.
5. **Plain-table fallback.** If your tools cannot reach a hosted copy, load the CSVs into a spreadsheet or a small local service. The capability contract in `CAPABILITIES.md` stays the same, so the conversation design carries over unchanged.

## Rehearsing failures

Real operations fail in the middle of a call: a write that fails, a record that changed during the call, a move filled by someone else, a person who does not pick up, a contact who opts out. `failures.json` lists error codes and switches that reproduce them, so you can test your agent beyond the happy path.

## Ground rules that apply to every case

They live in `policies.json`; these are the ones teams miss most often.

- The agent says it is an AI assistant in the first sentence of every call and the first line of every automated message, and offers a person.
- No outbound contact without a recorded purpose: an application, an eligible offer, a specific move, or a callback the person asked for. Suppression applies at once, on every channel it lists.
- Phone numbers are never passed to the other side. Calls go through the relay alias.
- No bank details, identity document numbers or health data are collected by voice.
- Price, driver choice, eligibility, liability and safety are never decided by the agent. Anything outside policy goes to a human queue with a summary.
