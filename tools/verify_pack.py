#!/usr/bin/env python3
"""Check that a copy of the HEC x HappyRobot mock data pack is internally consistent.

Run it on a fresh pack, and again on a group's copy after a session, to see whether the
group's own writes left the records coherent (an offer above the cap, a driver on two moves
at once, a cancellation without its fee...). Python 3.9 or later, standard library only.

Usage
    python verify_pack.py --data ../data
    python verify_pack.py --data ../data --now 2026-12-16T10:40+01:00   (after a run)

A run starts at the mock clock and its time moves on from there. Pass --now, the time the run
reached, so the rows your tools wrote during the run are accepted; the state checks keep the clock.

Every rule is read from data/policies.json, so a pack with changed policies is checked
against its own policies. The exit code is 0 when no error is found, 1 otherwise.
"""
import argparse
import csv
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta

HAS_DRIVER = {"filled", "driver_confirmed", "in_transit", "delivered", "readiness_failed"}
MOVE_STATUSES = HAS_DRIVER | {"requested", "offering", "unfilled", "cancelled", "awaiting_carrier"}
OFFER_STATUSES = {"pending", "accepted", "declined", "withdrawn", "expired", "released"}


def load(data, name):
    with open(os.path.join(data, name), encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def parse(s):
    return datetime.fromisoformat(s)


def hm(s):
    h, m = map(int, s.split(":"))
    return h * 60 + m


def gc_km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def near_km(a, b):
    return round(gc_km(a, b) * 1.22, 1)


def in_quiet(quiet, dt):
    s, e = (hm(x) for x in quiet.split("-"))
    t = dt.hour * 60 + dt.minute
    return (t >= s or t < e) if s > e else (s <= t < e)


class Report:
    def __init__(self):
        self.errors, self.checked = [], Counter()

    def check(self, area, ok, msg):
        self.checked[area] += 1
        if not ok:
            self.errors.append(f"[{area}] {msg}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data"))
    ap.add_argument("--now", help="the time a run reached, e.g. 2026-12-16T10:40+01:00 (default: the mock clock)")
    args = ap.parse_args()
    D = args.data
    pol = json.load(open(os.path.join(D, "policies.json"), encoding="utf-8"))
    clock = parse(pol["mock_clock"])
    now = parse(args.now) if args.now else clock
    if now < clock:
        sys.exit("--now is earlier than the mock clock")
    T = {n: load(D, n + ".csv") for n in (
        "accounts", "sites", "contacts", "drivers", "driver_documents", "applications", "onboarding_slots", "moves",
        "offers", "carriers", "carrier_loads", "incidents", "handoffs", "handoff_queues", "suppression", "message_log")}
    acc = {r["account_id"]: r for r in T["accounts"]}
    site = {r["site_id"]: r for r in T["sites"]}
    ct = {r["contact_id"]: r for r in T["contacts"]}
    drv = {r["driver_id"]: r for r in T["drivers"]}
    mv = {r["move_id"]: r for r in T["moves"]}
    app = {r["application_id"]: r for r in T["applications"]}
    slot = {r["slot_id"]: r for r in T["onboarding_slots"]}
    load_ = {r["load_id"]: r for r in T["carrier_loads"]}
    carrier = {r["carrier_id"]: r for r in T["carriers"]}
    inc = {r["incident_id"]: r for r in T["incidents"]}
    ho = {r["handoff_id"]: r for r in T["handoffs"]}
    queues = {r["queue_id"] for r in T["handoff_queues"]}
    docs = {(r["driver_id"], r["document"]): r for r in T["driver_documents"]}
    R = Report()

    bands = pol["distance_bands_km"]
    festive = set(pol["festive_dates"])
    prem = pol["driver_premiums"]
    express_h = pol["quote_rules"]["express_if_booked_less_than_hours_before_pickup"]
    long_trip = pol["offer_eligibility"]["long_trip_over_km"]
    radius = pol["offer_eligibility"]["radius_km"]
    caps = pol["campaign_caps"]
    call_from, call_to = (hm(x) for x in caps["calling_window_local"])
    pay = pol["driver_pay"]
    last_band = bands[-1][1]

    def band(d):
        for i, (lo, hi) in enumerate(bands):
            if lo <= d <= hi:
                return i
        return None

    def card_price(d, card):
        c, i = pol["rate_cards"][card], band(d)
        if i is None:
            return round(c["bands_eur"][-1] + (d - last_band) * c["per_km_eur_above_last_band"])
        return c["bands_eur"][i]

    def base_pay(d):
        i = band(d)
        if i is None:
            return round(pay["bands_eur"][-1] + (d - last_band) * pay["per_km_eur_above_last_band"])
        return pay["bands_eur"][i]

    def rad(m):
        return radius["trips_over_320_km"] if int(m["distance_km"]) > long_trip else radius["trips_up_to_320_km"]

    def ll(r):
        return float(r["lat"]), float(r["lon"])

    def suppressed(subject, channel, when):
        for s in T["suppression"]:
            if s["subject_id"] == subject and s["channel"] in ("all", channel) and s["since"] <= when.date().isoformat():
                return True
        return False

    # ------------------------------------------------------------------ references and vocabularies
    for m in T["moves"]:
        i = m["move_id"]
        R.check("refs", m["account_id"] in acc, f"{i}: unknown account {m['account_id']}")
        for k in ("origin_site_id", "destination_site_id"):
            R.check("refs", m[k] in site, f"{i}: unknown site {m[k]}")
        R.check("refs", m["requested_by"] in ct, f"{i}: unknown requester {m['requested_by']}")
        for k in ("origin_contact_id", "destination_contact_id"):
            R.check("refs", not m[k] or m[k] in ct, f"{i}: unknown {k} {m[k]}")
        R.check("refs", not m["driver_id"] or m["driver_id"] in drv, f"{i}: unknown driver {m['driver_id']}")
        R.check("refs", not m["carrier_load_id"] or m["carrier_load_id"] in load_, f"{i}: unknown load")
        R.check("vocab", m["status"] in MOVE_STATUSES, f"{i}: unknown status {m['status']}")
        if m["return_pair_move_id"]:
            p = mv.get(m["return_pair_move_id"])
            R.check("pairs", p is not None and p["return_pair_move_id"] == i, f"{i}: pair link is not symmetric")
            if p:
                R.check("pairs", p["origin_site_id"] == m["destination_site_id"] and p["destination_site_id"] == m["origin_site_id"],
                        f"{i}: pair legs are not reversed")
    for c in T["contacts"]:
        R.check("refs", c["account_id"] in acc, f"{c['contact_id']}: unknown account {c['account_id']}")
        R.check("refs", not c["site_id"] or c["site_id"] in site, f"{c['contact_id']}: unknown site {c['site_id']}")
        dom = acc[c["account_id"]]["email_domain"] if c["account_id"] in acc else ""
        R.check("emails", c["email"].endswith((".example.com", ".example.org")), f"{c['contact_id']}: email outside example domains")
        if c["contact_authority"] == "employee" and dom:
            R.check("emails", c["email"].endswith("@" + dom), f"{c['contact_id']}: email domain differs from its account's")
    emails = Counter(c["email"] for c in T["contacts"])
    R.check("emails", all(v == 1 for v in emails.values()), f"duplicate emails: {[k for k, v in emails.items() if v > 1]}")
    names = Counter()
    for tbl, key in (("contacts", "contact_id"), ("drivers", "driver_id"), ("applications", "application_id")):
        for r in T[tbl]:
            toks = r["last_name"].split()
            names[(r["first_name"], " ".join(toks[:2]) if toks[0] == "El" else toks[0])] += 1
    # windows meet the site's opening hours (a private address: 08:00-20:00)
    WD = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    def spans(hours):
        res = {d: [] for d in range(7)}
        for part in ("Mon-Sun 08:00-20:00" if hours == "by appointment" else hours).split(";"):
            days, sp = part.strip().split(" ", 1)
            a, b = (days.split("-") + [days])[:2]
            for x in sp.split(" and "):
                h1, h2 = x.strip().split("-")
                for d in range(WD.index(a), WD.index(b) + 1):
                    res[d].append((int(h1[:2]) * 60 + int(h1[3:]), int(h2[:2]) * 60 + int(h2[3:])))
        return res

    def inside(hours, start, end):
        st, en = datetime.fromisoformat(start), datetime.fromisoformat(end)
        a0 = st.hour * 60 + st.minute
        a1 = a0 + int((en - st).total_seconds() // 60)
        return any(a <= a0 and a1 <= b for a, b in spans(hours)[st.weekday()])

    st_ = {x["site_id"]: x for x in T["sites"]}
    for m in T["moves"]:
        R.check("windows", inside(st_[m["origin_site_id"]]["opening_hours"], m["pickup_window_start"], m["pickup_window_end"]),
                f"{m['move_id']}: the pickup window falls outside the opening hours of {m['origin_site_id']}")
        R.check("windows", inside(st_[m["destination_site_id"]]["opening_hours"], m["delivery_window_start"],
                                  m["delivery_window_end"]),
                f"{m['move_id']}: the delivery window falls outside the opening hours of {m['destination_site_id']}")
    R.check("people", all(n == 1 for n in names.values()),
            f"people who share a first name and a first surname: {[' '.join(k) for k, n in names.items() if n > 1]}")
    named = Counter()
    for m in T["moves"]:
        for k in ("origin_contact_id", "destination_contact_id"):
            named[m[k]] += 1
    for c in T["contacts"]:
        if c["permission_scope"] == "one_move":
            R.check("people", named[c["contact_id"]] == 1,
                    f"{c['contact_id']}: named for one move but appears on {named[c['contact_id']]}")
    for x in T["sites"]:
        if x["type"] == "private_address":
            n = sum(1 for m in T["moves"] if x["site_id"] in (m["origin_site_id"], m["destination_site_id"]))
            R.check("people", n == 1, f"{x['site_id']}: a private address used by {n} moves")
    for o in T["offers"]:
        R.check("refs", o["move_id"] in mv and o["driver_id"] in drv, f"{o['offer_id']}: unknown move or driver")
        R.check("vocab", o["status"] in OFFER_STATUSES, f"{o['offer_id']}: unknown status {o['status']}")
    for x in T["incidents"]:
        R.check("refs", x["move_id"] in mv, f"{x['incident_id']}: unknown move")
        R.check("refs", not x["handoff_id"] or x["handoff_id"] in ho, f"{x['incident_id']}: unknown handoff")
    for h in T["handoffs"]:
        R.check("refs", h["queue_id"] in queues, f"{h['handoff_id']}: unknown queue")
        tab = {"move": mv, "incident": inc, "application": app, "driver": drv, "load": load_}.get(h["subject_type"], {})
        R.check("refs", h["subject_id"] in tab, f"{h['handoff_id']}: unknown subject {h['subject_id']}")
    for g in T["message_log"]:
        R.check("refs", g["to"] in ct or g["to"] in drv or g["to"] in app or g["to"] in carrier,
                f"{g['message_id']}: unknown recipient")
        R.check("refs", g["about"] in mv or g["about"] in app or g["about"] in load_, f"{g['message_id']}: unknown subject")

    # ------------------------------------------------------------------ moves: time, price, people
    for m in T["moves"]:
        i, st = m["move_id"], m["status"]
        cr, ps, pe = parse(m["created_at"]), parse(m["pickup_window_start"]), parse(m["pickup_window_end"])
        ds, de, lu = parse(m["delivery_window_start"]), parse(m["delivery_window_end"]), parse(m["last_update_at"])
        km = int(m["distance_km"])
        R.check("times", cr < ps, f"{i}: created after its pickup")
        R.check("times", cr <= now and lu <= now, f"{i}: created or updated after the run's time")
        R.check("times", ps < pe <= ds < de, f"{i}: windows out of order")
        R.check("times", ps.weekday() != 6, f"{i}: pickup on a Sunday")
        if st == "delivered":
            R.check("times", de <= clock, f"{i}: delivered but its delivery window is still ahead")
        if st == "in_transit":
            R.check("times", ps <= clock < de, f"{i}: in transit outside its own windows")
        if st in ("requested", "offering", "unfilled", "filled", "driver_confirmed", "awaiting_carrier", "readiness_failed"):
            R.check("times", ps > clock, f"{i}: {st} but the pickup has passed")
        travel_h = (ds - pe).total_seconds() / 3600
        R.check("times", travel_h * 110 >= km, f"{i}: {km} km between pickup end and delivery start is faster than 110 km/h")
        cross = site[m["destination_site_id"]]["country"] != "ES" or site[m["origin_site_id"]]["country"] != "ES"
        R.check("moves", m["cross_border"] == str(cross).lower(), f"{i}: cross_border flag wrong")
        a = acc[m["account_id"]]
        R.check("moves", m["cancellation_policy"] == a["cancellation_policy"], f"{i}: cancellation policy differs from the account's")
        exp = (ps - cr) < timedelta(hours=express_h)
        R.check("price", m["express"] == str(exp).lower(), f"{i}: express flag wrong")
        if m["mode"] == "driven" and not cross:
            want = card_price(km, a["rate_card"])
            if exp:
                want += pol["rate_cards"][a["rate_card"]]["express_eur"]
            if ps.weekday() >= 5 or ps.date().isoformat() in festive:
                want += pol["rate_cards"][a["rate_card"]]["weekend_or_festive_pickup_eur"]
            R.check("price", m["quoted_price_eur"] == str(want), f"{i}: quoted {m['quoted_price_eur']}, the card gives {want}")
        else:
            R.check("price", m["quoted_price_eur"] == "" and m["price_note"], f"{i}: truck or cross-border move with an automatic price")
        req = ct.get(m["requested_by"])
        if req:
            R.check("people", req["account_id"] == m["account_id"], f"{i}: requester belongs to another account")
            R.check("people", "create" in req["permissions"].split(";"), f"{i}: requester lacks the create permission")
            if req["permission_scope"] == "site":
                R.check("people", req["site_id"] in (m["origin_site_id"], m["destination_site_id"]),
                        f"{i}: site-scoped requester outside its site")
        # driver and status
        if st in HAS_DRIVER:
            R.check("fill", bool(m["driver_id"]), f"{i}: {st} without a driver")
        else:
            R.check("fill", not m["driver_id"], f"{i}: {st} but a driver is set")
        R.check("fill", (st == "unfilled") == bool(m["unfilled_reason"]), f"{i}: unfilled_reason does not match the status")
        R.check("fill", (st == "readiness_failed") == bool(m["readiness_failure_reason"]),
                f"{i}: readiness_failure_reason does not match the status")
        if m["mode"] == "driven" and st != "cancelled":
            R.check("caps", m["offer_cap_eur"] != "" and int(m["offer_cap_eur"]) >= base_pay(km) and m["cap_set_by"],
                    f"{i}: missing cap, cap below base pay, or no one set it")
        if m["mode"] == "truck":
            R.check("trucks", m["status"] in ("awaiting_carrier", "cancelled", "delivered") and m["carrier_load_id"],
                    f"{i}: truck move without a load")
        if st == "cancelled":
            ca = parse(m["cancelled_at"]) if m["cancelled_at"] else None
            R.check("cancel", ca is not None and m["cancelled_by"] in ct, f"{i}: cancelled without time or person")
            if ca:
                p = pol["cancellation_policies"][m["cancellation_policy"]]
                h = (ps - ca).total_seconds() / 3600
                fee = 0 if h >= p["free_from_hours_before_pickup"] else (p["fee_eur"] if h >= p["late_from_hours"] else p["late_fee_eur"])
                R.check("cancel", m["cancellation_fee_eur"] == str(fee), f"{i}: fee {m['cancellation_fee_eur']}, the policy gives {fee}")
                who = ct.get(m["cancelled_by"])
                R.check("cancel", who is not None and "cancel" in who["permissions"].split(";"), f"{i}: cancelled by someone without the permission")
        else:
            R.check("cancel", not m["cancelled_at"] and not m["cancellation_fee_eur"], f"{i}: cancellation fields on a live move")

    # ------------------------------------------------------------------ no driver on two moves at once
    blocked = defaultdict(list)
    for m in T["moves"]:
        if m["driver_id"] and m["status"] in HAS_DRIVER:
            start = parse(m["pickup_window_start"]) - timedelta(hours=1)
            end = parse(m["delivery_window_end"])
            p = mv.get(m["return_pair_move_id"])
            chained = p is not None and p["driver_id"] == m["driver_id"] and parse(p["pickup_window_start"]) > end
            if not chained:
                end += timedelta(hours=int(m["distance_km"]) / 85)
            blocked[m["driver_id"]].append((start, end, m["move_id"]))
    for did, ws in blocked.items():
        ws.sort()
        for (s1, e1, m1), (s2, e2, m2) in zip(ws, ws[1:]):
            R.check("overlap", s2 >= e1, f"{did}: {m1} and {m2} overlap")

    # ------------------------------------------------------------------ offers
    by_move = defaultdict(list)
    for o in T["offers"]:
        by_move[o["move_id"]].append(o)
    calls = Counter()
    driving = defaultdict(list)
    for m in T["moves"]:
        if m["driver_id"] and m["status"] in ("filled", "driver_confirmed", "in_transit", "delivered", "readiness_failed"):
            driving[m["driver_id"]].append((parse(m["pickup_window_start"]), parse(m["delivery_window_end"]), m["move_id"]))
    for o in T["offers"]:
        i, m, d = o["offer_id"], mv.get(o["move_id"]), drv.get(o["driver_id"])
        if not m or not d:
            continue
        sent = parse(o["sent_at"])
        calls[(o["driver_id"], sent.date())] += 1
        km, ps = int(m["distance_km"]), parse(m["pickup_window_start"])
        R.check("offers", sent <= now and sent < ps, f"{i}: sent after the run's time or after the pickup")
        R.check("offers", not o["closed_at"] or parse(o["closed_at"]) >= sent, f"{i}: closed before it was sent")
        R.check("offers", (o["status"] == "pending") == (o["closed_at"] == ""), f"{i}: closed_at does not match the status")
        R.check("pay", o["base_pay_eur"] == str(base_pay(km)), f"{i}: base pay {o['base_pay_eur']}, the table gives {base_pay(km)}")
        got = dict(kv.split(":") for kv in o["premiums"].split(";") if kv)
        want = {}
        if ps - sent <= timedelta(hours=prem["short_notice"]["within_hours"]):
            want["short_notice"] = str(prem["short_notice"]["eur"])
        if km > prem["long_one_way"]["over_km"] and not m["return_pair_move_id"]:
            want["long_one_way"] = str(prem["long_one_way"]["eur"])
        if ps.date().isoformat() in festive:
            want["festive"] = str(prem["festive"]["eur"])
        if "return_chain" in got:
            R.check("pay", bool(m["return_pair_move_id"]) and got["return_chain"] == str(prem["return_chain"]["eur"]),
                    f"{i}: return_chain on a move with no pair")
            want["return_chain"] = got["return_chain"]
        R.check("pay", got == want, f"{i}: premiums {got}, the rules give {want}")
        total = int(o["base_pay_eur"]) + sum(int(v) for v in got.values())
        R.check("pay", o["offered_total_eur"] == str(total), f"{i}: total {o['offered_total_eur']} is not base plus premiums")
        cap = int(m["offer_cap_eur"]) if m["offer_cap_eur"] else None
        if cap is not None:
            R.check("caps", int(o["offered_total_eur"]) <= cap, f"{i}: offered above the move's cap")
            if o["raised_to_eur"]:
                R.check("caps", total < int(o["raised_to_eur"]) <= cap, f"{i}: raise above the cap or not a raise")
        # eligibility at the time of the offer
        R.check("eligibility", d["status"] == "active" and d["offers_consent"] == "true", f"{i}: driver not active or without consent")
        lic = docs.get((o["driver_id"], "driving_licence"))
        R.check("eligibility", lic is not None and lic["status"] == "valid" and lic["expires_on"] >= ps.date().isoformat(),
                f"{i}: driver's licence not valid on the move date")
        R.check("eligibility", int(d["max_trip_km_preference"]) >= km, f"{i}: trip longer than the driver's own maximum")
        if o["status"] == "pending":
            s0 = ps - timedelta(hours=1)
            e0 = parse(m["delivery_window_end"]) + timedelta(hours=km / 85)
            clash = [x for s1, e1, x in blocked.get(o["driver_id"], [])
                     if x not in (m["move_id"], m["return_pair_move_id"]) and not (e0 <= s1 or s0 >= e1)]
            R.check("eligibility", not clash, f"{i}: pending offer to a driver already on {', '.join(clash)} at that time")
        R.check("eligibility", not suppressed(o["driver_id"], o["channel"], sent), f"{i}: driver suppressed when contacted")
        t = sent.hour * 60 + sent.minute
        R.check("calling", sent.weekday() != 6 and call_from <= t < call_to, f"{i}: sent outside calling hours")
        R.check("calling", not in_quiet(d["quiet_hours"], sent), f"{i}: sent inside the driver's quiet hours")
        on = [x for a, b, x in driving.get(o["driver_id"], []) if a <= sent <= b and x not in (m["move_id"], m["return_pair_move_id"])]
        R.check("calling", not on, f"{i}: offer call to a driver who was driving {', '.join(on)} at the time")
        dist = near_km(ll(d), ll(site[m["origin_site_id"]]))
        mo = re.match(r"([\d.]+) km from the pickup, (within|beyond) the (\d+) km radius", o["eligibility_reason"])
        R.check("eligibility", mo is not None, f"{i}: eligibility reason not in the standard form")
        if mo:
            R.check("eligibility", abs(float(mo.group(1)) - dist) <= 0.15, f"{i}: reason says {mo.group(1)} km, the map gives {dist}")
            R.check("eligibility", int(mo.group(3)) == rad(m), f"{i}: wrong radius in the reason")
            inside = dist <= rad(m)
            R.check("eligibility", inside == (mo.group(2) == "within"), f"{i}: within/beyond does not match the distance")
            if not inside:
                R.check("eligibility", "person on the desk" in o["eligibility_reason"], f"{i}: beyond the radius without a person")
    for (did, day), n in calls.items():
        R.check("calling", n <= caps["max_calls_per_driver_per_day"], f"{did}: {n} offer calls on {day}")
    for mid, os_ in by_move.items():
        m = mv[mid]
        rounds = Counter(o["round"] for o in os_)
        R.check("campaign", all(n <= caps["drivers_per_round"] for n in rounds.values()), f"{mid}: a round with too many drivers")
        R.check("campaign", max(int(r) for r in rounds) <= caps["max_rounds_before_handoff"], f"{mid}: too many rounds")
        for r in rounds:
            seq = sorted((o for o in os_ if o["round"] == r), key=lambda o: o["sent_at"])
            ds = [near_km(ll(drv[o["driver_id"]]), ll(site[m["origin_site_id"]])) for o in seq]
            R.check("campaign", ds == sorted(ds), f"{mid}: round {r} not in location order")
        acc_ = [o for o in os_ if o["status"] == "accepted"]
        R.check("fill", len(acc_) <= 1, f"{mid}: more than one accepted offer")
        if acc_:
            a = acc_[0]
            R.check("fill", m["status"] in HAS_DRIVER | {"cancelled"} and m["driver_id"] in ("", a["driver_id"]),
                    f"{mid}: accepted offer does not match the move's driver or status")
            if m["status"] != "cancelled":
                R.check("fill", m["driver_id"] == a["driver_id"], f"{mid}: move driver differs from the accepted offer")
                R.check("fill", m["driver_premiums"] == a["premiums"], f"{mid}: move premiums differ from the accepted offer")
            t_acc = parse(a["closed_at"])
            for o in os_:
                if o is a:
                    continue
                R.check("fill", o["status"] != "pending", f"{mid}: {o['offer_id']} still pending after a fill")
                R.check("fill", parse(o["sent_at"]) <= t_acc, f"{mid}: {o['offer_id']} sent after the move filled")
                if o["status"] == "withdrawn":
                    R.check("fill", timedelta(0) <= parse(o["closed_at"]) - t_acc <= timedelta(minutes=2),
                            f"{mid}: {o['offer_id']} not withdrawn within 2 minutes of the fill")
        if any(o["status"] == "pending" for o in os_):
            R.check("fill", m["status"] == "offering", f"{mid}: pending offers on a move that is {m['status']}")
        if any(o["status"] == "released" for o in os_):
            R.check("fill", m["status"] == "unfilled" and m["unfilled_reason"] == "driver_released", f"{mid}: release not reflected")
    for m in T["moves"]:
        os_ = by_move.get(m["move_id"], [])
        if m["status"] == "offering":
            R.check("fill", any(o["status"] == "pending" for o in os_), f"{m['move_id']}: offering without a pending offer")
        if m["status"] in HAS_DRIVER:
            R.check("fill", any(o["status"] == "accepted" and o["driver_id"] == m["driver_id"] for o in os_),
                    f"{m['move_id']}: driver set without an accepted offer")
        if m["status"] in ("requested", "awaiting_carrier") or m["unfilled_reason"] == "no_campaign_yet":
            R.check("fill", not os_, f"{m['move_id']}: offers on a move with no campaign")

    # ------------------------------------------------------------------ drivers
    for d in T["drivers"]:
        did = d["driver_id"]
        lic = docs.get((did, "driving_licence"))
        R.check("drivers", lic is not None, f"{did}: no driving licence record")
        if lic and lic["status"] == "expired":
            R.check("drivers", lic["expires_on"] < clock.date().isoformat(), f"{did}: licence marked expired with a future date")
        done = [m for m in T["moves"] if m["driver_id"] == did and m["status"] == "delivered"]
        dec = [m for m in done if m["pickup_window_start"][:7] == clock.strftime("%Y-%m")]
        R.check("drivers", int(d["moves_completed_this_month"]) >= len(dec), f"{did}: month count below the delivered moves")
        R.check("drivers", int(d["moves_completed_total"]) >= int(d["moves_completed_this_month"]), f"{did}: total below month")
        if done:
            R.check("drivers", d["last_move_on"] >= max(m["pickup_window_start"][:10] for m in done), f"{did}: last_move_on too early")
        if d["status"] != "active":
            R.check("drivers", not any(m["driver_id"] == did and m["status"] in HAS_DRIVER - {"delivered"} for m in T["moves"]),
                    f"{did}: inactive driver on an open move")

    # ------------------------------------------------------------------ trucks
    for l in T["carrier_loads"]:
        ids = [x for x in l["move_ids"].split(";") if x]
        R.check("trucks", all(x in mv and mv[x]["mode"] == "truck" and mv[x]["carrier_load_id"] == l["load_id"] for x in ids),
                f"{l['load_id']}: a listed move is unknown, not a truck move or points to another load")
        R.check("trucks", int(l["vehicles"]) == len(ids), f"{l['load_id']}: vehicle count differs from its moves")
        R.check("trucks", all(x in mv and mv[x]["pickup_window_start"] <= l["load_window_start"] < l["load_window_end"]
                              <= mv[x]["pickup_window_end"] for x in ids),
                f"{l['load_id']}: the load window falls outside a car's pickup window")
        c = carrier.get(l["carrier_id"])
        R.check("trucks", c is not None and len(ids) <= int(c["capacity_per_truck"]), f"{l['load_id']}: over the truck's capacity")

    # ------------------------------------------------------------------ applications and slots
    use = Counter(a["onboarding_slot_id"] for a in T["applications"] if a["onboarding_slot_id"])
    for a in T["applications"]:
        R.check("applications", (a["stage"] == "onboarding_booked") == bool(a["onboarding_slot_id"]),
                f"{a['application_id']}: slot does not match the stage")
        R.check("applications", not a["onboarding_slot_id"] or a["onboarding_slot_id"] in slot, f"{a['application_id']}: unknown slot")
    for s in T["onboarding_slots"]:
        R.check("applications", use[s["slot_id"]] <= int(s["booked"]) <= int(s["capacity"]), f"{s['slot_id']}: bookings out of range")
        R.check("applications", parse(s["starts_at"]) > clock, f"{s['slot_id']}: slot in the past")

    # ------------------------------------------------------------------ suppression and messages
    for g in T["message_log"]:
        R.check("suppression", not suppressed(g["to"], g["channel"], parse(g["at"])), f"{g['message_id']}: sent to a suppressed subject")
        R.check("times", parse(g["at"]) <= now, f"{g['message_id']}: after the run's time")
    for a in T["applications"]:
        if a["do_not_contact"] == "true":
            R.check("suppression", any(s["subject_id"] == a["application_id"] for s in T["suppression"]),
                    f"{a['application_id']}: do_not_contact without a suppression row")

    # ------------------------------------------------------------------ incidents and handoffs
    for x in T["incidents"]:
        m = mv.get(x["move_id"])
        if not m:
            continue
        op = parse(x["opened_at"])
        late_ok = x["category"] == "damage_claim" and m["status"] == "delivered"  # a claim may come after delivery
        R.check("incidents", parse(m["pickup_window_start"]) <= op and
                (late_ok or op <= parse(m["delivery_window_end"]) + timedelta(hours=2)),
                f"{x['incident_id']}: opened outside the move's own time")
        R.check("incidents", op <= now, f"{x['incident_id']}: opened after the run's time")
        R.check("incidents", x["liability"] == "not_assessed", f"{x['incident_id']}: liability decided in the record")
        if x["reported_by"] == "driver":
            R.check("incidents", bool(m["driver_id"]), f"{x['incident_id']}: reported by a driver on a move with none")
        if x["handoff_id"] in ho:
            h = ho[x["handoff_id"]]
            want = "QU-CLAIMS" if x["category"] in ("minor_collision", "damage_claim") else ("QU-OPS", "QU-NIGHT")
            R.check("handoffs", h["queue_id"] in (want if isinstance(want, tuple) else (want,)),
                    f"{x['incident_id']}: {x['category']} handed to {h['queue_id']}")
            R.check("handoffs", h["subject_id"] == x["incident_id"], f"{x['incident_id']}: handoff points elsewhere")
    for h in T["handoffs"]:
        c = parse(h["created_at"])
        R.check("handoffs", c <= now, f"{h['handoff_id']}: created after the run's time")
        if h["status"] == "acknowledged":
            R.check("handoffs", bool(h["acknowledged_by"]) and parse(h["acknowledged_at"]) >= c,
                    f"{h['handoff_id']}: acknowledgement missing or before creation")
            if h["queue_id"] == "QU-OPS":
                R.check("handoffs", c.weekday() != 6 and 7 <= c.hour < 21, f"{h['handoff_id']}: QU-OPS used outside its hours")

    total = sum(R.checked.values())
    print(f"Checked {total} rules over {len(T['moves'])} moves, {len(T['offers'])} offers and {len(T['drivers'])} drivers.")
    for area, n in sorted(R.checked.items()):
        bad = sum(1 for e in R.errors if e.startswith(f"[{area}]"))
        print(f"  {area:<13} {n:>6} checks  {bad:>3} errors")
    for e in R.errors[:200]:
        print(e)
    if len(R.errors) > 200:
        print(f"... and {len(R.errors) - 200} more")
    print("OK: the pack is consistent." if not R.errors else f"{len(R.errors)} errors.")
    sys.exit(0 if not R.errors else 1)


if __name__ == "__main__":
    main()
