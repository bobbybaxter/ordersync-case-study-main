# OrderSync — Take-Home Case Study

## Senior Backend Engineer @ Grüns

### Context

Grüns is a high-growth DTC nutrition brand. Orders originate in **Shopify** (our storefront) and need to flow into two downstream systems:

- **Fulfil.io** — our ERP, where orders are fulfilled, shipped, and invoiced
- **BigQuery** — our data warehouse, where orders power reporting and analytics

Today this is handled by a brittle nightly batch job that regularly drops orders, has poor error handling, and provides no visibility when things go wrong. We need a **more reliable sync service** that:
- Doesn't drop orders (better error handling and retries)
- Handles edge cases gracefully (duplicates, malformed data, API failures)
- Provides observability (counts, reconciliation, error reporting)

### Your Assignment

Build **OrderSync** — a Python service that:

1. **Pulls orders from Shopify** using the mock Shopify API provided
2. **Syncs orders to Fulfil** using the mock Fulfil API provided
3. **Loads order data into BigQuery** using the mock BigQuery client provided

**Note:** This is a batch sync service (run on a schedule, process orders in a time window). Focus on making it **reliable and observable** rather than real-time. In production, this would run every 15-30 minutes via cron/scheduler.

### What We're Looking For

- **Correctness:** Does every Shopify order end up in Fulfil and BigQuery?
- **Resilience:** What happens when an API call fails? When data is malformed? When the same order appears twice?
- **Clarity:** Is your code readable and well-structured? Could another engineer pick it up?
- **Observability:** How would someone know if this service is working correctly or silently failing?

### Getting Started

```bash
# No external dependencies required — everything uses Python standard library

# Run the sync
python3 sync.py

# Run tests (requires pytest)
pip install pytest
python3 -m pytest tests/ -v
```

### The Mock APIs

All mock APIs are in the `mocks/` directory. They simulate real API behavior including:

- Pagination
- Rate limiting
- Occasional failures
- Real-looking order data

**Read the mock code carefully before you start building.** The mocks are part of the exercise — understanding their behavior and edge cases is intentional.

#### `mocks/shopify_api.py` — `ShopifyOrdersAPI`
- `get_orders(updated_at_min, updated_at_max, page, per_page)` — Returns a page of orders
- `get_order(order_id)` — Returns a single order by ID
- Orders have statuses, line items, timestamps, and customer info

#### `mocks/fulfil_api.py` — `FulfilAPI`
- `create_order(order_data)` — Creates a new order in Fulfil
- `update_order(fulfil_id, order_data)` — Updates an existing order
- `get_order_by_shopify_id(shopify_order_id)` — Looks up an order by its Shopify ID
- Returns Fulfil-formatted order objects

#### `mocks/bigquery_client.py` — `BigQueryClient`
- `insert_rows(table, rows)` — Inserts rows into a mock table
- `query(sql)` — Runs a simple query against mock tables
- Supports basic SELECT queries for verification

#### `mocks/data.py` — Order dataset
The mock data is generated here. There are **~120 orders** spanning a 3-day window (Friday evening through Monday morning). The dataset includes a realistic mix of order types and edge cases.

### What to Submit

- Your implementation in `sync.py` (and any additional files you create)
- Any tests you write
- A brief NOTES.md (a few paragraphs max) covering:
  - Key design decisions and why you made them
  - What you'd do differently in production vs. this mock environment
  - Edge cases you noticed and how you handled them
  - What you'd monitor if this were running for real

### Time Expectation

**Spend 2–3 hours max.** We'd rather see a clean, thoughtful partial solution than a rushed complete one. If you run out of time, note what you'd do next in NOTES.md.

### What Happens Next

In the live interview session, we'll:
- Walk through your code together
- Discuss your design decisions
- Explore edge cases and extensions
- Talk about how this would work in production at scale

Think of the live session as a code review with your future team.
