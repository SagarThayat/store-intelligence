"""
pipeline/pos_correlator.py — POS correlation for Brigade Road CSV.

CSV columns: order_id, coupon_code, offer_name, discount_details, invoice_number,
invoice_type, order_date, order_time, return_id, store_id, store_name, city,
customer_name, customer_phone, sku, product_id, ean, product_name, brand_name,
dep_name, sub_category, brand_type, tax, salesperson, qty, GMV, NMV,
coupon_amount, item_promo_amount, amt_without_tax, total_amount, pb_eb_sales,
week_assigned, tax_multiplier, taxable_amount, tax_amount
"""
from __future__ import annotations
import csv, json, uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional


def load_pos_transactions_brigade(csv_path: str, store_id: str = "ST1008") -> list[dict]:
    """Load POS transactions from Brigade Road CSV format."""
    transactions = []
    with open(csv_path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            # Filter by store
            if row.get("store_id", "").strip() != store_id:
                continue
            try:
                order_date = row.get("order_date", "").strip()
                order_time = row.get("order_time", "").strip()

                # Parse date (may be ########)
                ts = None
                if order_date and order_date != "########":
                    for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y"):
                        try:
                            dt = datetime.strptime(f"{order_date} {order_time}", f"{fmt} %H:%M:%S")
                            ts = dt.replace(tzinfo=timezone.utc)
                            break
                        except ValueError:
                            continue

                if ts is None:
                    continue

                gmv = float(str(row.get("GMV", "0")).replace(",","") or 0)
                transactions.append({
                    "transaction_id": str(row.get("invoice_number","")).strip() or str(uuid.uuid4()),
                    "store_id": store_id,
                    "timestamp": ts,
                    "basket_value": gmv,
                    "brand": row.get("brand_name","").strip(),
                    "category": row.get("dep_name","").strip(),
                    "salesperson": row.get("salesperson","").strip(),
                })
            except Exception:
                continue

    print(f"  Loaded {len(transactions)} POS transactions for {store_id}")
    return sorted(transactions, key=lambda x: x["timestamp"])


def load_events(jsonl_path: str, store_id: str) -> list[dict]:
    events = []
    with open(jsonl_path) as f:
        for line in f:
            line = line.strip()
            if not line: continue
            try:
                ev = json.loads(line)
                if ev.get("store_id") == store_id:
                    events.append(ev)
            except: pass
    return events


def correlate(events, transactions, window_minutes=5):
    """Correlate POS transactions with visitor billing zone events."""
    window = timedelta(minutes=window_minutes)
    billing_events = defaultdict(list)

    for ev in events:
        if ev.get("is_staff"): continue
        zone = str(ev.get("zone_id","")).upper()
        if ev.get("event_type") in ("BILLING_QUEUE_JOIN","ZONE_ENTER") and (
            "BILLING" in zone or "CASH" in zone
        ):
            try:
                ts = datetime.fromisoformat(ev["timestamp"].replace("Z","+00:00"))
                billing_events[ev["visitor_id"]].append(ts)
            except: pass

    converted: set[str] = set()
    attributed = []

    for txn in transactions:
        txn_ts = txn["timestamp"]
        ws = txn_ts - window
        candidates = []
        for vid, times in billing_events.items():
            for bt in times:
                if ws <= bt <= txn_ts:
                    candidates.append((vid, bt))
        if candidates:
            best, _ = min(candidates, key=lambda x: abs((txn_ts - x[1]).total_seconds()))
            converted.add(best)
            attributed.append({**txn, "attributed_visitor_id": best,
                                "timestamp": txn["timestamp"].isoformat()})

    # Abandon detection
    abandon_events = []
    for vid, times in billing_events.items():
        if vid in converted: continue
        for bt in times:
            if not any(bt <= t["timestamp"] <= bt + window for t in transactions):
                abandon_events.append({"visitor_id": vid, "billing_entry_ts": bt.isoformat()})

    return list(converted), attributed, abandon_events


# Backwards compat alias
def load_pos_transactions(csv_path, store_id):
    return load_pos_transactions_brigade(csv_path, store_id)
