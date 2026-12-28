-- Предварительная сверка данных (PostgreSQL, 0018 и 0019).
-- При необходимости замените diplom_all на имя проверяемой схемы.
BEGIN READ ONLY;
SET LOCAL search_path TO diplom_all;

SELECT id, count(*) AS duplicate_ids
FROM user_group GROUP BY id HAVING count(*) > 1;

SELECT id_user_group, count(*) AS open_lists
FROM user_group_purchase p WHERE actual_date IS NULL
  AND (to_jsonb(p)->>'status') IS DISTINCT FROM 'cancelled'
GROUP BY id_user_group HAVING count(*) > 1;

WITH refs AS (
    SELECT 'membership' AS kind, id_user_group FROM user_group_user
    UNION ALL SELECT 'stock', id_user_group FROM user_group_product
    UNION ALL SELECT 'purchase', id_user_group FROM user_group_purchase
    UNION ALL SELECT 'line', id_user_group FROM user_group_purchase_product
)
SELECT kind, count(*) AS missing_group
FROM refs LEFT JOIN user_group g ON g.id = refs.id_user_group
WHERE g.id IS NULL GROUP BY kind;

SELECT count(*) AS lines_without_matching_purchase
FROM user_group_purchase_product l
LEFT JOIN user_group_purchase p
  ON p.id = l.id_user_group_purchase AND p.id_user_group = l.id_user_group
WHERE p.id IS NULL;

WITH movements AS (
    SELECT 'consumption' AS kind, id_user_group_product FROM user_group_product_consumption
    UNION ALL SELECT 'waste', id_user_group_product FROM user_group_product_waste
)
SELECT kind, count(*) AS missing_lot
FROM movements LEFT JOIN user_group_product p ON p.id = movements.id_user_group_product
WHERE p.id IS NULL GROUP BY kind;

-- До 0019 поле отсутствует: все имеющиеся группы требуют проверки происхождения.
SELECT g.id, coalesce(to_jsonb(g)->>'data_mode', 'legacy') AS data_mode,
       (SELECT count(*) FROM user_group_product p WHERE p.id_user_group = g.id) AS lots,
       (SELECT count(*) FROM user_group_purchase b WHERE b.id_user_group = g.id) AS purchases
FROM user_group g ORDER BY g.id;
ROLLBACK;
