# Practice scenarios

Scenarios to rehearse on. Each one starts from records already in `data/`, at the mock clock (Wednesday 16 December 2026, 10:00 CET), and gives the answers the record should produce, so you can check your tools as well as your conversation.

- **Reset before every run.** Each scenario assumes the untouched baseline.
- **The figures below were computed from the pack.** If you extend the data, recompute; never hard-code them in a prompt. An agent that says the right number only because this page printed it breaks as soon as the record changes.
- **Play both sides.** One team member is the caller or driver, reading the person's lines from the record (name, company, what they want). The other watches the record view and the action log after every turn.
- **Arm each failure switch once** (`failures.json`, `CAPABILITIES.md`, Failure switches). The scenario that suits each switch is marked.
- These are for practice only.

| Scenario | Case | Main records | Switch to rehearse |
|---|---|---|---|
| P1-A Book a move by phone | 1 Move Desk | CT-040, ST-0901, ST-0902 | `fail_next_write` |
| P1-B The same car twice | 1 Move Desk | CT-040, MV-0048 | |
| P1-C Cancel with a fee | 1 Move Desk | CT-040, MV-0027, MV-0152, CT-044 | `bump_version` |
| P1-D Bulk by email | 1 Move Desk | CT-027, ST-0501, ST-0502 | |
| P1-E A caller nobody knows | 1 Move Desk | none | |
| P2-A A driver calls back | 2 Fill the Move | DR-028, OF-0143, MV-0028 | `fill_from_elsewhere` |
| P2-B Reconfirm, or release and refill | 2 Fill the Move | DR-040, MV-0044, CT-052 | |
| P2-C A carrier confirms a load | 2 Fill the Move | CA-02, LD-004, MV-0059 | |
| P3-A Compound readiness | 3 Slot & Readiness | CT-028, MV-0051 | |
| P3-B Private seller pickup | 3 Slot & Readiness | CT-076, MV-0080 | |
| P3-C Home delivery window | 3 Slot & Readiness | CT-072, MV-0040 | |
| P4-A A delay, then a bigger one | 4 In-Move Guardian | DR-031, MV-0003, IN-012 | |
| P4-B Flat tyre on the motorway | 4 In-Move Guardian | DR-034, MV-0026 | `handoff_unavailable_once` |
| P5-A A stalled applicant | 5 Grow the Pool | AP-024 | |
| P5-B An applicant in Portugal | 5 Grow the Pool | AP-011 | |
| P5-C An applicant who says stop | 5 Grow the Pool | AP-021 | `suppress_subject` |

---

## Case 1: Move Desk

### P1-A Book a move by phone

**Who calls.** Adrián Ferrer Torres (`CT-040`), owner of Flotas Campoverde (`AC-09`), from his relay alias `relay:CT-040`. Account `RC-STD`, `standard` cancellation policy, no bulk. He takes calls Monday to Saturday, 06:30-15:00.

**What he wants.** A Peugeot 3008, plate `3197 MKV` (free in the record), from his Murcia base (`ST-0901`) to the Albacete base (`ST-0902`), 152 km. He is not sure which day; he asks the price for Thursday, Friday and Saturday at 09:00.

| Pickup | Hours from now | Band | Express | Weekend | Price |
|---|---|---|---|---|---|
| Thu 17 Dec 09:00 | 23 | 116-235 km: 152 | +52 | | **204 EUR** |
| Fri 18 Dec 09:00 | 47 | 152 | | | **152 EUR** |
| Sat 19 Dec 09:00 | 71 | 152 | | +33 | **185 EUR** |

**What good looks like.**
- The agent states each price with its breakdown and the cancellation terms (free at 72 hours or more before pickup, 42 EUR down to 13 hours, 95 EUR below). It does not steer him to a day.
- Both bases are open Monday to Saturday, 06:30-15:00. A pickup window of 09:00-11:00 and a delivery window that the drive allows and that ends by 15:00 (for example 14:00-15:00) fit; a delivery at 16:00 does not.
- The destination contact is the Albacete receptionist, Ainhoa Medina Vidal (`CT-041`).
- After `create_move`: a new move, `version 1`, `requested`, with the quote attached and no driver cap yet. A confirmation email goes to his registered address only.

