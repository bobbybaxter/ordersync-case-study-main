"""
Mock Fulfil.io API.

Simulates Fulfil API behavior including:
- Order creation and updates
- Lookup by Shopify order ID
- SKU validation (must use Fulfil SKU format)
- Duplicate order prevention
- Transient errors (occasional 500 responses)
"""

import random
import copy
from mocks.data import SKUS
from mocks.data import map_line_items

random.seed(42)


class FulfilAPIError(Exception):
    """Raised on Fulfil API errors."""

    def __init__(self, status_code=500, message="Internal Server Error"):
        super().__init__(f"Fulfil API {status_code}: {message}")
        self.status_code = status_code


class FulfilValidationError(Exception):
    """Raised when order data fails validation."""

    def __init__(self, message, field=None):
        super().__init__(f"Validation error: {message}" + (f" (field: {field})" if field else ""))
        self.field = field


class FulfilAPI:
    """
    Mock Fulfil ERP API client.

    Fulfil uses its own internal SKU format. Shopify SKUs must be mapped
    to Fulfil SKUs before creating orders. The mapping is available in
    mocks/data.py via the SKUS dict.

    Usage:
        api = FulfilAPI()
        result = api.create_order({
            "shopify_order_id": 5000001,
            "order_number": "1001",
            "customer_name": "Alex Chen",
            "customer_email": "alex.chen@example.com",
            "line_items": [
                {"fulfil_sku": "GRNS-30CT", "quantity": 1, "unit_price": 39.99}
            ],
            "shipping_address": {...},
            "total_price": 43.19,
            "channel": "web",
            "status": "confirmed",
        })
    """

    REQUIRED_FIELDS = ["shopify_order_id", "line_items", "shipping_address", "total_price"]
    VALID_FULFIL_SKUS = {v["fulfil_sku"] for v in SKUS.values() if v["fulfil_sku"] is not None}

    def __init__(self, failure_rate: float = 0.05):
        """
        Args:
            failure_rate: Probability of a transient failure on any API call (0.0 to 1.0).
        """
        self._orders = {}  # fulfil_id -> order_data
        self._shopify_id_index = {}  # shopify_order_id -> fulfil_id
        self._next_id = 1
        self._failure_rate = failure_rate

    def _maybe_fail(self):
        """Simulate transient API failures."""
        if random.random() < self._failure_rate:
            raise FulfilAPIError(500, "Internal Server Error")

    def _validate_order(self, order_data: dict):
        """Validate order data before creating/updating."""
        for field in self.REQUIRED_FIELDS:
            if field not in order_data or order_data[field] is None:
                raise FulfilValidationError(f"Missing required field: {field}", field=field)

        if not order_data.get("line_items"):
            raise FulfilValidationError("Order must have at least one line item", field="line_items")

        for i, item in enumerate(order_data["line_items"]):
            if "fulfil_sku" not in item or not item["fulfil_sku"]:
                raise FulfilValidationError(f"Line item {i} missing fulfil_sku. Shopify SKUs must be mapped to Fulfil SKUs.", field=f"line_items[{i}].fulfil_sku")
            if item["fulfil_sku"] not in self.VALID_FULFIL_SKUS:
                raise FulfilValidationError(f"Unknown Fulfil SKU: {item['fulfil_sku']}. Valid SKUs: {sorted(self.VALID_FULFIL_SKUS)}", field=f"line_items[{i}].fulfil_sku")

        if not order_data.get("shipping_address"):
            raise FulfilValidationError("Missing shipping address", field="shipping_address")

    def create_order(self, order_data: dict) -> dict:
        """
        Create a new order in Fulfil.

        Args:
            order_data: Dict with order fields. Must include:
                - shopify_order_id (int): The Shopify order ID for cross-referencing
                - line_items (list): Each item must have fulfil_sku, quantity, unit_price
                - shipping_address (dict): With address1, city, state, zip, country
                - total_price (float): Order total
                Optional:
                - order_number, customer_name, customer_email, channel, status, tags, note

        Returns:
            Dict with:
                - fulfil_id (int): Fulfil's internal order ID
                - shopify_order_id (int): The linked Shopify ID
                - status: "created"

        Raises:
            FulfilValidationError: If required fields are missing or invalid.
            FulfilAPIError: On transient server errors.
        """
        self._maybe_fail()
        self._validate_order(order_data)

        shopify_id = order_data["shopify_order_id"]

        # Check for duplicate
        if shopify_id in self._shopify_id_index:
            existing_fulfil_id = self._shopify_id_index[shopify_id]
            raise FulfilValidationError(f"Order with shopify_order_id={shopify_id} already exists (fulfil_id={existing_fulfil_id}). Use update_order() instead.", field="shopify_order_id")

        fulfil_id = self._next_id
        self._next_id += 1

        stored = copy.deepcopy(order_data)
        stored["fulfil_id"] = fulfil_id
        stored["sync_status"] = "created"

        self._orders[fulfil_id] = stored
        self._shopify_id_index[shopify_id] = fulfil_id

        return {
            "fulfil_id": fulfil_id,
            "shopify_order_id": shopify_id,
            "status": "created",
        }

    def update_order(self, fulfil_id: int, order_data: dict) -> dict:
        """
        Update an existing order in Fulfil.

        Args:
            fulfil_id: Fulfil's internal order ID.
            order_data: Fields to update (partial update supported).

        Returns:
            Dict with fulfil_id, shopify_order_id, status="updated"

        Raises:
            FulfilAPIError: If order not found or transient error.
            FulfilValidationError: If updated data is invalid.
        """
        self._maybe_fail()

        if fulfil_id not in self._orders:
            raise FulfilAPIError(404, f"Order {fulfil_id} not found")

        # If line_items are being updated, validate them
        if "line_items" in order_data:
            for i, item in enumerate(order_data["line_items"]):
                if "fulfil_sku" in item and item["fulfil_sku"] not in self.VALID_FULFIL_SKUS:
                    raise FulfilValidationError(f"Unknown Fulfil SKU: {item['fulfil_sku']}", field=f"line_items[{i}].fulfil_sku")

        existing = self._orders[fulfil_id]
        existing.update(order_data)
        existing["sync_status"] = "updated"

        return {
            "fulfil_id": fulfil_id,
            "shopify_order_id": existing.get("shopify_order_id"),
            "status": "updated",
        }

    def get_order_by_shopify_id(self, shopify_order_id: int) -> dict:
        """
        Look up a Fulfil order by its Shopify order ID.

        Args:
            shopify_order_id: The Shopify order ID.

        Returns:
            Order dict if found, None if not.

        Raises:
            FulfilAPIError: On transient server errors.
        """
        self._maybe_fail()

        fulfil_id = self._shopify_id_index.get(shopify_order_id)
        if fulfil_id is None:
            return None
        return copy.deepcopy(self._orders[fulfil_id])

    def get_order(self, fulfil_id: int) -> dict:
        """
        Fetch an order by Fulfil ID.

        Returns:
            Order dict if found, None if not.
        """
        self._maybe_fail()

        if fulfil_id in self._orders:
            return copy.deepcopy(self._orders[fulfil_id])
        return None

    def list_orders(self) -> list:
        """
        List all orders currently in Fulfil.
        Useful for reconciliation and debugging.

        Returns:
            List of all order dicts.
        """
        self._maybe_fail()
        return [copy.deepcopy(o) for o in self._orders.values()]

    def get_order_count(self) -> int:
        """Return the total number of orders in Fulfil."""
        return len(self._orders)

    def create_or_update_order(self, shopify_order: dict, max_retries: int = 1) -> dict:
        """
        Create or update an order in Fulfil.

        Args:
            shopify_order: The Shopify order dict.
            fulfil_order: The Fulfil order dict.
            max_retries: Number of retries for transient Fulfil API failures.

        Returns:
            Dict describing the sync result:
                - success (bool)
                - action ("created" | "updated" | None)
                - error_type ("validation" | "api" | None)
                - error (str | None)
        """

        # NOTE: possibly add a backoff strategy to retry the request on API error
        for attempt in range(max_retries + 1):
            try:
                customer = shopify_order.get("customer") or {}
                first = (customer.get("first_name") or "").strip()
                last = (customer.get("last_name") or "").strip()
                customer_name = " ".join(p for p in (first, last) if p) or None
                customer_email = customer.get("email", "").strip() or None

                fulfil_order = {
                    "shopify_order_id": shopify_order["id"],
                    "order_number": shopify_order.get("order_number", ""),
                    "customer_name": customer_name,
                    "customer_email": customer_email,
                    "line_items": map_line_items(shopify_order["line_items"]),
                    "shipping_address": shopify_order.get("shipping_address", {}),
                    "total_price": shopify_order.get("total_price", ""),
                    "channel": shopify_order.get("channel", ""),
                    "status": shopify_order.get("status", ""),
                }

                self._validate_order(fulfil_order)
                existing_fulfil_order = self.get_order_by_shopify_id(shopify_order["id"])
                if existing_fulfil_order:
                    result = self.update_order(existing_fulfil_order["fulfil_id"], fulfil_order)
                else:
                    result = self.create_order(fulfil_order)
                return {
                    "success": True,
                    "action": result["status"],
                    "error_type": None,
                    "error": None,
                }
            except FulfilValidationError as error:
                return {
                    "success": False,
                    "action": None,
                    "error_type": "validation",
                    "error": str(error),
                }
            except FulfilAPIError as error:
                if attempt == max_retries:
                    return {
                        "success": False,
                        "action": None,
                        "error_type": "api",
                        "error": str(error),
                    }
