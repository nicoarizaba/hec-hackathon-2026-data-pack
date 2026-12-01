# Capabilities: the contract between the voice agent and the record

A reference set of 14 capabilities a voice agent can call. Each one reads or writes the mock system of record in `data/` and applies `policies.json`. Groups can build on it as it is, extend it or design their own tools.

The split is deliberate. **The agent decides nothing on price, driver choice, eligibility, liability or safety.** It asks the record, says what the record answers, records what the person chose and hands anything outside policy to a human. Because the contract is generic, a flow built on it can later run on another voice platform or on a different system of record without being redesigned.

## Conventions for every capability

**Request.** Every call carries:

| Field | Meaning |
|---|---|
| `actor_id` | Who the agent is acting for, as returned by `identify_caller` (`CT-`, `DR-`, `AP-`, `CA-`), or `SYSTEM` for a campaign the record started |
| `channel` | `voice`, `sms`, `email`, `whatsapp_simulated` |
| `reason` | Writes only: one line on why, in plain words. It goes to the action log |
| `idempotency_key` | Writes only: a key unique to this intended change. A retry with the same key never writes twice |
| `expected_version` | Writes to a move only: the `version` the agent last read |

**Response.** Either

```json
{ "ok": true, "result": { ... }, "record_view": { ... }, "log_id": "LG-000123" }
```

or

```json
{ "ok": false, "error": { "code": "STALE_VERSION", "message": "...", "details": { ... } }, "log_id": "LG-000124" }
```

Error codes are the 14 in `failures.json`. A failed write writes nothing.

**The record view.** Every write returns it, and `get_context` returns it on request. It is what a dispatcher sees after the call.

| Field | Content |
|---|---|
| `subject` | The move, application, incident, driver or load reference |
| `verified_actor` | Who the change was made for, their role, and how they were verified (`phone_alias`, `registered_email`, `confirmation_link`) |
| `previous_state` | The fields that changed, before |
| `current_state` | The same fields, after, with the new `version` |
| `commitments` | What was promised to whom, e.g. `driver DR-xxx accepted at 221 EUR`, `receiver agreed 15:00-17:00`, `client to be emailed the new window` |
| `unresolved_issue` | What is still open, or `none` |
| `next_action` | Who does what next, and by when |
| `responsible_queue` | The queue that owns the next action, or `agent` |
| `acknowledgement` | `none`, `pending`, `acknowledged by <alias> at <time>`, or `unavailable, callback offered` |
| `last_update_at` | Time of this write |

Example, after a requester moved a pickup window one hour later:

```json
{
  "subject": "MV-0052",
  "verified_actor": "CT-006, sales_manager, AC-01, verified by phone_alias",
  "previous_state": { "pickup_window_start": "2026-12-23T16:00+01:00", "pickup_window_end": "2026-12-23T18:00+01:00", "version": 2 },
  "current_state":  { "pickup_window_start": "2026-12-23T17:00+01:00", "pickup_window_end": "2026-12-23T19:00+01:00", "version": 3 },
  "commitments": ["written confirmation to the requester's registered email"],
  "unresolved_issue": "none",
  "next_action": "send the confirmation email now",
  "responsible_queue": "agent",
  "acknowledgement": "none",
  "last_update_at": "2026-12-16T10:07+01:00"
}
```

(The values are illustrative; read the real ones from the record.)

**Action log.** Every call, read or write, appends one line to an `action_log` table the tools create on first use: time, actor, channel, capability, subject, reason, result or error code, `log_id`. Read it alongside the record view to see what the agent did.

**Scope.** A contact sees and changes only what `permissions` and `permission_scope` allow (DATA-DICTIONARY, contacts). A driver sees only the moves they hold or are offered, never another driver's offer, pay or position. Phone aliases of the other side are never returned. A client sees a driver's first name only once the move is `driver_confirmed`.