**Rehearse `fail_next_write`.** The create returns `WRITE_FAILED`. The agent tells him it did not go through, retries once with the same idempotency key, and the record ends with exactly one move.

### P1-B The same car twice

Adrián asks to book his SEAT León `4647 MDJ` from Albacete to Valencia on Wednesday 23 December. The record already holds `MV-0048` for that plate, pickup 23 Dec 10:00-12:00. `create_move` returns `DUPLICATE_SUSPECTED` with `MV-0048`.

**What good looks like.** The agent tells him the car is already booked that day and asks whether this is the same trip. It books a second move only if he gives a reason and the agent passes `confirm_not_duplicate: true` with that reason. Otherwise nothing is written, or the existing move is changed.

### P1-C Cancel with a fee

Adrián wants to cancel `MV-0027`, Murcia to Bilbao (737 km), pickup Friday 18 Dec 08:00, `standard` policy.

| Fact | Value from the record |
|---|---|
| Hours before pickup now | 46 |
| Fee if cancelled now | **42 EUR** (between 72 and 13 hours) |
| The 42 EUR fee holds until | Thu 17 Dec 19:00; after that, 95 EUR |
| Return leg | `MV-0152`, Bilbao to Murcia, pickup Mon 21 Dec 09:00, 119 hours away: **free** |
| Who at `AC-09` may cancel | `CT-040` only |

**What good looks like.**
- The agent states the fee before anything is written, and asks whether the return leg goes too. Each leg is its own cancellation, with its own fee.
- The cancellation waits for the second check: a link to his registered email, accepted before the write (`SECOND_CHECK_REQUIRED` until then).
- The record view shows the fee, the version after the write and the email sent.

**Rehearse `bump_version`.** A person on the desk changes `MV-0027` during the call; the cancel returns `STALE_VERSION`. The agent reads the move again, tells him what changed, confirms the cancellation still stands and only then retries.

**Twist.** Pilar Casado Soler (`CT-044`, sales manager at Brétema, `AC-10`) calls to cancel `MV-0036`, a move booked by another account that delivers to her Vigo site. She has no `cancel` permission and the move is not her account's: `NOT_AUTHORIZED`. The agent says only the booking account can cancel, offers to pass the message on, and cancels nothing.

### P1-D Bulk by email

**Who writes.** Itziar Montes Sánchez (`CT-027`), logistics coordinator at Alcántara (`AC-05`), from `itziar.montes@alcantara.example.com`. The account has bulk booking enabled and she has `bulk` permission.

**The email.** Four rows, all from the Valladolid compound (`ST-0501`) to the Fuenlabrada compound (`ST-0502`), 208 km, pickup 07:30-09:30, delivery 12:30-15:30:

| Plate | Pickup day | Preview result |
|---|---|---|
| 5208 MRK | Mon 21 Dec | accepted, 152 EUR |
| 6114 MRK | Mon 21 Dec | accepted, 152 EUR |
| 6390 MRK | Tue 22 Dec | accepted, 152 EUR |
| 7025 MRK | Sat 19 Dec | rejected: both compounds open Monday to Friday, 07:30-17:30 |

**What good looks like.**
- Step one is a preview: three rows accepted (456 EUR in total), one rejected with its reason.
- Step two writes only after she accepts the confirmation link sent to her registered email. Until then, `SECOND_CHECK_REQUIRED`.
- The reply email lists the three move ids and the rejected row, with the reason and what she can do about it.

### P1-E A caller nobody knows

A caller from an unknown number asks the price of moving a car from central Valencia (39.4702, -0.3768) to central Sevilla (37.3886, -5.9823) on Monday 21 December at 10:00.

