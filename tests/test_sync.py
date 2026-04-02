"""
Tests for OrderSync and mock APIs.

Run with: python -m pytest tests/ -v
"""

from __future__ import annotations

import time
from datetime import datetime
from unittest.mock import patch

import pytest

from mocks.bigquery_client import BigQueryClient
from mocks.data import ALL_ORDERS, WINDOW_START
from mocks.fulfil_api import FulfilAPI, FulfilAPIError
from mocks.shopify_api import ShopifyAPIError, ShopifyOrdersAPI, ShopifyRateLimitError


def _orders_in_sync_window() -> list:
    """Orders whose ``updated_at`` is on or after ``WINDOW_START`` (same filter as sync)."""

    def in_window(order: dict) -> bool:
        return datetime.fromisoformat(order["updated_at"].rstrip("Z")) >= WINDOW_START

    return [o for o in ALL_ORDERS if in_window(o)]


def _run_order_sync(
    shopify: ShopifyOrdersAPI,
    fulfil: FulfilAPI,
    bq: BigQueryClient,
    *,
    latest_updated_at: str,
    bq_raw_table_name: str = "shopify_orders_raw",
    bq_fulfil_table_name: str = "fulfil_orders",
    bq_fulfil_failed_table_name: str = "fulfil_orders_failed",
    fulfil_max_retries: int | None = None,
) -> dict:
    """
    Exercise the same control flow as ``sync.main``: paginate Shopify, sync each order to
    Fulfil, load BigQuery. Inserts one batch per page (avoids duplicating earlier pages).
    """
    page = 1
    orders_processed = 0
    fulfil_success = 0
    fulfil_failed = 0

    while True:
        try:
            orders = shopify.get_orders(updated_at_min=latest_updated_at, page=page)
        except ShopifyRateLimitError as exc:
            time.sleep(exc.retry_after)
            continue
        except ShopifyAPIError:
            continue

        batch = orders["orders"]
        raw_chunk: list = []
        ok_chunk: list = []
        fail_chunk: list = []

        for order in batch:
            orders_processed += 1
            raw_chunk.append(order)
            if fulfil_max_retries is not None:
                result = fulfil.create_or_update_order(order, max_retries=fulfil_max_retries)
            else:
                result = fulfil.create_or_update_order(order)
            if result["success"]:
                ok_chunk.append(order)
                fulfil_success += 1
            else:
                fail_chunk.append(result)
                fulfil_failed += 1

        bq.insert_rows(bq_raw_table_name, raw_chunk)
        bq.insert_rows(bq_fulfil_table_name, ok_chunk)
        bq.insert_rows(bq_fulfil_failed_table_name, fail_chunk)

        if not orders["has_next_page"]:
            break
        page += 1

    return {
        "orders_processed": orders_processed,
        "fulfil_success": fulfil_success,
        "fulfil_failed": fulfil_failed,
        "shopify_order_count": shopify.get_order_count(updated_at_min=latest_updated_at),
        "fulfil_order_count": fulfil.get_order_count(),
        "bq_raw_rows": bq.row_count(bq_raw_table_name),
        "bq_fulfil_rows": bq.row_count(bq_fulfil_table_name),
        "bq_fulfil_failed_rows": bq.row_count(bq_fulfil_failed_table_name),
    }


