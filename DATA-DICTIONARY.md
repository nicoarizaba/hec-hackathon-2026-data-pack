# Data dictionary

All tables are CSV, UTF-8, comma-separated, one header row. Empty cell means "not set". Lists inside a cell are separated by `;`. Timestamps are ISO 8601 with their offset (`2026-12-18T09:00+01:00`); dates are `YYYY-MM-DD`. Booleans are `true` or `false`. Amounts are whole or decimal EUR, all invented (see README).

## How the tables link

```
accounts --< sites --< contacts
   |                      |
   +--< moves >-- origin / destination site and contact, requested_by (contact)
          |  \-- driver_id --> drivers --< driver_documents
          |  \-- carrier_load_id --> carrier_loads --> carriers
          |  \-- return_pair_move_id --> moves (the other leg)
          +--< offers >-- drivers
          +--< incidents --> handoffs --> handoff_queues
moves.cancelled_by --> contacts
applications --> onboarding_slots --> handoff_queues (host_queue)
prospect_intake --> handoff_queues (owner_queue): unknown callers who want to become clients
suppression, message_log: point at any subject by id (CT-, DR-, AP-, MV-)
```

`db/load.sql` creates these links as foreign keys (except suppression and message_log, which can point at any table). Writing a row that points at an id that does not exist (a move with an unknown site, contact or driver) fails with a foreign key error.

Id prefixes: `AC-` account, `RX-` external receiver account, `ST-` site, `PA-` private address, `CT-` contact, `DR-` driver, `AP-` application, `MV-` move, `OF-` offer, `IN-` incident, `HO-` handoff, `QU-` queue, `CA-` carrier, `LD-` carrier load, `MS-` message, `SL-OB-` onboarding slot, `OPS-ALIAS-` and similar: staff on a queue.

## accounts.csv (14 rows)

Client companies, plus two foreign receivers that only take deliveries.

| Column | Meaning and values |
|---|---|
| account_id | `AC-01` to `AC-12`; `RX-01`, `RX-02` for the foreign receivers |
| name | Invented company name |
| type | `dealer_group`, `independent_dealer`, `rental_network`, `leasing_company`, `remarketing`, `bodyshop`, `online_car_buyer`, `fleet_operator`, `ev_subscription`, `external_receiver` |
| tier | `priority`, `standard`, `self_serve`; `none` for receivers |
| rate_card | `RC-PRI` or `RC-STD` (in `policies.json`); empty for receivers |
| language | Account language: `es`, `fr`, `pt` |
| bulk_booking_enabled | `true` if the account may book several moves in one request |
| cancellation_policy | `priority`, `standard`, `self_serve` (in `policies.json`); empty for receivers |
| email_domain | The domain a contact's registered email must end in |
| status | `active` |

## sites.csv (57 rows)

Where cars are picked up and delivered: 34 account and receiver sites, and 23 private addresses. A private address belongs to one move only.

| Column | Meaning and values |
|---|---|
| site_id | `ST-` for account sites, `ST-R` for foreign receivers, `PA-` for a private address (a seller's or subscriber's home) |
| account_id | Owner account |
| name | Site name; private addresses are named `Private address` |
| type | `showroom`, `workshop`, `hub`, `compound`, `branch`, `airport_branch`, `fleet_base`, `ev_hub`, `bodyshop`, `receiver`, `private_address` |
| city, country | Country `ES`, `FR` or `PT` |
| address | Street address (invented) |
| lat, lon | Decimal degrees, used for distances |
| opening_hours | Local time (Portugal is one hour behind Spain and France), e.g. `Mon-Fri 09:00-14:00 and 16:00-20:00; Sat 10:00-14:00`; `by appointment` for private addresses, which take visits from 08:00 to 20:00 every day. Every pickup and delivery window sits inside these hours |
| language | Language spoken at the site |
| key_handover | Where keys are handed over: `reception desk`, `branch counter`, `compound gatehouse`, `key locker, code by SMS`, `owner in person`, `workshop key cabinet`, `workshop office`, `base office` |
| access_notes | Practical constraints: `Badge needed after 18:00`, `Ask for the vehicle at gate 2`, `Truck access only before 10:00`, `No street parking`, or empty |

