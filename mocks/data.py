"""
Mock order dataset for the OrderSync case study.

Generates ~120 orders across a Friday-to-Monday window.
The dataset includes realistic order data and edge cases you might
encounter in production.
"""

from datetime import datetime, timedelta
import random
import copy

random.seed(42)  # Deterministic for reproducibility

# --- Constants ---

SKUS = {
    "GRNS-DTC-30CT": {"name": "Grüns Daily Gummies 30ct", "price": 39.99, "fulfil_sku": "GRNS-30CT"},
    "GRNS-DTC-60CT": {"name": "Grüns Daily Gummies 60ct", "price": 69.99, "fulfil_sku": "GRNS-60CT"},
    "GRNS-VARIETY-3PK": {"name": "Grüns Variety 3-Pack", "price": 99.99, "fulfil_sku": "GRNS-VAR3"},
    "GRNS-COSTCO-35CT": {"name": "Grüns Costco 35ct", "price": 34.99, "fulfil_sku": "GRNS-C35"},
    "GRNS-GIFT-SET": {"name": "Grüns Gift Set", "price": 49.99, "fulfil_sku": None},
}

CHANNELS = ["web", "subscription", "subscription", "subscription", "web"]  # Weighted toward subscriptions

STATUSES = {
    "confirmed": 60,  # weight
    "pending": 10,
    "cancelled": 5,
    "partially_refunded": 5,
    "unfulfilled": 20,
}

# --- Time window ---
# Friday 6 PM ET (11 PM UTC) through Monday 6 AM ET (11 AM UTC)
WINDOW_START = datetime(2026, 3, 27, 23, 0, 0)  # Friday 11 PM UTC
WINDOW_END = datetime(2026, 3, 30, 11, 0, 0)  # Monday 11 AM UTC


def _weighted_choice(options_weights: dict) -> str:
    items = list(options_weights.keys())
    weights = list(options_weights.values())
    return random.choices(items, weights=weights, k=1)[0]


def _random_timestamp(start: datetime, end: datetime) -> datetime:
    delta = end - start
    random_seconds = random.randint(0, int(delta.total_seconds()))
    return start + timedelta(seconds=random_seconds)


def _generate_customer():
    first_names = ["Alex", "Jordan", "Taylor", "Morgan", "Casey", "Riley", "Quinn", "Avery", "Sage", "Drew"]
    last_names = ["Chen", "Patel", "Johnson", "Kim", "Rodriguez", "O'Brien", "Washington", "Nakamura", "Singh", "Lee"]
    first = random.choice(first_names)
    last = random.choice(last_names)
    return {
        "id": random.randint(100000, 999999),
        "email": f"{first.lower()}.{last.lower()}@example.com",
        "first_name": first,
        "last_name": last,
    }


def _generate_line_items(order_num: int):
    num_items = random.choices([1, 2, 3], weights=[60, 30, 10], k=1)[0]
    items = []
    used_skus = set()
    for _ in range(num_items):
        available = [s for s in SKUS if s not in used_skus]
        if not available:
            break
        sku = random.choice(available)
        used_skus.add(sku)
        qty = random.choices([1, 2, 3], weights=[70, 20, 10], k=1)[0]
        items.append(
            {
                "sku": sku,
                "name": SKUS[sku]["name"],
                "quantity": qty,
                "unit_price": SKUS[sku]["price"],
                "total_price": round(SKUS[sku]["price"] * qty, 2),
            }
        )
    return items


def _generate_base_orders(count: int = 110) -> list:
    """Generate the base set of normal orders."""
    orders = []
    for i in range(count):
        order_id = 5000000 + i
        created_at = _random_timestamp(WINDOW_START, WINDOW_END)
        updated_at = created_at + timedelta(minutes=random.randint(0, 120))

        channel = random.choice(CHANNELS)
        status = _weighted_choice(STATUSES)
        line_items = _generate_line_items(i)

        # Set fulfillment_status based on order status
        if status == "confirmed":
            fulfillment_status = random.choice(["fulfilled", "partial", None, None, None])
        elif status == "cancelled":
            fulfillment_status = None
        else:
            fulfillment_status = None

        order = {
            "id": order_id,
            "order_number": 1000 + i,
            "created_at": created_at.isoformat() + "Z",
            "updated_at": updated_at.isoformat() + "Z",
            "status": status,
            "financial_status": "paid" if status != "cancelled" else "refunded",
            "fulfillment_status": fulfillment_status,
            "channel": channel,
            "source": "skio" if channel == "subscription" else "web",
            "customer": _generate_customer(),
            "line_items": line_items,
            "subtotal": round(sum(li["total_price"] for li in line_items), 2),
            "total_tax": round(sum(li["total_price"] for li in line_items) * 0.08, 2),
            "total_price": round(sum(li["total_price"] for li in line_items) * 1.08, 2),
            "shipping_address": {
                "address1": f"{random.randint(100, 9999)} Main St",
                "city": random.choice(["Los Angeles", "New York", "Chicago", "Austin", "Denver"]),
                "state": random.choice(["CA", "NY", "IL", "TX", "CO"]),
                "zip": f"{random.randint(10000, 99999)}",
                "country": "US",
            },
            "note": None,
            "tags": [],
        }
        orders.append(order)
    return orders