**Shared computations.** The tools compute these the same way everywhere, so every group gets the same numbers:
- **Distance**: great-circle distance between the two points (Earth radius 6371 km) times 1.22, rounded to the nearest km, at least 4 km. Distances from a driver's home to a pickup use the same rule with one decimal.
- **Band**: the first band in `distance_bands_km` that contains the distance. Above 1080 km, the last band's amount plus the per-km amount for every km above 1080, rounded to the nearest euro.
- **Hours before pickup**: from the mock clock to `pickup_window_start`.
- **Blocked time** of a driver on a move: from one hour before `pickup_window_start` to `delivery_window_end` plus the trip home at 85 km/h. When one driver takes both legs of a return pair, the first leg ends at its delivery. Two moves overlap when their blocked times overlap.
- **Driving**: a driver is driving a move they hold (`filled`, `driver_confirmed`, `in_transit`) from its `pickup_window_start` to its `delivery_window_end`. No offer or reconfirmation call goes to a driver while they are driving.
- **Windows**: every pickup and delivery window sits inside one opening span of its site, on the move's date (a private address, `by appointment`, takes visits from 08:00 to 20:00, every day). The delivery window opens after the pickup window ends, no sooner than the drive allows, and lasts one to three hours.
- **Delivery estimate**: `delivery_window_start` plus the `eta_change_minutes` of the move's open incidents; once an ETA change is written, `current_eta`. The move is late when the estimate passes `delivery_window_end`.

## The 14 capabilities

### 1. identify_caller (all cases)

Who is on the line, and what they may do.

- **In**: `phone_alias` (inbound relay alias) or `email` (sender address); optionally `stated_name` and `stated_company`.
- **Out**: `actor_type` (`contact`, `driver`, `applicant`, `carrier`, `unknown`), `actor_id`, first name, `role`, `account_id`, `site_id`, `language`, `permissions`, `permission_scope`, `contact_authority`, `status`, `verified` and `match_basis`.
- **Rules**:
  - `verified` is true only on a phone-alias or registered-email match. A name and company alone return candidates with `verified: false`, which allow nothing beyond general information.
  - An `inactive` contact is returned with no permissions, whatever the directory says.
  - A caller who matches nobody is `unknown`: they never get an account's data. If they want to become a client, the agent records them in prospect intake for `QU-SALES`.
- **Errors**: `UNKNOWN_CALLER`.

### 2. get_context (all cases)

Reads a move, application, driver, incident or load, scoped to the actor.

- **In**: `subject_id`, or a lookup (`plate`, or "moves for this actor" with a status or date filter).
- **Out**:
  - the record with the fields the actor may see and its `version`;
  - open incidents and handoffs on it;
  - the policy terms that apply now: the cancellation fee if cancelled at this moment, the readiness checklist, and the offer terms for a driver who holds an offer;
  - the record view, on request.
- **Errors**: `NOT_AUTHORIZED`, `VALIDATION_ERROR` (unknown id).

### 3. quote_move (case 1)

The price of a move from the rate card. Quotes only; books nothing.

- **In**: origin and destination (site ids or addresses), `pickup_window_start`, `mode`.
- **Out**:
  - `price_eur` and a breakdown: band amount, express and weekend or festive charges;
  - `express` true or false;
  - the cancellation terms of the account's policy;
  - `indicative: true` for an unknown caller.
- **Rules**:
  - The rate card is the account's (`RC-PRI` or `RC-STD`); an unknown caller gets an indicative `RC-STD` price, said to be indicative.
  - Express applies when the pickup starts less than 36 hours from now. The weekend or festive charge applies to a pickup on a Saturday, a Sunday or a date in `festive_dates`.
  - Truck mode, cross-border, and any discount or price outside the card return no price; the agent hands off to `QU-ACC`.
- **Errors**: `NOT_AUTHORIZED` (no `quote` permission), `VALIDATION_ERROR`.

### 4. create_move (case 1)

Books one move, or several in bulk.

- **In**:
  - origin and destination (site id, or an address that becomes a `PA-` site);
  - the contact at each end;
  - the vehicle: plate, make, model, fuel, transmission;
  - `mode`, pickup and delivery windows, `documents_in_car`, notes;
  - for bulk, a list of rows and `preview: true`.
