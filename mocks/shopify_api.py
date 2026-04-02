"""
Mock Shopify Orders API.

Simulates Shopify API behavior including:
- Pagination (max 50 results per page)
- Rate limiting (429 responses with retry_after)
- Time-based filtering (updated_at window)
- Transient errors (occasional 500 responses)
"""

import random
from datetime import datetime
from mocks.data import ALL_ORDERS

random.seed(42)


class ShopifyRateLimitError(Exception):
    """Raised when the API rate limit is hit."""

    def __init__(self):
        super().__init__("429 Too Many Requests: Shopify API rate limit exceeded. Retry after 2 seconds.")
        self.retry_after = 2


class ShopifyAPIError(Exception):
    """Raised on transient API errors."""

    def __init__(self, status_code=500, message="Internal Server Error"):
        super().__init__(f"{status_code}: {message}")
        self.status_code = status_code


class ShopifyOrdersAPI:
    """
    Mock Shopify Orders API client.

    Usage:
        api = ShopifyOrdersAPI()
        orders = api.get_orders(
            updated_at_min="2026-03-27T23:00:00Z",
            updated_at_max="2026-03-30T11:00:00Z",
            page=1,
        )
    """

    MAX_PER_PAGE = 50

    def __init__(self, failure_rate: float = 0.05):
        """
        Args:
            failure_rate: Probability of a transient failure on any API call (0.0 to 1.0).
                          Default 5%. Set to 0 to disable for testing.
        """
        self._orders = ALL_ORDERS
        self._failure_rate = failure_rate
        self._call_count = 0

    def _maybe_fail(self):
        """Simulate transient API failures."""
        self._call_count += 1
        # Rate limit every 20th call
        if self._call_count % 20 == 0:
            raise ShopifyRateLimitError()
        # Random transient failure
        if random.random() < self._failure_rate:
            raise ShopifyAPIError(500, "Internal Server Error")

    def get_orders(
        self,
        updated_at_min: str = None,
        updated_at_max: str = None,
        status: str = "any",
        page: int = 1,
        per_page: int = 50,
    ) -> dict:
        """
        Fetch orders from the mock Shopify API.

        Args:
            updated_at_min: ISO timestamp — only orders updated at or after this time.
            updated_at_max: ISO timestamp — only orders updated before this time.
            status: Filter by order status. "any" returns all statuses.
            page: Page number (1-indexed).
            per_page: Results per page (max 50).

        Returns:
            dict with keys:
                - "orders": list of order dicts
                - "page": current page number
                - "has_next_page": bool indicating more pages exist

        Raises:
            ShopifyRateLimitError: When rate limit is hit (retry after 2s).
            ShopifyAPIError: On transient server errors.
        """
        self._maybe_fail()

        per_page = min(per_page, self.MAX_PER_PAGE)

        # Filter orders
        filtered = self._orders
        if updated_at_min:
            min_dt = datetime.fromisoformat(updated_at_min.rstrip("Z"))
            filtered = [o for o in filtered if datetime.fromisoformat(o["updated_at"].rstrip("Z")) >= min_dt]
        if updated_at_max:
            max_dt = datetime.fromisoformat(updated_at_max.rstrip("Z"))
            filtered = [o for o in filtered if datetime.fromisoformat(o["updated_at"].rstrip("Z")) < max_dt]
        if status != "any":
            filtered = [o for o in filtered if o["status"] == status]

        # Paginate
        start = (page - 1) * per_page
        end = start + per_page
        page_orders = filtered[start:end]
        has_next = end < len(filtered)

        return {
            "orders": page_orders,
            "page": page,
            "has_next_page": has_next,
        }

    def get_order(self, order_id: int) -> dict:
        """
        Fetch a single order by ID.

        Args:
            order_id: The Shopify order ID.

        Returns:
            Order dict, or None if not found.

        Raises:
            ShopifyRateLimitError: When rate limit is hit.
            ShopifyAPIError: On transient server errors.
        """
        self._maybe_fail()

        for order in self._orders:
            if order["id"] == order_id:
                return order
        return None

    def get_order_count(self, updated_at_min: str = None, updated_at_max: str = None) -> int:
        """
        Get total count of orders matching the filter.
        Useful for reconciliation.

        Args:
            updated_at_min: ISO timestamp filter.
            updated_at_max: ISO timestamp filter.

        Returns:
            Integer count of matching orders (deduplicated by order ID).
        """
        # self._maybe_fail()

        filtered = self._orders
        if updated_at_min:
            min_dt = datetime.fromisoformat(updated_at_min.rstrip("Z"))
            filtered = [o for o in filtered if datetime.fromisoformat(o["updated_at"].rstrip("Z")) >= min_dt]
        if updated_at_max:
            max_dt = datetime.fromisoformat(updated_at_max.rstrip("Z"))
            filtered = [o for o in filtered if datetime.fromisoformat(o["updated_at"].rstrip("Z")) < max_dt]

        # Deduplicate by order ID (same order can appear in the dataset with different updated_at)
        unique_ids = set(o["id"] for o in filtered)
        return len(unique_ids)
