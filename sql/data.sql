-- Parameters: rows per shard, number of products, shard number (1 or 2).
CREATE TABLE sales AS
SELECT i AS local_id, 1 + ((i - 1) % {groups}) AS sku,
       100 + (((i::bigint * 7919 + 104729 * {shard}) % 99991)::int) AS cents
FROM generate_series(1, {rows}) AS s(i);
ANALYZE sales;