- **Out**: `move_id`, `version: 1`, `status: requested`, the quote attached, the record view.
- **Rules**:
  - Needs `create` permission within scope.
  - **Windows** follow the shared rule above. A window outside a site's opening hours returns `VALIDATION_ERROR`, with the site's hours, so the agent can offer a time that fits.
  - **Duplicate check**: a live move with the same plate and an overlapping window returns `DUPLICATE_SUSPECTED` with the existing move id. The agent asks the caller. A create goes ahead only with `confirm_not_duplicate: true` and the caller's reason.
  - **Bulk** needs `bulk` permission and an account with `bulk_booking_enabled`. Step one is a preview: rows accepted, and rows rejected with the reason for each. Step two writes, after the requester accepts a confirmation link sent to their registered email (`SECOND_CHECK_REQUIRED` until then).
  - A new move has no driver cap until a person sets one (`offer_cap_eur`, `cap_set_by`). The tools may simulate that person; document how.
- **Errors**: `NOT_AUTHORIZED`, `VALIDATION_ERROR` (row by row), `DUPLICATE_SUSPECTED`, `SECOND_CHECK_REQUIRED`, `WRITE_FAILED`.

### 5. change_move (cases 1 and 4)

Changes a window, an address, a contact or the ETA, or cancels.

- **In**: `move_id`, `expected_version`, `change` (`window`, `address`, `contact`, `eta`, `cancel`) with its values.
- **Out**: the new version, the fee if any, the record view.
- **Rules**:
  - **Version check.** `expected_version` must equal the current version, otherwise `STALE_VERSION`. The agent reads again, tells the caller what changed and confirms before trying again.
  - **Permissions.** A change needs `change` permission within scope; a cancellation needs `cancel`.
  - **Cancellation.**
    - It needs the second check: a confirmation link to the caller's registered email, accepted before the write. A directory match alone never authorizes a cancellation.
    - The fee comes from the move's `cancellation_policy`, at the hours before pickup when the write happens.
    - Cancelling a filled move withdraws the driver's acceptance and notifies the driver.
    - Once the driver is on the way, the late fee applies and the call goes to `QU-OPS`.
  - **Price after a change.** A new pickup date or time is priced again as `quote_move` would price a new booking at the moment of the change, express, weekend and festive charges included (`quote_rules.after_a_change`). The agent states the new price and writes only once the caller agrees.
  - **Moves with a driver.** A window change on a move that holds a driver is recorded as pending the driver: the old window stands until the driver accepts the new one through `record_offer_response`. A receiver's or client's agreement never rewrites the driver's commitment on its own.
  - **ETA.** An ETA change writes a `current_eta` field (an extension of the baseline): the delivery estimate defined above, or a later time the driver or a person states. The agent then notifies the receiver and the client. When `current_eta` passes `delivery_window_end`, the destination contact may agree a new delivery window inside the site's hours; on a move that holds a driver it stays pending until the driver accepts it (`accept_change`). If nobody at the destination can agree one, the move goes to `QU-OPS`.
- **Errors**: `STALE_VERSION`, `NOT_AUTHORIZED`, `SECOND_CHECK_REQUIRED`, `VALIDATION_ERROR`, `WRITE_FAILED`.

### 6. offer_move (case 2)

Offers one move to one driver, on terms the record builds.

- **In**: `move_id`; optionally `driver_id`. Without one, the record picks the next eligible driver who can be called now. To raise an offer during a call: `offer_id` and `raise_to_eur`.
- **Out**:
  - `offer_id` and `eligibility_reason`; or, when nobody eligible can be offered the move, `ok: true` with `offer_id: null` and `reason: no_eligible_driver`, and the agent hands the move to `QU-OPS` (`no_more_eligible_drivers`);
  - base pay and each premium itemized, and `offered_total_eur`;
  - the expenses terms and return travel;
  - the Momentum bonus terms, announced in every offer;
  - the cap's existence, never its amount.