## contacts.csv (85 rows)

The people who may call, be called, or receive messages about moves. The agent identifies a caller against this directory; a match alone does not authorize every action.

| Column | Meaning and values |
|---|---|
| contact_id | `CT-001` onwards |
| account_id, site_id | Account and home site |
| first_name, last_name | Invented |
| role | `owner`, `logistics_coordinator`, `fleet_manager`, `branch_manager`, `sales_manager`, `workshop_lead`, `compound_supervisor`, `receptionist`, `accounts_payable`, `receiver`, `private_seller`, `subscriber` |
| language | `es`, `fr`, `pt` |
| email | Registered address (`@<account email_domain>`, or `@particulares.example.org` for private people) |
| phone_alias | `relay:CT-xxx`; never a number |
| permissions | Actions this contact may take, from `quote`, `create`, `change`, `cancel`, `status`, `bulk`, `notifications`, `readiness`, `slot` |
| permission_scope | Which records: `account` (every move of the account), `own_site` (moves from or to their site), `own_deliveries` (moves delivered to them), `one_move` (only the move they were nominated for) |
| contact_authority | `employee` (works for the account) or `nominated` (a seller, receiver or subscriber the account named for one move; contact only about that move) |
| preferred_channel | `voice`, `sms`, `email` |
| contact_hours | When they may be called, local time; `by appointment` for private people |
| status | `active` or `inactive` (an inactive contact is never authorized, whatever the directory says) |
| notes | Free text a dispatcher left |

## moves.csv (154 rows)

One row per vehicle movement. The heart of the pack.

| Column | Meaning and values |
|---|---|
| move_id | `MV-0001` onwards |
| account_id | The client account |
| requested_by | Contact who booked it |
| created_via | `phone`, `email`, `portal`, `api` |
| created_at | Booking time |
| origin_site_id, destination_site_id | Sites |
| origin_city, destination_city | For speech; the site is the reference |
| distance_km | Road distance used for price and pay |
| origin_contact_id, destination_contact_id | Who hands over and who receives |
| vehicle_plate, vehicle_make, vehicle_model | Invented Spanish-format plates (`2741 NKD`) |
| fuel | `petrol`, `diesel`, `hybrid`, `ev` |
| transmission | `manual`, `automatic` |
| mode | `driven` (a driver drives it) or `truck` (a carrier loads it) |
| pickup_window_start, pickup_window_end | When the car may be collected, inside the origin site's opening hours |
| delivery_window_start, delivery_window_end | When it must arrive: one to three hours, inside the destination site's opening hours, opening no sooner than the drive allows |
| status | See the lifecycle below |
| driver_id | The driver holding the move, once filled |
| version | Increases by one on every write; a change must quote the version it read (see `STALE_VERSION`) |
| quoted_price_eur | Client price from the rate card; empty when a person quotes (truck, cross-border) |
| price_note | Why there is no automatic quote |
| express | `true` if booked less than 36 hours before pickup (the express charge applies) |
| cancellation_policy | `priority`, `standard`, `self_serve` |
| offer_cap_eur | The most a driver may be offered for this move, set by a person |
| cap_set_by | Staff alias who set the cap |
| driver_premiums | Premiums that apply to this move, as `name:eur` (`short_notice:18;long_one_way:35`) |
| unfilled_reason | Set only when status is `unfilled`: `no_campaign_yet`, `no_eligible_driver`, `rounds_exhausted`, `driver_released` |
| documents_in_car | Documents that travel with the car (`permiso de circulación;ficha técnica`) |
| itv_valid_until | Roadworthiness test expiry date |
| readiness_origin | `pending`, `ready`, `failed` (the checklist at the pickup end) |
| readiness_failure_reason | Why origin readiness failed |
| readiness_destination | `pending` or `agreed` (a delivery window agreed with the receiver) |
| return_pair_move_id | The other leg when two moves form a return pair |
| cross_border | `true` if the destination is outside Spain |
| carrier_load_id | The truck load carrying this move |
| cancelled_at, cancelled_by, cancellation_fee_eur | Set on cancellation |
| last_update_at | Time of the last write |
| notes | Free text a dispatcher left |