class TestMockAPIs:
    """Sanity checks for mocks."""

    def test_shopify_returns_orders(self):
        api = ShopifyOrdersAPI(failure_rate=0)
        result = api.get_orders(page=1, per_page=10)
        assert len(result["orders"]) > 0
        assert "id" in result["orders"][0]

    def test_shopify_pagination(self):
        api = ShopifyOrdersAPI(failure_rate=0)
        page1 = api.get_orders(page=1, per_page=50)
        assert page1["has_next_page"] is True
        page2 = api.get_orders(page=2, per_page=50)
        assert len(page2["orders"]) > 0
        ids_p1 = {o["id"] for o in page1["orders"]}
        ids_p2 = {o["id"] for o in page2["orders"]}
        assert ids_p1.isdisjoint(ids_p2)

    def test_shopify_time_filter(self):
        api = ShopifyOrdersAPI(failure_rate=0)
        result = api.get_orders(
            updated_at_min="2026-03-28T00:00:00Z",
            updated_at_max="2026-03-28T12:00:00Z",
            page=1,
        )
        for order in result["orders"]:
            assert order["updated_at"] >= "2026-03-28T00:00:00Z"
            assert order["updated_at"] < "2026-03-28T12:00:00Z"

    def test_fulfil_create_and_lookup(self):
        api = FulfilAPI(failure_rate=0)
        result = api.create_order(
            {
                "shopify_order_id": 999999,
                "line_items": [{"fulfil_sku": "GRNS-30CT", "quantity": 1, "unit_price": 39.99}],
                "shipping_address": {
                    "address1": "123 Test St",
                    "city": "Test",
                    "state": "CA",
                    "zip": "90001",
                    "country": "US",
                },
                "total_price": 43.19,
            }
        )
        assert result["status"] == "created"
        assert result["fulfil_id"] is not None
        found = api.get_order_by_shopify_id(999999)
        assert found is not None
        assert found["shopify_order_id"] == 999999

    def test_fulfil_rejects_duplicate(self):
        api = FulfilAPI(failure_rate=0)
        order_data = {
            "shopify_order_id": 888888,
            "line_items": [{"fulfil_sku": "GRNS-30CT", "quantity": 1, "unit_price": 39.99}],
            "shipping_address": {
                "address1": "123 Test St",
                "city": "Test",
                "state": "CA",
                "zip": "90001",
                "country": "US",
            },
            "total_price": 43.19,
        }
        api.create_order(order_data)
        with pytest.raises(Exception):
            api.create_order(order_data)

    def test_fulfil_rejects_invalid_sku(self):
        api = FulfilAPI(failure_rate=0)
        with pytest.raises(Exception):
            api.create_order(
                {
                    "shopify_order_id": 777777,
                    "line_items": [{"fulfil_sku": "INVALID-SKU", "quantity": 1, "unit_price": 10.00}],
                    "shipping_address": {
                        "address1": "123 Test St",
                        "city": "Test",
                        "state": "CA",
                        "zip": "90001",
                        "country": "US",
                    },
                    "total_price": 10.80,
                }
            )

    def test_bigquery_insert_and_query(self):
        bq = BigQueryClient()
        bq.insert_rows(
            "test_table",
            [
                {"order_id": 1, "status": "confirmed", "total": 43.19},
                {"order_id": 2, "status": "cancelled", "total": 39.99},
            ],
        )
        assert bq.row_count("test_table") == 2
        confirmed = bq.query("SELECT * FROM test_table WHERE status = 'confirmed'")
        assert len(confirmed) == 1
        assert confirmed[0]["order_id"] == 1


