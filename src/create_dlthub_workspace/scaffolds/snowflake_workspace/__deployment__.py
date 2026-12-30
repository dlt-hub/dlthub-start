"""Jaffle Shop demo on Snowflake: ingest the demo API and build a small star schema.

Jobs:
- load_jaffle_shop: load customers, products and orders 4 times a day, at 00:00, 06:00, 12:00
  and 18:00 UTC (pipelines.py)
- transform_jaffle_shop_cdm: rebuild the jaffle_shop_cdm star schema after each successful load
"""

from pipelines import load_jaffle_shop, transform_jaffle_shop_cdm

__all__ = ["load_jaffle_shop", "transform_jaffle_shop_cdm"]