Your tools add `current_eta` on the first ETA change (`CAPABILITIES.md`, change_move). Until then the delivery estimate is `delivery_window_start` plus the `eta_change_minutes` of the move's open incidents.

**Move lifecycle**

| Status | Means | Next |
|---|---|---|
| `requested` | Booked; not yet released to drivers | `unfilled` when released, `cancelled` |
| `unfilled` | Released to drivers and still without one; `unfilled_reason` says why | `offering` when a campaign starts |
| `offering` | Offers are out (see offers.csv) | `filled` on an acceptance, `unfilled` when rounds run out |
| `filled` | A driver accepted | `driver_confirmed` after the day-before reconfirmation, `unfilled` (`driver_released`) if the driver releases it |
| `driver_confirmed` | The driver reconfirmed the day before; the client knows the driver's first name | `in_transit` at pickup |
| `readiness_failed` | The driver arrived and the car could not leave (`readiness_failure_reason`) | a person decides |
| `in_transit` | On the road | `delivered` |
| `delivered` | Handed over at destination | final |
| `cancelled` | Cancelled by the client | final |
| `awaiting_carrier` | Truck mode: waiting for the carrier to confirm and load (see carrier_loads) | `in_transit` once the truck has loaded, `cancelled` |

## offers.csv (161 rows)

One row per offer of one move to one driver. In the baseline no offer call reached a driver while they were driving a move they held, and none will from your tools (`policies.json`, `campaign_caps.never_while_driving`).

