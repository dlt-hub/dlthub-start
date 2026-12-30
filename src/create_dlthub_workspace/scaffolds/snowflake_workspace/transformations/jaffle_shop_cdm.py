"""Jaffle Shop raw data -> a simple star schema.

Two dimensions and one fact at the order-item grain:
- dim_customer: one row per customer
- dim_product: one row per sku
- fact_order_item: one row per item of every order, with the customer, the order time, the list
  price of the product and the item revenue (unit price; the API does not carry a quantity column)
"""

import dlt
from dlt.hub import data_quality as dq

SOURCE_PIPELINE = "ingest_jaffle_shop"
GOLD_DATASET_NAME = "jaffle_shop_cdm"


def _ref(column: str, table: str) -> dict:
    return {"columns": [column], "referenced_table": table, "referenced_columns": [column]}


@dlt.source(name=GOLD_DATASET_NAME)
def jaffle_shop_to_cdm(dataset: dlt.Dataset):
    yield dim_customer(dataset)
    yield dim_product(dataset)
    yield fact_order_item(dataset)


@dq.with_checks(dq.checks.is_primary_key("customer_id"))
@dlt.hub.transformation(
    write_disposition="replace",
    primary_key="customer_id",
    columns={
        "customer_id": {"data_type": "text", "nullable": False, "description": "customers.id"},
        "customer_name": {"data_type": "text", "nullable": True},
    },
)
def dim_customer(dataset: dlt.Dataset):
    src = dataset.dataset_name
    yield dataset(f"""
        SELECT
            id AS customer_id,
            name AS customer_name
        FROM {src}.customers
    """)


@dq.with_checks(dq.checks.is_primary_key("sku"))
@dlt.hub.transformation(
    write_disposition="replace",
    primary_key="sku",
    columns={
        "sku": {"data_type": "text", "nullable": False, "description": "products.sku"},
        "product_name": {"data_type": "text", "nullable": True},
        "product_type": {
            "data_type": "text",
            "nullable": True,
            "description": "jaffle, beverage, ...",
        },
        "price": {
            "data_type": "decimal",
            "precision": 18,
            "scale": 4,
            "nullable": True,
            "description": "list price, in the API's currency units",
        },
    },
)
def dim_product(dataset: dlt.Dataset):
    src = dataset.dataset_name
    yield dataset(f"""
        SELECT
            sku,
            name AS product_name,
            type AS product_type,
            CAST(price AS DECIMAL(18, 4)) AS price
        FROM {src}.products
    """)


@dq.with_checks(dq.checks.is_primary_key("order_item_id"), dq.checks.references())
@dlt.hub.transformation(
    write_disposition="replace",
    primary_key="order_item_id",
    references=[
        _ref("customer_id", "dim_customer"),
        _ref("sku", "dim_product"),
    ],
    columns={
        "order_item_id": {
            "data_type": "text",
            "nullable": False,
            "description": "orders__items.id",
        },
        "order_id": {"data_type": "text", "nullable": False},
        "customer_id": {"data_type": "text", "nullable": False},
        "sku": {"data_type": "text", "nullable": False},
        "store_id": {"data_type": "text", "nullable": True},
        "ordered_at": {"data_type": "timestamp", "nullable": True},
        "order_date": {"data_type": "date", "nullable": True},
        "unit_price": {
            "data_type": "decimal",
            "precision": 18,
            "scale": 4,
            "nullable": True,
            "description": "dim_product.price at load time; 0 when the sku has no product row",
        },
    },
)
def fact_order_item(dataset: dlt.Dataset):
    src = dataset.dataset_name
    yield dataset(f"""
        SELECT
            oi.id AS order_item_id,
            o.id AS order_id,
            o.customer_id,
            oi.sku,
            o.store_id,
            o.ordered_at,
            CAST(o.ordered_at AS DATE) AS order_date,
            CAST(COALESCE(p.price, 0) AS DECIMAL(18, 4)) AS unit_price
        FROM {src}.orders__items AS oi
        JOIN {src}.orders AS o ON o.id = oi.order_id
        LEFT JOIN {src}.products AS p ON p.sku = oi.sku
    """)