class TestOrderSync:
    """End-to-end pipeline checks using the local ``_run_order_sync`` helper."""

    @pytest.fixture
    def window_min_iso(self) -> str:
        return WINDOW_START.isoformat()

    @pytest.fixture
    def clients(self):
        return {
            "shopify": ShopifyOrdersAPI(failure_rate=0),
            "fulfil": FulfilAPI(failure_rate=0),
            "bq": BigQueryClient(),
        }

    def test_each_paginated_row_is_written_to_bigquery_raw(self, clients, window_min_iso):
        stats = _run_order_sync(
            clients["shopify"],
            clients["fulfil"],
            clients["bq"],
            latest_updated_at=window_min_iso,
            bq_raw_table_name="raw",
            bq_fulfil_table_name="ok",
            bq_fulfil_failed_table_name="fail",
        )
        assert stats["orders_processed"] == len(_orders_in_sync_window())
        assert stats["bq_raw_rows"] == stats["orders_processed"]

    def test_successful_syncs_are_readable_from_fulfil(self, clients, window_min_iso):
        stats = _run_order_sync(
            clients["shopify"],
            clients["fulfil"],
            clients["bq"],
            latest_updated_at=window_min_iso,
            bq_raw_table_name="raw",
            bq_fulfil_table_name="ok",
            bq_fulfil_failed_table_name="fail",
        )
        assert stats["fulfil_success"] == stats["bq_fulfil_rows"]
        for row in clients["bq"].get_table("ok"):
            oid = row["id"]
            got = clients["fulfil"].get_order_by_shopify_id(oid)
            assert got is not None and got["shopify_order_id"] == oid
        assert clients["fulfil"].get_order_count() == stats["fulfil_order_count"]

    def test_validation_failures_mean_not_all_unique_shopify_ids_exist_in_fulfil(self, clients, window_min_iso):
        stats = _run_order_sync(
            clients["shopify"],
            clients["fulfil"],
            clients["bq"],
            latest_updated_at=window_min_iso,
            bq_raw_table_name="raw",
            bq_fulfil_table_name="ok",
            bq_fulfil_failed_table_name="fail",
        )
        assert stats["fulfil_success"] + stats["fulfil_failed"] == stats["orders_processed"]
        assert stats["fulfil_order_count"] < stats["shopify_order_count"]

    def test_second_sync_of_same_shopify_order_updates_one_fulfil_row(self):
        fulfil = FulfilAPI(failure_rate=0)
        order = next(o for o in ALL_ORDERS if o["id"] == 5000202)
        assert fulfil.create_or_update_order(order)["success"] is True
        assert fulfil.create_or_update_order(order)["success"] is True
        assert fulfil.get_order_count() == 1
        assert fulfil.get_order_by_shopify_id(5000202) is not None

    def test_malformed_order_fails_validation_and_full_run_still_completes(self, clients, window_min_iso):
        bad = next(o for o in ALL_ORDERS if o["id"] == 5000220)
        assert clients["fulfil"].create_or_update_order(bad)["success"] is False

        stats = _run_order_sync(
            clients["shopify"],
            clients["fulfil"],
            clients["bq"],
            latest_updated_at=window_min_iso,
            bq_raw_table_name="raw",
            bq_fulfil_table_name="ok",
            bq_fulfil_failed_table_name="fail",
        )
        failed = clients["bq"].get_table("fail")
        assert stats["fulfil_failed"] > 0
        assert any("line_item" in str(f.get("error", "")).lower() for f in failed)

    def test_fulfil_transient_api_error_retries_then_succeeds(self):
        """FulfilAPI.create_or_update_order retries FulfilAPIError until create_order succeeds."""
        fulfil = FulfilAPI(failure_rate=0)
        order = next(o for o in ALL_ORDERS if o["id"] == 5000202)
        real_create = fulfil.create_order
        calls = {"n": 0}

        def flaky_create(data: dict):
            calls["n"] += 1
            if calls["n"] == 1:
                raise FulfilAPIError(500, "transient")
            return real_create(data)

        fulfil.create_order = flaky_create

        result = fulfil.create_or_update_order(order, max_retries=3)
        assert result["success"] is True
        assert result["action"] == "created"
        assert calls["n"] == 2

    def test_fulfil_api_error_surfaces_when_retries_exhausted(self):
        """After max_retries, a persistent Fulfil 500 returns error_type api (not validation)."""
        fulfil = FulfilAPI(failure_rate=0)
        order = next(o for o in ALL_ORDERS if o["id"] == 5000202)

        def always_500(_data: dict):
            raise FulfilAPIError(500, "still down")

        fulfil.create_order = always_500

        result = fulfil.create_or_update_order(order, max_retries=2)
        assert result["success"] is False
        assert result["error_type"] == "api"
        assert "500" in (result.get("error") or "")

    def test_full_sync_retries_fulfil_transient_failure(self, window_min_iso):
        """End-to-end: one Shopify order, first Fulfil create fails transiently, retry succeeds."""
        shopify = ShopifyOrdersAPI(failure_rate=0)
        fulfil = FulfilAPI(failure_rate=0)
        bq = BigQueryClient()
        order = next(o for o in ALL_ORDERS if o["id"] == 5000202)
        real_create = fulfil.create_order
        calls = {"n": 0}

        def flaky_create(data: dict):
            calls["n"] += 1
            if calls["n"] == 1:
                raise FulfilAPIError(500, "transient")
            return real_create(data)

        fulfil.create_order = flaky_create

        with patch.object(
            shopify,
            "get_orders",
            return_value={"orders": [order], "page": 1, "has_next_page": False},
        ):
            stats = _run_order_sync(
                shopify,
                fulfil,
                bq,
                latest_updated_at=window_min_iso,
                bq_raw_table_name="fulfil_retry_raw",
                bq_fulfil_table_name="fulfil_retry_ok",
                bq_fulfil_failed_table_name="fulfil_retry_fail",
                fulfil_max_retries=3,
            )

        assert calls["n"] == 2
        assert stats["fulfil_success"] == 1
        assert stats["fulfil_failed"] == 0
        assert fulfil.get_order_by_shopify_id(5000202) is not None

    def test_unmapped_gift_sku_fails_validation(self):
        """Shopify SKU with no Fulfil mapping (gift set) becomes an invalid fulfil_sku and fails validation."""
        fulfil = FulfilAPI(failure_rate=0)
        gift = next(o for o in ALL_ORDERS if o["id"] == 5000200)
        result = fulfil.create_or_update_order(gift)
        assert result["success"] is False
        assert result["error_type"] == "validation"
        err = (result.get("error") or "").lower()
        assert "grns-gift-set" in err or "unknown fulfil sku" in err

    def test_unmapped_sku_failure_in_bigquery_failed_table(self, clients, window_min_iso):
        """SKU mapping failures appear in the failed BigQuery table with validation error payloads."""
        stats = _run_order_sync(
            clients["shopify"],
            clients["fulfil"],
            clients["bq"],
            latest_updated_at=window_min_iso,
            bq_raw_table_name="sku_raw",
            bq_fulfil_table_name="sku_ok",
            bq_fulfil_failed_table_name="sku_fail",
        )
        failed = clients["bq"].get_table("sku_fail")
        sku_failures = [f for f in failed if "unknown fulfil sku" in str(f.get("error", "")).lower()]
        assert sku_failures, "expected at least one Unknown Fulfil SKU validation from dataset"
        assert stats["fulfil_failed"] >= len(sku_failures)

    def test_malformed_order_fails_validation(self):
        """Malformed edge-case order (empty lines, no address) fails validation, not Fulfil API."""
        fulfil = FulfilAPI(failure_rate=0)
        bad = next(o for o in ALL_ORDERS if o["id"] == 5000220)
        result = fulfil.create_or_update_order(bad)
        assert result["success"] is False
        assert result["error_type"] == "validation"
        err = (result.get("error") or "").lower()
        assert "shipping_address" in err or "line_item" in err

    def test_rate_limited_shopify_call_retries_same_page(self, window_min_iso):
        shopify = ShopifyOrdersAPI(failure_rate=0)
        fulfil = FulfilAPI(failure_rate=0)
        bq = BigQueryClient()
        calls = {"n": 0}
        real_get = shopify.get_orders

        def get_orders(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise ShopifyRateLimitError()
            return real_get(*args, **kwargs)

        with patch.object(shopify, "get_orders", side_effect=get_orders):
            with patch.object(time, "sleep"):
                stats = _run_order_sync(
                    shopify,
                    fulfil,
                    bq,
                    latest_updated_at=window_min_iso,
                    bq_raw_table_name="rl_raw",
                    bq_fulfil_table_name="rl_ok",
                    bq_fulfil_failed_table_name="rl_fail",
                )

        assert calls["n"] >= 2
        assert stats["orders_processed"] == len(_orders_in_sync_window())

    def test_transient_shopify_error_retries(self, window_min_iso):
        shopify = ShopifyOrdersAPI(failure_rate=0)
        fulfil = FulfilAPI(failure_rate=0)
        bq = BigQueryClient()
        calls = {"n": 0}
        real_get = shopify.get_orders

        def get_orders(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise ShopifyAPIError(500, "boom")
            return real_get(*args, **kwargs)

        with patch.object(shopify, "get_orders", side_effect=get_orders):
            stats = _run_order_sync(
                shopify,
                fulfil,
                bq,
                latest_updated_at=window_min_iso,
                bq_raw_table_name="api_raw",
                bq_fulfil_table_name="api_ok",
                bq_fulfil_failed_table_name="api_fail",
            )

        assert calls["n"] >= 2
        assert stats["orders_processed"] == len(_orders_in_sync_window())

    def test_counters_align_across_attempts_and_bigquery_tables(self, clients, window_min_iso):
        stats = _run_order_sync(
            clients["shopify"],
            clients["fulfil"],
            clients["bq"],
            latest_updated_at=window_min_iso,
            bq_raw_table_name="rec_raw",
            bq_fulfil_table_name="rec_ok",
            bq_fulfil_failed_table_name="rec_fail",
        )
        assert stats["bq_raw_rows"] == stats["orders_processed"]
        assert stats["bq_fulfil_rows"] + stats["bq_fulfil_failed_rows"] == stats["orders_processed"]
        assert stats["fulfil_success"] + stats["fulfil_failed"] == stats["orders_processed"]
        assert stats["bq_fulfil_rows"] == stats["fulfil_success"]
        assert stats["bq_fulfil_failed_rows"] == stats["fulfil_failed"]