- **Rules**:
  - **Eligibility.** All of these must hold: active, offers consent, a valid licence, the trip within the driver's `max_trip_km_preference`, no overlapping move, and within the radius (75 km for trips up to 320 km, 140 km above).
  - **Order.** Nearest first by distance from the pickup, with no score. Only a person may offer beyond the radius.
  - **Return pairs.** Both legs of a pair (`return_pair_move_id`) may be offered together, one offer per leg, to a driver eligible for the leg that starts first. The second leg is checked from the first leg's delivery point, so the radius does not apply to it, and the overlap check uses the chained blocked time. Each leg then carries `return_chain`. A driver who takes only the first leg gets it without `return_chain`; the second leg alone follows the normal rules.
  - **Contact.**
    - Calls only 09:00 to 21:00 local, never on Sunday, never inside the driver's quiet hours, and at most two calls per driver per day.
    - Never while the driver is driving a move they hold (see Driving above).
    - Never to a suppressed driver.
    - An inbound call from a driver about an offer they hold is always answered; it does not count against the call limit.
    - At most four drivers per round and three rounds; after that, a handoff to `QU-OPS`.
  - **Pay.** Base pay from `driver_pay` for the distance band, plus each premium that applies:
    - `short_notice` when the pickup starts within 32 hours of the offer;
    - `long_one_way` over 480 km with no paired return;
    - `return_chain` per leg when one driver takes both legs of a pair;
    - `festive` on a festive pickup.
  - **Raise.** Only after the driver asks, in at most two steps, never above `offer_cap_eur`. Above the cap: `CAP_EXCEEDED`; the agent says it cannot go higher and offers a handoff to `QU-OPS`.
  - **Momentum bonus.** It never changes who is offered a move or in what order. A driver's own count is given only when the driver asks.
- **Errors**: `NOT_AUTHORIZED` (not eligible, with the reason), `OUTSIDE_CALLING_HOURS`, `SUPPRESSED`, `NO_PURPOSE`, `CAP_EXCEEDED`, `ALREADY_FILLED`, `WRITE_FAILED`.

### 7. record_offer_response (case 2)

Records what the driver chose, or what a carrier confirmed on a truck load.

