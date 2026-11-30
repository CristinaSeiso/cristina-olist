-- database: ./Queries.sqlite

DROP VIEW IF EXISTS Merged_raw_data_delivered;

CREATE VIEW Merged_raw_data_delivered AS
SELECT
  oi.order_id,
  CAST(oi.order_item_id AS INTEGER) AS order_item_id,
  oi.product_id,
  oi.seller_id,
  CAST(oi.price AS REAL) AS price,
  od.customer_id,
  od.order_status,
  od.order_purchase_timestamp,
  od.order_approved_at,
  od.order_delivered_customer_date,
  cd.customer_unique_id,
  cd.customer_zip_code_prefix,
  cd.customer_city,
  cd.customer_state,
  CASE
    WHEN pd.product_category_name IS NULL
      OR TRIM(pd.product_category_name) = ''
    THEN 'others'
    ELSE pd.product_category_name
  END AS product_category_name,
  CASE
    WHEN pd.product_category_name =
      'portateis_cozinha_e_preparadores_de_alimentos'
    THEN 'portable kitchen appliances and food processors'
    WHEN pd.product_category_name = 'pc_gamer'
    THEN 'gaming PC'
    WHEN pc.product_category_name_english IS NULL
      OR TRIM(pc.product_category_name_english) = ''
    THEN 'others'
    ELSE pc.product_category_name_english
  END AS product_category_english
FROM Raw_order_item AS oi
LEFT JOIN Raw_orders AS od
  ON oi.order_id = od.order_id
LEFT JOIN Raw_customer AS cd
  ON od.customer_id = cd.customer_id
LEFT JOIN Raw_products AS pd
  ON oi.product_id = pd.product_id
LEFT JOIN Raw_product_category AS pc
  ON pc.product_category_name = pd.product_category_name
WHERE od.order_status = 'delivered'
  AND od.order_delivered_customer_date IS NOT NULL
  AND TRIM(od.order_delivered_customer_date) <> '';
