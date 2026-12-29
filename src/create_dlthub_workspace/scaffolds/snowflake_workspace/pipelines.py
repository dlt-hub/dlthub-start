from typing import Any, Optional

import dlt
from dlt.hub import data_quality as dq
from dlt.hub import run
from ingestion import jaffle_shop_source
from transformations.jaffle_shop_cdm import GOLD_DATASET_NAME, jaffle_shop_to_cdm

DATASET_NAME = "jaffle_shop_data"
# the window of orders that a run loads unless the job inputs set another one
DEFAULT_START_DATE = "2016-09-01"
DEFAULT_END_DATE = "2016-10-01"


ingest_jaffle_shop_pipeline = dlt.pipeline(
    pipeline_name="ingest_jaffle_shop",
    destination="warehouse",
    dataset_name=DATASET_NAME,
    progress="log",
)


@run.pipeline(
    ingest_jaffle_shop_pipeline,
    # 4 times a day: 00:00, 06:00, 12:00 and 18:00 in the schedule timezone (UTC)
    trigger=run.trigger.schedule("0 */6 * * *"),
    auto_refresh_pipeline_mode="drop_resources",
)
def load_jaffle_shop(
    run_context: Any,
    limit: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> None:
    """Load customers, products and orders from the Jaffle Shop demo API.

    Each resource is loaded with `replace`, so every run is a full snapshot. `limit` caps the
    pages of each resource, which is handy during development. `start_date` and `end_date`
    bound the orders that load (default: `DEFAULT_START_DATE` to `DEFAULT_END_DATE`), so a run
    stays short.
    """
    source = jaffle_shop_source(
        start_date=start_date or DEFAULT_START_DATE,
        end_date=end_date or DEFAULT_END_DATE,
    )
    if limit:
        source = source.add_limit(limit)

    load_info = ingest_jaffle_shop_pipeline.run(source)
    print(load_info)  # noqa: T201
    print(ingest_jaffle_shop_pipeline.last_trace.last_normalize_info)  # noqa: T201

    # the primary-key checks on customers, products, orders
    print(dq.run(ingest_jaffle_shop_pipeline, raise_on_failed_checks=True))  # noqa: T201


transform_pipeline = dlt.pipeline(
    pipeline_name="transform_jaffle_shop_cdm",
    destination="warehouse",
    dataset_name=GOLD_DATASET_NAME,
    progress="log",
)


@run.pipeline(
    transform_pipeline,
    section="transform_jaffle_shop_cdm",
    trigger=load_jaffle_shop.success,
    auto_refresh_pipeline_mode="drop_resources",
)
def transform_jaffle_shop_cdm() -> None:
    """Rebuild the jaffle_shop_cdm star schema from the loaded data."""
    load_info = transform_pipeline.run(jaffle_shop_to_cdm(ingest_jaffle_shop_pipeline.dataset()))
    print(load_info)  # noqa: T201
    print(dq.run(transform_pipeline, raise_on_failed_checks=True))  # noqa: T201