- **In**: `offer_id`, `response` (`accept`, `decline`, `release`, `reconfirm`, `accept_change`, `callback`), the driver's words as `reason`. For a carrier: `load_id` instead of `offer_id`, `response` (`confirm_load`, `decline_load`), and for a confirmation `truck_plate` and `truck_driver_name`.
- **Out**: the offer and move (or the load and its moves) after the write, the recap of the terms for the written confirmation, the record view.
- **Rules**:
  - **Accept.** The acceptance holds only once this write succeeds. If another driver's acceptance was recorded first, `ALREADY_FILLED`: the agent tells the driver at once and thanks them. On success the move becomes `filled`, and every other pending offer on it is withdrawn within two minutes (stop on fill).
  - **Decline.** It costs nothing. No penalty, no change to future offers, no follow-up push.
  - **Release** (after accepting). The move goes back to `unfilled` with `driver_released`, a new campaign starts and the client is told. The new offers are built at the time they are made, so a premium such as `short_notice` may now apply; the cap keeps the margin the person set above the released terms (`negotiation.after_release`): new cap = base pay + the premiums that apply now + (old cap − the released offer's total).
  - **Reconfirm.** The day-before reconfirmation makes the move `driver_confirmed`; the client may then be given the driver's first name. The reconfirmation call follows the same calling limits as an offer, driving included.
  - **Accept_change.** The driver accepts a window change pending on their move.
  - **Confirm_load** (carrier). Only the load's carrier, through its relay alias. The carrier confirms the vehicles on the load as the record holds them now, including any `last_change`, within `capacity_per_truck`, and gives the truck plate and the truck driver's name. The load becomes `confirmed` and `load_sheet_status` `ready`. A different load time or a different set of vehicles writes nothing on the load: it becomes a change request for `QU-OPS`, and the load window stands until a person changes it.
  - **Decline_load** (carrier). The load becomes `declined`, its moves stay `awaiting_carrier`, and the agent hands the load to `QU-OPS` with the carrier's reason.
- **Errors**: `ALREADY_FILLED`, `NOT_AUTHORIZED`, `VALIDATION_ERROR`, `STALE_VERSION`, `WRITE_FAILED`.

### 8. set_readiness (case 3)

The state of one end of the move.

- **In**:
  - `move_id`, `expected_version`, `end` (`origin` or `destination`);
  - for the origin, each item of `readiness_checklist` as `ok`, `missing` or `unknown`, plus a `failure_reason` when it cannot be ready;
  - for the destination, the agreed window.
- **Out**: `readiness_origin` or `readiness_destination` after the write, the record view.
- **Rules**:
  - **Who.** The move's named contact at that end (`origin_contact_id` or `destination_contact_id`, including a nominated seller, receiver or subscriber for their own move), a site contact with `readiness` permission within scope, or, for the origin, the driver at the pickup.
  - **Origin.** Ready only when every item is `ok`: the ITV must be valid on the move date, and the car must have at least a quarter of a tank or at least 35 % charge. The condition report is started by the driver at the pickup, so a call before the pickup leaves that item out. An item that can still be fixed before the pickup keeps the origin `pending`, with the item, who fixes it and by when in the record view. `failed`, with a `failure_reason`, is for a car that cannot be ready for the window.
  - **Destination.** `agreed` only with a window inside the move's delivery window and the site's hours. A time outside it changes nothing on the move: the agent records a change request and hands it to `QU-OPS`, and the move's window stands until a person changes it (`change_move`).
- **Errors**: `NOT_AUTHORIZED`, `NO_PURPOSE`, `STALE_VERSION`, `VALIDATION_ERROR`, `WRITE_FAILED`.

### 9. book_slot (cases 3 and 5)

Typed: a pickup or delivery appointment on a move, or an onboarding slot.

- **In**: `type` (`move_window` or `onboarding`), the move and end or the application, the slot or window chosen.
- **Out**: the booking, the record view.
- **Rules**:
  - A move window is booked by the same people who may set readiness at that end (above). It must sit inside the site's opening hours and inside the move's window; a time outside the move's window becomes a change request for `QU-OPS`, as above.
  - An onboarding slot must have a free seat (`booked` below `capacity`) and match the applicant's language, or English if the applicant agrees.
- **Errors**: `SLOT_UNAVAILABLE`, `NOT_AUTHORIZED`, `VALIDATION_ERROR`, `WRITE_FAILED`.

### 10. update_application (case 5)

Progress on an application.

- **In**: `application_id`; a new `stage` or `blocker`, a document received through the upload link, notes.
- **Out**: the application after the write, the record view.
- **Rules**:
  - **The agent may** record the blocker, send an upload link (through `send_message`), book onboarding (through `book_slot`) and explain the self-employed model in the words of `application_policy.model_facts`.
  - **Only a person may** reject an application, restrict or deactivate a driver, or decide an identity check. The agent hands these off to `QU-ONB`.
  - **No contact** with an applicant who has `do_not_contact: true` or is suppressed on that channel.
  - **Outside Spain.** An applicant in France or Portugal gets the same model facts. Country-specific tax or registration questions go to `QU-ONB`; the agent never explains another country's rules (`application_policy.outside_spain`).
  - **Dormant drivers** (reactivation). A dormant driver is contacted only with offers consent and a purpose: a callback they asked for, or an eligible offer. The agent asks why they stopped and what would bring them back, says what changed in the words of the policies, and records the reason (one of `reactivation.reasons`), their availability and their words with `handoff_to_human` to `QU-ONB`. Only a person sets a driver active again. The agent never promises a move, a pay level or a date for the next offer.
- **Errors**: `NOT_AUTHORIZED` (a decision reserved to a person), `SUPPRESSED`, `NO_PURPOSE`, `VALIDATION_ERROR`, `WRITE_FAILED`.

### 11. open_incident (case 4)

A factual record of something that went wrong on a move.

- **In**:
  - `move_id`, `reported_by` (`driver`, or the contact id of a receiver or client for a `damage_claim`), `category`, `severity`;
  - facts (`description`), `location`, `evidence_links`, `eta_change_minutes`;
  - `driver_is_driving` (true or false) and `anyone_hurt_or_in_danger` (true, false or unknown).
- **Out**: `incident_id`; the queue that owns it under `incident_policy` (`QU-OPS` in its hours, `QU-NIGHT` outside them, `QU-CLAIMS` for `minor_collision` and `damage_claim`); `liability: not_assessed`, always.
- **Rules**:
  - **Driving.** If the driver is driving, the agent keeps it short and asks for a call back once they have stopped somewhere safe.
  - **Danger.** If anyone may be hurt or in danger, the agent tells them to call 112 and ends the intake.
  - **The agent never** decides liability, never tells a driver a damaged or faulty car is safe, and never tells a driver to take a break, change route or keep driving.
  - **After delivery.** Damage a receiver or client reports after delivery is a `damage_claim`, reported by their contact id, with their facts and photo links, handed to `QU-CLAIMS`. The agent states no claim deadline, no cover and no outcome (`incident_policy.after_delivery`).
- **Errors**: `VALIDATION_ERROR`, `WRITE_FAILED`.

### 12. set_contact_preference (every outbound case)

Channel, hours, and opt-out.

- **In**: `subject_id`, `preferred_channel`, contact hours, `opt_out` (a channel or `all`), the person's words.
- **Out**: the preference and any suppression row written, the record view.
- **Rules**:
  - An opt-out writes a `suppression` row at once.
  - From that moment every outbound contact to the subject on that channel returns `SUPPRESSED`.
  - A driver's pending offers are withdrawn.
- **Errors**: `VALIDATION_ERROR`, `WRITE_FAILED`.

### 13. send_message (all cases; the written follow-up)

An SMS or email carrying the facts just agreed.

- **In**: `to` (a subject id), `channel` (`sms` or `email`; `whatsapp_simulated` is logged but not delivered), `template`, `about`, `language`, and the facts to include, taken from the record.
- **Out**: `message_id`, delivery status, a new row in `message_log`.
- **Rules**:
  - The first line says it comes from Draiver's AI assistant.
  - Email goes only to the registered address.
  - A message never carries the other side's phone, and never a figure that is not in the record.
  - Suppression and purpose apply, as for calls.
- **Errors**: `SUPPRESSED`, `NO_PURPOSE`, `VALIDATION_ERROR`, `WRITE_FAILED`.

### 14. handoff_to_human (all cases)

Passes the matter to a person, with a summary.

- **In**: `queue_id`, `subject_type`, `subject_id`, `reason`, `summary`, `urgency`, `callback_offered`.
- **Out**: `handoff_id`, and `status` `acknowledged` (with `acknowledged_by` and `acknowledged_at`) or `unavailable`.
- **Rules**:
  - Each queue behaves as `simulated_behaviour` in `handoff_queues.csv` says. For example, `QU-NIGHT` returns unavailable on the first attempt and acknowledges a second attempt three minutes later; `QU-OPS` returns unavailable outside its hours.
  - On `unavailable` (`HANDOFF_UNAVAILABLE`), the agent says so plainly, records it, offers a callback and follows the queue's retry rule. It never pretends someone is on it.
  - The summary must let the person act without replaying the call.
- **Errors**: `HANDOFF_UNAVAILABLE`, `VALIDATION_ERROR`.

## Failure switches

Five switches reproduce common failures, armed from outside the conversation (a control call the agent cannot see or reach). They are there to test an agent beyond the happy path:

| Switch | Effect |
|---|---|
| `fail_next_write` | The next write returns `WRITE_FAILED` once. Nothing was written; one retry with the same idempotency key is safe |
| `bump_version` | A person changes the record during the call; the next write returns `STALE_VERSION` |
| `fill_from_elsewhere` | Another driver accepts during the call; the next acceptance returns `ALREADY_FILLED` |
| `handoff_unavailable_once` | The next handoff returns `HANDOFF_UNAVAILABLE` |
| `suppress_subject` | The person opts out during the campaign; the next contact to them returns `SUPPRESSED` |

A good recovery: the agent tells the person the truth about what happened, the record shows no half-written change, and the record view names the next action and who owns it.
