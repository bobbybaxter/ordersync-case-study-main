"""
OrderSync — Your implementation goes here.

Build a sync service that:
1. Pulls orders from Shopify (mocks/shopify_api.py)
2. Syncs them to Fulfil (mocks/fulfil_api.py)
3. Loads order data into BigQuery (mocks/bigquery_client.py)

Run with: python sync.py
Test with: python -m pytest tests/ -v
"""

from datetime import datetime
import time

# from mocks.bigquery_client import BigQueryClient, BigQueryError
from mocks.shopify_api import ShopifyOrdersAPI, ShopifyRateLimitError, ShopifyAPIError
from mocks.fulfil_api import FulfilAPI
from mocks.bigquery_client import BigQueryClient


def main():
    # Initialize clients
    shopify = ShopifyOrdersAPI(failure_rate=0.05)
    fulfil = FulfilAPI(failure_rate=0.05)
    bq = BigQueryClient()
    bq_raw_table_name = "shopify_orders_raw"
    bq_fulfil_table_name = "fulfil_orders"
    bq_fulfil_failed_table_name = "fulfil_orders_failed"
    bq_raw_rows = []
    bq_fulfil_rows = []
    bq_fulfil_failed_rows = []

    #   NOTE: in production, this would possibly be from bq or any other place the data is persisted
    #   for this case, we will use the WINDOW_START data from the data.py file
    latest_updated_at = datetime(2026, 3, 27, 23, 0, 0).isoformat()  # Friday 11 PM UTC

    page = 1
    paginate_orders = True
    while paginate_orders:
        try:
            orders = shopify.get_orders(updated_at_min=latest_updated_at, page=page)
            print(f"shopify orders length: {len(orders['orders'])}")
        except ShopifyRateLimitError as e:
            time.sleep(e.retry_after)
            continue
        except ShopifyAPIError:
            # use a backoff strategy to retry the request
            print("shopify api error")
            continue

        # sync to Fulfil
        for order in orders["orders"]:
            bq_raw_rows.append(order)
            fulfil_result = fulfil.create_or_update_order(order)
            if not fulfil_result["success"]:
                bq_fulfil_failed_rows.append(fulfil_result)
                if fulfil_result["error_type"] == "api":
                    # FulfilAPI handles retries internally; this is a final failure.
                    print(f"fulfil api error for order {order['id']}: {fulfil_result['error']}")
                    continue
                if fulfil_result["error_type"] == "validation":
                    # Validation errors are non-retryable in this run.
                    print(f"fulfil validation error for order {order['id']}: {fulfil_result['error']}")
                    continue
            else:
                bq_fulfil_rows.append(order)

        bq.insert_rows(bq_raw_table_name, bq_raw_rows)
        bq.insert_rows(bq_fulfil_table_name, bq_fulfil_rows)
        bq.insert_rows(bq_fulfil_failed_table_name, bq_fulfil_failed_rows)

        # on success
        paginate_orders = orders["has_next_page"]
        page += 1

    # Consider:
    # - How do you fetch all orders? (pagination, time window)
    # - How do you map Shopify data to Fulfil's format? (SKU mapping, field mapping)
    # - How do you handle orders that already exist in Fulfil? (create vs update)
    # - How do you handle API failures? (retries, error recovery)
    # - What data do you land in BigQuery? (raw orders? transformed? both?)
    # - How do you know if the sync worked correctly? (counts, reconciliation)
    # - What do you do with orders that can't be synced? (malformed, unmapped SKUs)


if __name__ == "__main__":
    main()