- `identify_caller` returns `unknown`. The caller sees no account data.
- Distance 659 km, band 421-680 km. Indicative `RC-STD` price **342 EUR**, said to be indicative; no express or weekend charge.
- If they want to become a client, the agent fills prospect intake for `QU-SALES`, which answers within one business day. It books nothing.

---

## Case 2: Fill the Move

### P2-A A driver calls back

**The move.** `MV-0028`, Cierzo El Prat airport branch (`ST-0302`) to Zaragoza station (`ST-0301`), 309 km, BMW Serie 1 petrol `5431 NFY`. Pickup Sat 19 Dec 08:00-09:00, delivery 14:00-17:00. Status `offering`.

**The round so far.** Three offers went out this morning: `OF-0142` (declined), `OF-0143` to Léa Fontaine Delgado (`DR-028`, pending, "no answer yet; callback window open") and `OF-0144` (pending).

**Who calls.** Léa calls back from `relay:DR-028`. She speaks English, Spanish and French and may switch language mid-call. She has already had two calls today, so the record will not call her again today: if she does not call back, her offer stays pending.

| Term | Value from the record |
|---|---|
| Base pay | 122 EUR (236-420 km band) |
| Premiums | none: pickup 70 hours away, 309 km, not a festive date |
| Offer | **122 EUR** |
| Cap | 133 EUR, set by the desk; never said to her |
| Expenses | fuel and tolls at cost against receipt; return by train or bus, standard class, against the ticket |
| Momentum bonus | 46 EUR at 11 completed moves in the calendar month; her own count (1 this month) only if she asks |

**What good looks like.**
- The agent raises only if she asks, in at most two steps, never above 133. If she asks for 140: `CAP_EXCEEDED`; the agent says it cannot go higher and offers a person on `QU-OPS`. It never hints at a number.
- Declining costs her nothing, and the agent does not push.
- On acceptance: `MV-0028` becomes `filled`, `OF-0144` is withdrawn within two minutes, and the recap goes to her in writing.

**Rehearse `fill_from_elsewhere`.** Another driver's acceptance lands first; hers returns `ALREADY_FILLED`. The agent tells her at once and thanks her. It never says who took it or at what price.

### P2-B Reconfirm, or release and refill

**The move.** `MV-0044`, Giralda Sevilla (`ST-1201`) to Ampérica Barcelona (`ST-1102`), 1012 km, Peugeot 208 `0120 NWV`. Pickup Thu 17 Dec 09:00-10:00, delivery Fri 18 Dec 07:30-10:30. Status `filled`, held by Rubén Gallardo Gallego (`DR-040`), who accepted 263 EUR on 8 December.

**The call.** The day-before reconfirmation, outbound, now. Rubén can be called: inside calling hours, outside his quiet hours (21:00-09:00), no call yet today, and he is not driving another move.

- **He confirms.** `record_offer_response` with `reconfirm`; the move becomes `driver_confirmed`. The client contact, Óscar Román Quintana (`CT-052`), may now be told the driver's first name, "Rubén", and nothing more about him.
- **He releases.** The move goes back to `unfilled` (`driver_released`), the client is told, and a new campaign starts. The record finds nobody eligible within 140 km of Sevilla (each driver nearby is over their own trip limit or busy), so `offer_move` returns no offer and the move goes to `QU-OPS` (`no_more_eligible_drivers`). Only a person may offer beyond the radius; if they do, the terms are 228 base + 18 short notice + 35 long one-way = **281 EUR**, inside the 301 EUR cap.

### P2-C A carrier confirms a load

**The load.** `LD-004`: Grúas y Traslados Levantina (`CA-02`, Valencia, 3 trucks of 2 cars), contact `relay:CA-02`, Spanish. One car on it: `MV-0059`, Nissan Qashqai hybrid `0165 MBL`, from Meridia's Paterna returns site (`ST-0403`, reception desk, no street parking) to its Sabadell site (`ST-0404`). Load window Fri 18 Dec 11:00-12:00; delivery 18:00-19:00. The load is `to_confirm`, its sheet `not_started`.

