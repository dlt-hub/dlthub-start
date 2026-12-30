"""Jaffle Shop demo API: customers, orders and products.

The API is public (no auth) and paginates by page number. Each resource returns a bare JSON
array; an empty page ends the listing. `orders` carries an `items` array that dlt unpacks into
the child table `orders__items`.
"""

from typing import Any, Iterator, Optional

import dlt
from dlt.hub import data_quality as dq
from dlt.sources.rest_api import RESTAPIConfig, rest_api_resources

BASE_URL = "https://jaffle-shop.scalevector.ai/api/v1/"


@dlt.source(name="jaffle_shop")
def jaffle_shop_source(
    page_size: int = 100,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Iterator[Any]:
    """Load customers, products and orders from the dltHub Jaffle Shop demo API.

    `start_date` and `end_date` (ISO dates) bound the `ordered_at` of the orders that load.
    """
    order_params: dict[str, Any] = {"page_size": page_size}
    if start_date:
        order_params["start_date"] = start_date
    if end_date:
        order_params["end_date"] = end_date
    config: RESTAPIConfig = {
        "client": {
            "base_url": BASE_URL,
            "paginator": {
                "type": "page_number",
                "base_page": 1,
                "page_param": "page",
                "total_path": None,
                "stop_after_empty_page": True,
            },
        },
        "resource_defaults": {
            "write_disposition": "replace",
            "endpoint": {
                "params": {"page_size": page_size},
            },
        },
        "resources": [
            {
                "name": "customers",
                "primary_key": "id",
                "endpoint": {"path": "customers"},
            },
            {
                "name": "products",
                "primary_key": "sku",
                "endpoint": {"path": "products"},
            },
            {
                "name": "orders",
                "primary_key": "id",
                "endpoint": {"path": "orders", "params": order_params},
                "references": [
                    {
                        "columns": ["customer_id"],
                        "referenced_table": "customers",
                        "referenced_columns": ["id"],
                        "cardinality": "many_to_one",
                    },
                ],
            },
        ],
    }

    resources = list(rest_api_resources(config))
    for resource in resources:
        pk = "sku" if resource.name == "products" else "id"
        dq.with_checks(resource, dq.checks.is_primary_key(pk))
    yield from resources