def _inject_edge_cases(orders: list) -> list:
    """Add some additional orders to the dataset."""
    edge_cases = []

    # Some orders appear more than once with different timestamps
    if len(orders) > 5:
        dup = copy.deepcopy(orders[3])
        dup["updated_at"] = (datetime.fromisoformat(dup["updated_at"].rstrip("Z")) + timedelta(seconds=2)).isoformat() + "Z"
        edge_cases.append(dup)

        dup2 = copy.deepcopy(orders[17])
        dup2["updated_at"] = (datetime.fromisoformat(dup2["updated_at"].rstrip("Z")) + timedelta(seconds=1)).isoformat() + "Z"
        edge_cases.append(dup2)

    # Modified subscription order
    if len(orders) > 10:
        mod_order = copy.deepcopy(orders[10])
        mod_order["updated_at"] = (datetime.fromisoformat(mod_order["created_at"].rstrip("Z")) + timedelta(hours=4)).isoformat() + "Z"
        mod_order["line_items"] = [
            {
                "sku": "GRNS-DTC-60CT",
                "name": "Grüns Daily Gummies 60ct",
                "quantity": 2,
                "unit_price": 69.99,
                "total_price": 139.98,
            }
        ]
        mod_order["subtotal"] = 139.98
        mod_order["total_tax"] = round(139.98 * 0.08, 2)
        mod_order["total_price"] = round(139.98 * 1.08, 2)
        mod_order["note"] = "Modified by Skio: product swap"
        mod_order["tags"] = ["skio_modified"]
        orders[10] = mod_order  # Replace the original with the modified version

    # Gift set order
    gift_order = {
        "id": 5000200,
        "order_number": 1200,
        "created_at": (WINDOW_START + timedelta(hours=12)).isoformat() + "Z",
        "updated_at": (WINDOW_START + timedelta(hours=12, minutes=30)).isoformat() + "Z",
        "status": "confirmed",
        "financial_status": "paid",
        "fulfillment_status": None,
        "channel": "web",
        "source": "web",
        "customer": _generate_customer(),
        "line_items": [
            {
                "sku": "GRNS-GIFT-SET",
                "name": "Grüns Gift Set",
                "quantity": 1,
                "unit_price": 49.99,
                "total_price": 49.99,
            }
        ],
        "subtotal": 49.99,
        "total_tax": 4.00,
        "total_price": 53.99,
        "shipping_address": {
            "address1": "742 Evergreen Terrace",
            "city": "Springfield",
            "state": "IL",
            "zip": "62704",
            "country": "US",
        },
        "note": None,
        "tags": [],
    }
    edge_cases.append(gift_order)

    # Cancelled order
    cancelled = {
        "id": 5000201,
        "order_number": 1201,
        "created_at": (WINDOW_START + timedelta(hours=6)).isoformat() + "Z",
        "updated_at": (WINDOW_START + timedelta(hours=20)).isoformat() + "Z",
        "status": "cancelled",
        "financial_status": "refunded",
        "fulfillment_status": None,
        "channel": "subscription",
        "source": "skio",
        "customer": _generate_customer(),
        "line_items": [
            {
                "sku": "GRNS-DTC-30CT",
                "name": "Grüns Daily Gummies 30ct",
                "quantity": 1,
                "unit_price": 39.99,
                "total_price": 39.99,
            }
        ],
        "subtotal": 39.99,
        "total_tax": 3.20,
        "total_price": 43.19,
        "shipping_address": {
            "address1": "123 Cancel Lane",
            "city": "Austin",
            "state": "TX",
            "zip": "73301",
            "country": "US",
        },
        "note": "Cancelled by customer via Skio portal",
        "tags": ["skio_cancelled"],
    }
    edge_cases.append(cancelled)

    # Order at window boundary
    boundary_early = {
        "id": 5000202,
        "order_number": 1202,
        "created_at": WINDOW_START.isoformat() + "Z",
        "updated_at": WINDOW_START.isoformat() + "Z",
        "status": "confirmed",
        "financial_status": "paid",
        "fulfillment_status": None,
        "channel": "web",
        "source": "web",
        "customer": _generate_customer(),
        "line_items": [{"sku": "GRNS-DTC-30CT", "name": "Grüns Daily Gummies 30ct", "quantity": 1, "unit_price": 39.99, "total_price": 39.99}],
        "subtotal": 39.99,
        "total_tax": 3.20,
        "total_price": 43.19,
        "shipping_address": {"address1": "1 Edge St", "city": "Denver", "state": "CO", "zip": "80201", "country": "US"},
        "note": None,
        "tags": [],
    }
    edge_cases.append(boundary_early)

    # Subscription renewals around midnight
    for i in range(8):
        midnight_order = {
            "id": 5000210 + i,
            "order_number": 1210 + i,
            "created_at": (datetime(2026, 3, 29, 0, 0, 0) + timedelta(seconds=random.randint(0, 600))).isoformat() + "Z",
            "updated_at": (datetime(2026, 3, 29, 0, 0, 0) + timedelta(seconds=random.randint(0, 900))).isoformat() + "Z",
            "status": "confirmed",
            "financial_status": "paid",
            "fulfillment_status": None,
            "channel": "subscription",
            "source": "skio",
            "customer": _generate_customer(),
            "line_items": [{"sku": "GRNS-DTC-30CT", "name": "Grüns Daily Gummies 30ct", "quantity": 1, "unit_price": 39.99, "total_price": 39.99}],
            "subtotal": 39.99,
            "total_tax": 3.20,
            "total_price": 43.19,
            "shipping_address": {"address1": f"{100 + i} Renewal Rd", "city": "Los Angeles", "state": "CA", "zip": "90001", "country": "US"},
            "note": "Subscription renewal",
            "tags": ["subscription_renewal"],
        }
        edge_cases.append(midnight_order)

    # Order with missing fields
    malformed = {
        "id": 5000220,
        "order_number": None,
        "created_at": (WINDOW_START + timedelta(hours=8)).isoformat() + "Z",
        "updated_at": (WINDOW_START + timedelta(hours=8)).isoformat() + "Z",
        "status": "confirmed",
        "financial_status": "paid",
        "fulfillment_status": None,
        "channel": "web",
        "source": "web",
        "customer": None,
        "line_items": [],
        "subtotal": 0,
        "total_tax": 0,
        "total_price": 0,
        "shipping_address": None,
        "note": None,
        "tags": [],
    }
    edge_cases.append(malformed)

    # Free order (100% discount)
    free_order = {
        "id": 5000221,
        "order_number": 1221,
        "created_at": (WINDOW_START + timedelta(hours=15)).isoformat() + "Z",
        "updated_at": (WINDOW_START + timedelta(hours=15)).isoformat() + "Z",
        "status": "confirmed",
        "financial_status": "paid",
        "fulfillment_status": None,
        "channel": "web",
        "source": "web",
        "customer": _generate_customer(),
        "line_items": [{"sku": "GRNS-DTC-30CT", "name": "Grüns Daily Gummies 30ct", "quantity": 1, "unit_price": 0.00, "total_price": 0.00}],
        "subtotal": 0.00,
        "total_tax": 0.00,
        "total_price": 0.00,
        "shipping_address": {"address1": "500 Freebie Ave", "city": "Chicago", "state": "IL", "zip": "60601", "country": "US"},
        "note": "100% discount - influencer gift",
        "tags": ["influencer", "free_gift"],
    }
    edge_cases.append(free_order)

    return orders + edge_cases


def generate_orders() -> list:
    """Generate the full order dataset with edge cases."""
    base = _generate_base_orders(110)
    full = _inject_edge_cases(base)
    # Sort by created_at for realistic API behavior
    full.sort(key=lambda o: o["created_at"])
    return full


# Generate on import so all mocks share the same dataset
ALL_ORDERS = generate_orders()


def map_line_items(line_items: list) -> list:
    """Map Shopify line items to Fulfil line items."""

    mapped_line_items = []
    for line_item in line_items:
        sku = line_item["sku"]
        fulfil_sku = SKUS.get(sku, {}).get("fulfil_sku")
        if fulfil_sku is not None:
            mapped_line_items.append(
                {
                    "fulfil_sku": fulfil_sku,
                    "quantity": line_item["quantity"],
                    "unit_price": line_item["unit_price"],
                }
            )
        else:
            mapped_line_items.append(
                {
                    "fulfil_sku": line_item["sku"],
                    "quantity": line_item["quantity"],
                    "unit_price": line_item["unit_price"],
                }
            )
    return mapped_line_items