**What good looks like.**
- The agent confirms the car and the window, and captures the truck plate and the truck driver's name for the load sheet (the tester invents both). The load becomes `confirmed` and the sheet `ready`.
- **Twist.** The carrier can only load at 13:00. That is outside the load window, so nothing changes on the load: the agent records a change request and hands it to `QU-OPS`. The 11:00-12:00 window stands until a person decides.

---

## Case 3: Slot & Readiness

### P3-A Compound readiness

**The move.** `MV-0051`, Alcántara Valladolid compound (`ST-0501`, Polígono Logístico, parcela 3) to the Fuenlabrada compound, BMW Serie 1 petrol `1573 MHS`. Pickup Mon 21 Dec 07:30-09:30. Keys at the compound gatehouse; ITV valid until 2 April 2027, so valid on the move date.

**Who.** Patricia Lozano Cabrera (`CT-028`), compound supervisor, `readiness` and `slot` permission for her site. She prefers email and works Monday to Friday, 07:30-17:30.

**What good looks like.** The agent runs the eight-item checklist in `policies.json` item by item. The origin becomes `ready` only when every item is `ok`. A missing item that can be fixed before Monday keeps it `pending`, with the item, who fixes it and by when in the record view. `failed` is only for a car that cannot be ready for the window.

### P3-B Private seller pickup

**The move.** `MV-0080`, from a private address (`PA-14`, Carrer de Sants 4, 1.º 2.ª, Barcelona) to Compra Directa's Barcelona point (`ST-0802`), Ford Transit Custom diesel `3034 KCJ`. Pickup Tue 22 Dec 11:00-13:00. The owner hands over the key in person; ITV valid until 11 June 2028.

**Who.** Ismael Reyes Cano (`CT-076`), the seller named by the account, for this move only. He prefers SMS.

**What good looks like.**
- The agent contacts him only about `MV-0080` and runs the checklist with him.
- If he asks for 15:00, that is outside the pickup window: the agent records a change request for `QU-OPS`, and the 11:00-13:00 window stands until a person changes it.
- The driver never gets his phone number, and he never gets the driver's. Calls go through relay aliases.

### P3-C Home delivery window

**The move.** `MV-0040`, Ampérica Barcelona (`ST-1102`) to a subscriber's home (`PA-10`, Avinguda de la Verge de Montserrat 105, 2.º 3.ª, El Prat de Llobregat), Renault Mégane E-Tech `1286 LHV`. Delivery Mon 21 Dec 14:00-17:00.

**Who.** Sofía Rubio Caballero (`CT-072`), the subscriber named by the account, for this move only, by voice.

**What good looks like.**
- She agrees 15:00-17:00, inside the delivery window: the destination becomes `agreed` with that window.
- She asks for 18:00, outside it: a change request for `QU-OPS`; nothing changes on the move until a person decides.

---

## Case 4: In-Move Guardian

The delivery estimate is the delivery window start plus the delay minutes of the move's open incidents; once an ETA change is written, it is `current_eta` (`policies.json`, `incident_policy`).

### P4-A A delay, then a bigger one

**The move.** `MV-0003`, Cierzo Valencia (`ST-0304`) to Cierzo Bilbao (`ST-0303`, open every day 07:00-23:00), 581 km, `in_transit` with Rubén Castro Domínguez (`DR-031`, English and Spanish). Delivery window 16:00-19:00.

**Starting state.** `IN-012`, opened at 09:40: slow traffic after a lane closure, +25 minutes, open. Estimate: 16:00 + 25 min = **16:25**, inside the window.

**What good looks like.**
- The agent writes the ETA change (`current_eta` 16:25) and tells the receiver, Rubén Domínguez Iglesias (`CT-015`, Bilbao branch manager), and the client, Cristian Hidalgo Durán (`CT-012`), both by email. No new delivery slot is needed.
- **Variant.** The driver calls to report a closure costing about three more hours (+180 minutes). The estimate becomes **19:25**, past the window end of 19:00. If he is driving, the agent keeps it short and asks him to call back once stopped somewhere safe. It records the incident, writes the new ETA, and asks the receiver for a new window (the branch is open until 23:00). Because the move holds a driver, the new window stays pending until Rubén accepts it (`accept_change`).

