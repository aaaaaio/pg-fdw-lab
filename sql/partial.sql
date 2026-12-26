SELECT sku, sum(subtotal)::bigint AS revenue
FROM (
    SELECT sku, sum(cents) AS subtotal FROM sales_1 GROUP BY sku
    UNION ALL
    SELECT sku, sum(cents) AS subtotal FROM sales_2 GROUP BY sku
) AS partial
GROUP BY sku
ORDER BY revenue DESC, sku ASC
LIMIT 20;
