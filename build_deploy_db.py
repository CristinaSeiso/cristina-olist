"""Build the slim database that ships with the Streamlit deployment.

The analysis extract is 162 MB, mostly columns and tables the dashboard never
reads. This script keeps the four tables the app queries, drops the rest, and
writes a gzip file small enough to commit.

Usage:
    python3 build_deploy_db.py

It reads Queries.sqlite and writes olist.sqlite.gz in the repo root.
"""

from __future__ import annotations

import gzip
import shutil
import sqlite3
from pathlib import Path

SOURCE = Path(__file__).with_name("Queries.sqlite")
BUILD = Path(__file__).with_name("olist.sqlite")
TARGET = Path(__file__).with_name("olist.sqlite.gz")

STATEMENTS = [
    # One row per delivered line item, the columns data.load() selects.
    """
    CREATE TABLE Merged_raw_data_delivered AS
    SELECT
        order_id,
        order_item_id,
        product_id,
        seller_id,
        price,
        order_purchase_timestamp,
        order_delivered_customer_date,
        customer_unique_id,
        customer_city,
        customer_state,
        product_category_english
    FROM src.Merged_raw_data_delivered
    """,
    # Dates and customer key, used by data.load() and the forecast series.
    """
    CREATE TABLE Raw_orders AS
    SELECT
        order_id,
        customer_id,
        order_purchase_timestamp,
        order_estimated_delivery_date
    FROM src.Raw_orders
    """,
    # One averaged review per order, matching data.load().
    """
    CREATE TABLE Raw_order_reviews AS
    SELECT order_id, AVG(CAST(review_score AS REAL)) AS review_score
    FROM src.Raw_order_reviews
    GROUP BY order_id
    """,
    # Coordinates are only used as two precomputed centroids, so ship those
    # instead of the million-row raw table.
    """
    CREATE TABLE State_centroids AS
    WITH zip_centers AS (
        SELECT
            geolocation_state AS customer_state,
            geolocation_zip_code_prefix,
            AVG(CAST(geolocation_lat AS REAL)) AS latitude,
            AVG(CAST(geolocation_lng AS REAL)) AS longitude
        FROM src.Raw_geolocation
        WHERE TRIM(geolocation_lat) <> ''
            AND TRIM(geolocation_lng) <> ''
        GROUP BY geolocation_state, geolocation_zip_code_prefix
    )
    SELECT
        customer_state,
        AVG(latitude) AS latitude,
        AVG(longitude) AS longitude
    FROM zip_centers
    GROUP BY customer_state
    """,
    """
    CREATE TABLE City_centroids AS
    SELECT
        geolocation_city AS city,
        geolocation_state AS state,
        AVG(CAST(geolocation_lat AS REAL)) AS latitude,
        AVG(CAST(geolocation_lng AS REAL)) AS longitude
    FROM src.Raw_geolocation
    WHERE TRIM(geolocation_lat) <> ''
        AND TRIM(geolocation_lng) <> ''
    GROUP BY geolocation_city, geolocation_state
    """,
    # The forecast rebuilds daily totals from the raw item, payment and customer
    # tables, so the deployment needs them too, trimmed to the queried columns.
    """
    CREATE TABLE Raw_order_item AS
    SELECT order_id, product_id, seller_id, price
    FROM src.Raw_order_item
    """,
    """
    CREATE TABLE Raw_payments AS
    SELECT order_id, payment_value
    FROM src.Raw_payments
    """,
    """
    CREATE TABLE Raw_customer AS
    SELECT customer_id, customer_state
    FROM src.Raw_customer
    """,
    """
    CREATE TABLE Raw_products AS
    SELECT product_id, product_category_name
    FROM src.Raw_products
    """,
    """
    CREATE TABLE Raw_product_category AS
    SELECT product_category_name, product_category_name_english
    FROM src.Raw_product_category
    """,
]

INDEXES = [
    "CREATE INDEX idx_items_order ON Merged_raw_data_delivered(order_id)",
    "CREATE INDEX idx_orders_order ON Raw_orders(order_id)",
    "CREATE INDEX idx_reviews_order ON Raw_order_reviews(order_id)",
    "CREATE INDEX idx_geo_state ON State_centroids(customer_state)",
    "CREATE INDEX idx_geo_city ON City_centroids(city, state)",
    "CREATE INDEX idx_order_item_order ON Raw_order_item(order_id)",
    "CREATE INDEX idx_payments_order ON Raw_payments(order_id)",
    "CREATE INDEX idx_customer_id ON Raw_customer(customer_id)",
    "CREATE INDEX idx_products_id ON Raw_products(product_id)",
    "CREATE INDEX idx_category_name ON Raw_product_category(product_category_name)",
]


def main() -> None:
    if not SOURCE.exists():
        raise SystemExit(f"Source database not found: {SOURCE}")
    if BUILD.exists():
        BUILD.unlink()

    target = sqlite3.connect(BUILD)
    try:
        target.execute("ATTACH DATABASE ? AS src", (str(SOURCE),))
        for statement in STATEMENTS:
            target.execute(statement)
        for statement in INDEXES:
            target.execute(statement)
        target.commit()
        target.execute("VACUUM")
    finally:
        target.close()

    with BUILD.open("rb") as raw, gzip.open(TARGET, "wb", compresslevel=9) as packed:
        shutil.copyfileobj(raw, packed)

    print(f"database: {BUILD.stat().st_size / 1e6:.1f} MB")
    print(f"gzip:     {TARGET.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