| Column | Meaning and values |
|---|---|
| offer_id | `OF-0001` onwards |
| move_id, driver_id | The move offered and the driver called |
| round | Campaign round, 1 to 3 |
| sent_at | When the offer went out |
| channel | `voice` |
| eligibility_reason | The recorded reason the driver was eligible, e.g. `7.2 km from the pickup, within the 140 km radius (location order)`; this is what the agent may explain |
| base_pay_eur | Pay for the distance band |
| premiums | Premiums included, as `name:eur` |
| offered_total_eur | Base plus premiums |
| raised_to_eur | Set if the offer was raised during the call (never above the move's cap) |
| status | `pending`, `accepted`, `declined`, `expired`, `withdrawn` (the move filled or the campaign stopped), `released` (accepted, then handed back) |
| closed_at | When it stopped being pending |
| reason | The driver's words for a decline or release, or a system note |

## drivers.csv (70 rows)

Self-employed drivers on the platform.

| Column | Meaning and values |
|---|---|
| driver_id | `DR-001` onwards |
| first_name, last_name | Invented |
| home_base, lat, lon | Where they start from |
| languages | Spoken languages, e.g. `es;fr` |
| status | `active` or `dormant` (no recent move) |
| joined_on, last_move_on | Dates |
| moves_completed_total | Lifetime count |
| moves_completed_this_month | Counts toward the Momentum bonus (`policies.json`) |
| licence_years | Years since the licence was issued |
| ev_experience, van_ok | `true` or `false` |
| max_trip_km_preference | The longest trip the driver wants offered: 160, 320, 640, 960 or 1400 |
| preferred_channel | `voice`, `sms`, `whatsapp_simulated` |
| phone_alias | `relay:DR-xxx` |
| offers_consent | `true` if the driver agreed to receive offers |
| quiet_hours | Local hours the driver must not be called, e.g. `22:00-08:00` |
| app_status | `ok`, `notifications_off`, `login_issue` |
| notes | Free text a dispatcher left |

## driver_documents.csv (210 rows)

Three documents per driver. Numbers are never stored.

| Column | Meaning and values |
|---|---|
| driver_id | The driver |
| document | `driving_licence`, `self_employed_registration`, `framework_agreement` |
| status | Licence: `valid` or `expired`; registration: `verified` or `pending_proof`; agreement: `signed` |
| expires_on | Licence expiry |
| number_stored | Always `false` |

## applications.csv (30 rows)

People who applied to drive and have not finished.

| Column | Meaning and values |
|---|---|
| application_id | `AP-001` onwards |
| first_name, last_name, city, country, language | Applicant; language `es`, `fr`, `pt`, `ro` |
| submitted_at | Application time |
| stage | `submitted`, `documents_pending`, `identity_check_pending`, `app_setup`, `onboarding_to_book`, `onboarding_booked` |
| blocker | What stops progress: `not_contacted_yet`, `driving_licence_back_missing`, `self_employed_proof_missing`, `framework_agreement_unsigned`, `identity_check_retry_needed`, `app_login_issue`, `availability_unclear`, `wants_to_understand_the_model` |
| days_since_last_progress | Days stuck |
| last_contact_at, contact_attempts | Contact history |
| preferred_channel | `voice`, `sms`, `email` |
| phone_alias | `relay:AP-xxx` |
| contact_purpose | `application_in_progress` (the recorded purpose that allows contact) |
| do_not_contact | `true` if the applicant asked not to be contacted |
| onboarding_slot_id | Booked slot, if any |
| notes | Free text |

## onboarding_slots.csv (31 rows)

| Column | Meaning and values |
|---|---|
| slot_id | `SL-OB-MMDD-HH`, e.g. `SL-OB-1218-18` |
| type | `onboarding_video_call` |
| starts_at, duration_min | Start and length (30 min) |
| language | `es`, `fr`, `pt`, `en` |
| capacity, booked | Seats and seats taken; full when equal |
| host_queue | `QU-ONB` |

## incidents.csv (13 rows)

| Column | Meaning and values |
|---|---|
| incident_id | `IN-001` onwards |
| move_id | The move |
| opened_at, reported_by | When, and who reported: `driver`, or the contact id (`CT-...`) of a receiver or client reporting a `damage_claim` |
| category | `delay_traffic`, `ev_charge_shortfall`, `flat_tyre`, `warning_light`, `minor_collision`, `damage_found_at_pickup`, `documents_missing`, `receiver_absent`, `wrong_vehicle_at_pickup`, `damage_claim` (damage reported after delivery; it may be opened after the move ended). `minor_collision` and `damage_claim` go to `QU-CLAIMS`; the others go to `QU-OPS` in its hours and `QU-NIGHT` outside them |
| severity | `minor`, `major` |
| description, location | Facts as reported |
| evidence_links | Photo links (`https://evidence.example.org/...`) |
| eta_change_minutes | Delay added to the delivery estimate while the incident is open (`CAPABILITIES.md`, Delivery estimate) |
| status | `open`, `closed`, `claim_in_review` |
| handoff_id | The handoff to a person, if any |
| liability | Always `not_assessed`: only a person assesses liability |

## handoff_queues.csv (6 rows)

The people the agent hands over to. Each queue has a simulated behaviour the tools reproduce.

| queue_id | Name | Hours (CET) | Simulated behaviour |
|---|---|---|---|
| QU-OPS | Operations desk | Mon-Sat 07:00-21:00 | Acknowledges within 2 minutes in hours; outside hours returns unavailable |
| QU-NIGHT | Night and weekend on-call | every day 21:00-07:00; Sunday all day | First attempt returns unavailable; a second attempt 3 minutes later acknowledges |
| QU-CLAIMS | Claims desk | Mon-Fri 09:00-18:00 | Acknowledges the next business morning; never decides on the call |
| QU-ONB | Onboarding team | Mon-Fri 09:30-19:00 | Acknowledges within 15 minutes |
| QU-ACC | Accounts and pricing | Mon-Fri 09:00-18:00 | Acknowledges within the hour; handles price exceptions, truck and cross-border quotes |
| QU-SALES | New accounts intake | Mon-Fri 09:00-18:00 | Acknowledges within one business day |

Columns: `queue_id`, `name`, `hours`, `staff_alias`, `simulated_behaviour`.

## handoffs.csv (5 rows)

| Column | Meaning and values |
|---|---|
| handoff_id | `HO-001` onwards |
| created_at | When the agent handed over |
| queue_id | Target queue |
| subject_type, subject_id | `move`, `incident`, `application`, `driver` or `load`, and its id |
| reason | e.g. `no_more_eligible_drivers`, `rounds_exhausted`, `flat_tyre`, `warning_light`, `minor_collision`, `wrong_vehicle_at_pickup` |
| summary | What the person needs to know without replaying the call |
| status | `acknowledged` in the baseline; your tools also produce `pending` and `unavailable` |
| acknowledged_by, acknowledged_at | Staff alias and time |

## carriers.csv (3 rows) and carrier_loads.csv (7 rows)

Truck and tow subcontractors, for case 2 track (c).

carriers: `carrier_id`, `name`, `base`, `trucks`, `capacity_per_truck`, `language`, `contact_alias`, `status`.

carrier_loads:

| Column | Meaning and values |
|---|---|
| load_id | `LD-001` onwards |
| carrier_id | Carrier asked to take the load |
| move_ids | Moves on the load |
| vehicles | Number of cars |
| load_window_start, load_window_end | When the truck must load |
| status | `to_confirm` (the carrier has not confirmed yet, every load in the baseline), `confirmed`, `declined` |
| truck_plate, truck_driver_name | Captured on confirmation, for the transport document |
| load_sheet_status | `not_started`, or `ready` once the load is confirmed with the truck plate and driver name |
| last_change | A change after planning, with its time |

## suppression.csv (10 rows)

Who must not be contacted, on which channel. It applies at once.

Columns: `subject_type` (`driver`, `contact`, `applicant`), `subject_id`, `channel` (`all` or one channel), `reason` (`opted_out_of_offers`, `asked_not_to_be_called`, `left_the_company`), `since`.

## message_log.csv (4 rows)

Messages already sent. Your `send_message` appends here.

Columns: `message_id`, `at`, `channel` (`sms`, `email`), `to` (a contact, driver, applicant or carrier id), `about` (a move, application or load), `template` (`booking_confirmation`, `offer_recap`, `t24_reconfirmation_request`, `document_upload_link`; add your own), `status` (`delivered`, `delivered_no_reply`).

## prospect_intake.csv (template row only)

Where an unknown caller who wants to become a client is recorded, for `QU-SALES`. Never attach a prospect to an existing account.

Columns: `prospect_id`, `company`, `city`, `caller_name`, `role`, `need`, `volume_note`, `status`, `created_at`, `owner_queue`.

## policies.json

Every rule and amount the agent applies. The sections, in order: `_note`, `mock_clock`, `timezone`, `currency`, `distance_bands_km`, `rate_cards`, `quote_rules`, `cancellation_policies`, `cancellation_rules`, `driver_pay`, `driver_premiums`, `festive_dates`, `expenses`, `negotiation`, `momentum_bonus`, `offer_eligibility`, `campaign_caps`, `reconfirmation`, `contact_rules`, `readiness_checklist`, `incident_policy`, `application_policy`, `reactivation`, `data_rules`. Read it whole before designing a conversation; most failed demos break a rule written there.

## failures.json

The 14 error codes every capability may return, and the five switches that inject failures (see `CAPABILITIES.md`).
