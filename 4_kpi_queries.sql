-- KPI queries for the Inventory & Supplier Performance project (MySQL)
-- Tables: sales, inventory, purchase_orders, products, suppliers
-- In MySQL Workbench: run  USE supply_chain;  first, then run one query at a time.
-- Each query starts with a "-- Qx" title line and ends with a semicolon.

USE supply_chain;

-- Q1_stock_aging: how old is our stock, and how much money is tied up in each age group
SELECT
    CASE
        WHEN age_days IS NULL THEN 'Unknown'
        WHEN age_days <= 30 THEN '0-30 days'
        WHEN age_days <= 60 THEN '31-60 days'
        WHEN age_days <= 90 THEN '61-90 days'
        ELSE '90+ days'
    END AS age_bucket,
    COUNT(*) AS products,
    SUM(stock_on_hand) AS units,
    ROUND(SUM(stock_value), 0) AS stock_value
FROM inventory
GROUP BY age_bucket
ORDER BY MIN(COALESCE(age_days, 9999));

-- Q2_overstock_top15: the 15 products with the most money stuck in old stock (90+ days)
SELECT
    i.product_id,
    p.product_name,
    p.category,
    i.stock_on_hand,
    p.avg_monthly_demand,
    ROUND(i.stock_on_hand / NULLIF(p.avg_monthly_demand, 0), 1) AS months_of_stock,
    i.age_days,
    ROUND(i.stock_value, 0) AS stock_value
FROM inventory i
JOIN products p ON p.product_id = i.product_id
WHERE i.age_days > 90
ORDER BY i.stock_value DESC
LIMIT 15;

-- Q3_stockout_risk: products below their reorder level (we may run out)
SELECT
    i.product_id,
    p.product_name,
    p.category,
    s.supplier_name,
    i.stock_on_hand,
    i.reorder_level,
    i.reorder_level - i.stock_on_hand AS shortfall,
    ROUND(i.stock_on_hand / NULLIF(p.avg_monthly_demand / 30.0, 0), 1) AS days_of_stock_left
FROM inventory i
JOIN products p ON p.product_id = i.product_id
JOIN suppliers s ON s.supplier_id = i.supplier_id
WHERE i.stock_on_hand < i.reorder_level
ORDER BY days_of_stock_left ASC;

-- Q4_inventory_summary: one-row headline numbers for the dashboard cards
SELECT
    COUNT(*) AS total_products,
    ROUND(SUM(stock_value), 0) AS total_stock_value,
    SUM(CASE WHEN stock_on_hand < reorder_level THEN 1 ELSE 0 END) AS products_below_reorder,
    SUM(CASE WHEN age_days > 90 THEN 1 ELSE 0 END) AS products_90plus_days,
    ROUND(SUM(CASE WHEN age_days > 90 THEN stock_value ELSE 0 END), 0) AS value_90plus_days,
    ROUND(100.0 * SUM(CASE WHEN age_days > 90 THEN stock_value ELSE 0 END) / SUM(stock_value), 1) AS pct_value_90plus
FROM inventory;

-- Q5_monthly_sales: sales trend by month
SELECT
    LEFT(order_date, 7) AS month,
    COUNT(DISTINCT order_id) AS orders,
    SUM(order_item_quantity) AS units_sold,
    ROUND(SUM(sales), 0) AS revenue
FROM sales
GROUP BY LEFT(order_date, 7)
ORDER BY month;

-- Q6_category_sales: which categories earn the most
SELECT
    category_name,
    SUM(order_item_quantity) AS units_sold,
    ROUND(SUM(sales), 0) AS revenue
FROM sales
GROUP BY category_name
ORDER BY revenue DESC
LIMIT 15;

-- Q7_top10_products: best selling products
SELECT
    product_name,
    SUM(order_item_quantity) AS units_sold,
    ROUND(SUM(sales), 0) AS revenue
FROM sales
GROUP BY product_id, product_name
ORDER BY revenue DESC
LIMIT 10;

-- Q8_bottom10_products: worst selling products (candidates to stop stocking)
SELECT
    product_name,
    SUM(order_item_quantity) AS units_sold,
    ROUND(SUM(sales), 0) AS revenue
FROM sales
GROUP BY product_id, product_name
ORDER BY revenue ASC
LIMIT 10;

-- Q9_supplier_performance: on-time delivery % and average delay per supplier
SELECT
    s.supplier_name,
    s.country,
    COUNT(*) AS deliveries,
    ROUND(100.0 * SUM(CASE WHEN po.is_late = 0 THEN 1 ELSE 0 END) / COUNT(*), 1) AS on_time_pct,
    ROUND(AVG(CASE WHEN po.is_late = 1 THEN po.delay_days END), 1) AS avg_delay_when_late,
    ROUND(SUM(po.po_value), 0) AS total_po_value
FROM purchase_orders po
JOIN suppliers s ON s.supplier_id = po.supplier_id
WHERE po.delivered = 1
GROUP BY s.supplier_id, s.supplier_name, s.country
ORDER BY on_time_pct ASC;

-- Q10_shipping_mode_lateness: customer delivery performance by shipping mode
SELECT
    shipping_mode,
    COUNT(*) AS order_items,
    ROUND(100.0 * AVG(late_flag), 1) AS late_pct,
    ROUND(AVG(delay_days), 2) AS avg_delay_days
FROM sales
GROUP BY shipping_mode
ORDER BY late_pct DESC;

-- Q11_reorder_plan: what to order now (products below reorder level)
-- suggested quantity = enough for 2 months of demand, minus what we already have
SELECT
    i.product_id,
    p.product_name,
    s.supplier_name,
    i.stock_on_hand,
    i.reorder_level,
    p.avg_monthly_demand,
    GREATEST(0, CAST(ROUND(p.avg_monthly_demand * 2 - i.stock_on_hand) AS SIGNED)) AS suggested_order_qty,
    ROUND(GREATEST(0, p.avg_monthly_demand * 2 - i.stock_on_hand) * i.unit_cost, 0) AS estimated_cost
FROM inventory i
JOIN products p ON p.product_id = i.product_id
JOIN suppliers s ON s.supplier_id = i.supplier_id
WHERE i.stock_on_hand < i.reorder_level
ORDER BY estimated_cost DESC;

-- Q12_overstock_vs_demand: products holding more than 6 months of stock
SELECT
    i.product_id,
    p.product_name,
    i.stock_on_hand,
    p.avg_monthly_demand,
    ROUND(i.stock_on_hand / NULLIF(p.avg_monthly_demand, 0), 1) AS months_of_stock,
    ROUND(i.stock_value, 0) AS stock_value
FROM inventory i
JOIN products p ON p.product_id = i.product_id
WHERE i.stock_on_hand / NULLIF(p.avg_monthly_demand, 0) > 6
ORDER BY i.stock_value DESC;
