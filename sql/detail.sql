SELECT sku, sum(cents) AS revenue
FROM (
    SELECT sku, cents FROM sales_1
    UNION ALL
    SELECT sku, cents FROM sales_2
) AS detail
GROUP BY sku
ORDER BY revenue DESC, sku ASC
LIMIT 20;
