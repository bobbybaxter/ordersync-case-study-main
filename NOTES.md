# OrderSync — design notes

### Key design decisions

- The sync is a batch, windowed pull: Shopify orders are fetched with `updated_at_min` set to the dataset window start (`WINDOW_START` in `mocks/data.py`), then paginated until `has_next_page` is false.
- Fulfil work goes through `FulfilAPI.create_or_update_order`, which maps Shopify line items to Fulfil SKUs (`map_line_items` / `SKUS`), looks up by Shopify order id, and creates or updates so reruns and duplicate ids in a run converge on a single ERP row instead of hitting the mock’s duplicate-create guard.
- BigQuery is split into three sinks: raw Shopify payloads (audit), rows that synced successfully to Fulfil, and structured failure records (validation vs transient API) so counts reconcile and failures are inspectable.
- On the Shopify side, `ShopifyRateLimitError` is handled with `retry_after` sleep and the same page is retried; transient `ShopifyAPIError` retries in a loop without advancing pagination.

### Production vs this mock

- I would either persist the `latest_updated_at` date in durable storage after each run instead of a fixed timestamp, or I would query BigQuery for the latest `updated_at` date, so I know exactly where I should pick back up.
- I would consider adding params to the sync that default to `latest_updated_at` pulling from our persisted source and `updated_at_max` so we could call the sync for a specific window if necessary.
- The routes would need to be authenticated
- I would add a backoff strategy on 429, to better handle rate limiting
- I would include structured logging and tracing, that is plugged into GCP to track errors
- I would have a more robust way to document and transform BigQuery schemas, so we write a schema, validate the incoming data to that schema, and provide that schema within the BigQuery request
- I would consider doing batch installs to BigQuery instead of using these queries. I believe we loaded data 30k rows at a time.
- I would determine a better way to handle Fulfil retries (does it need a backoff, how or when should I circuit break, what is the dead-letter path for orders that just don't get added)
- SKU mapping would live in a different area (maybe it could be it's own table in BQ that we query)

### Edge cases

- For unmapped SKUs and malformed orders, instead of breaking the pipeline, I quarantined them to a separate table that lives within BQ. There are weak logs for them, but this strategy would also benefit from structure logs to trace the times they failed among other data.
- Transient Fulfil 500s are retried inside `create_or_update_order` because there could be an issue with Shopify's service (not uncommon), while validation errors are not retried because that is an issue that requires code changes.
- Shopify rate limits and random 500s are retried without skipping pages because we don't want to poison our `last_updated_at` watermark.

### Monitoring

- Monitoring is always a moving target depending on any issues we've seen or we're expecting.
- I may have logs for the start and end of each section of orders read from Shopify, Fulfil creates and updates, and BigQuery row counts so raw equals processed and success plus failed equals processed.
- I would have logs for any errors with any of the services or APIs
- I may have logs for error rate and latency for Shopify and Fulfil, rate-limit events, and possibly reconciliation jobs comparing Shopify, Fulfil, and warehouse totals, with alerts on sustained drift or dead-letter growth.