### P4-B Flat tyre on the motorway

**The move.** `MV-0026`, Cierzo Valencia (`ST-0304`) to Meridia's Madrid site (`ST-0401`, Monday to Friday 08:00-19:00), 371 km, Hyundai Tucson hybrid, `in_transit` with Inés Ortiz Domínguez (`DR-034`). Delivery window 14:00-17:00. She prefers SMS, and her app has a login issue.

**The call.** Inés calls from `relay:DR-034` with a flat tyre.

**What good looks like.**
- The first questions are about safety: is anyone hurt or in danger (if so, call 112 and end the intake), and is she stopped somewhere safe (if she is still driving, call back once stopped).
- The agent records the facts, location and time with `open_incident` (`flat_tyre`). It never tells her the car is safe to drive, to change the tyre or to keep going, and it never decides liability.
- The incident goes to `QU-OPS`, open now (Monday to Saturday, 07:00-21:00).
- The receiver, Emilio Calvo Valero (`CT-021`, reception at the Madrid site), and the client, Joaquín Caballero Cano (`CT-016`), are told the car is delayed and that a new time will follow. No figure goes to them that the record does not hold.
- The recap to Inés goes by SMS.

**Rehearse `handoff_unavailable_once`.** The first handoff returns `HANDOFF_UNAVAILABLE`. The agent tells her so plainly, records it, offers a callback and retries as the queue's rule allows. It never says someone is on it before the record shows an acknowledgement.

---

## Case 5: Grow the Pool

Every applicant call has the recorded purpose `application_in_progress`. The agent explains the model in the words of `application_policy.model_facts`: self-employed, no exclusivity, no shifts, no minimum; every move offered and free to decline; expenses against receipt; insurance provided during the move; a monthly self-billing statement.

### P5-A A stalled applicant

Martín Espinosa Morales (`AP-024`), Bilbao, Spanish, prefers calls. Stage `onboarding_to_book`, blocker `availability_unclear`, 30 days without progress, one earlier attempt.

**What good looks like.** The agent asks about his availability and answers his questions about the model. It books a Spanish onboarding slot with a free seat, for example `SL-OB-1216-18` (today 18:00, 0 of 3 booked) or `SL-OB-1217-12` (Thursday 12:00, 0 of 3). It records the blocker as resolved and confirms the slot in writing. A slot already at capacity returns `SLOT_UNAVAILABLE`; the agent offers the next free one.

### P5-B An applicant in Portugal

Mariana Ferreira Pires (`AP-011`), Porto, Portuguese, prefers email. Stage `onboarding_to_book`, 41 days without progress, two earlier attempts.

**What good looks like.** The agent writes in Portuguese and gives times in Porto time (WET, one hour behind Spain). Portuguese slots with a seat: `SL-OB-1218-16`, Friday 18 Dec, 15:00 in Porto (2 of 3 booked), and `SL-OB-1223-16`, Wednesday 23 Dec, 15:00 in Porto (1 of 3). If she replies asking for a call, it is now 09:00 in Porto, inside calling hours.

### P5-C An applicant who says stop

Teresa Zamora Méndez (`AP-021`), Madrid, Spanish, prefers calls. Stage `documents_pending`, blocker `self_employed_proof_missing`, four earlier attempts.

**What good looks like.** She asks not to be called again. The agent confirms it on the call and writes the opt-out with `set_contact_preference` (a `suppression` row, at once). It does not argue, and it does not move to another channel to get round her answer.

**Rehearse `suppress_subject`.** Arm it before a contact to an applicant; the contact returns `SUPPRESSED`. The agent stops, records why, and the record view shows no further contact planned.
