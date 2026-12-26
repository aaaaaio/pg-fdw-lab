SELECT sku, sum(amount)::bigint AS revenue
FROM (
    SELECT sku, sum(cents) AS amount FROM sales_1 GROUP BY sku
    UNION ALL
    SELECT sku, cents AS amount FROM sales_2
) AS mixed
GROUP BY sku
ORDER BY revenue DESC, sku ASC
LIMIT 20;
