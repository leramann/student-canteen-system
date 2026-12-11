-- Synthetic Sprint 4 data for an isolated demo database only.
-- This script adds rows; it never deletes or updates existing application data.
-- MariaDB runs it only when initializing a new Compose database volume.

INSERT INTO categories (title, description)
SELECT 'Демо Sprint 4', 'Искусственные данные для демонстрации проекта'
WHERE NOT EXISTS (
  SELECT 1 FROM categories WHERE title = 'Демо Sprint 4'
);

INSERT INTO menu_items (
  category_id, name, description, price, avg_prep_time_mins,
  is_available, is_special, discount_percentage, is_vegan, is_spicy,
  meat_type, image_id
)
SELECT c.category_id, 'Демо: Суп дня', 'Тестовая позиция для демонстрации',
       85.00, 8, 1, 0, 0, 0, 0, 'none', NULL
FROM categories c
WHERE c.title = 'Демо Sprint 4'
  AND NOT EXISTS (
    SELECT 1 FROM menu_items m
    WHERE m.category_id = c.category_id AND m.name = 'Демо: Суп дня'
  );

DROP TEMPORARY TABLE IF EXISTS sprint4_demo_orders;
CREATE TEMPORARY TABLE sprint4_demo_orders (
  order_no INT PRIMARY KEY,
  days_ago INT NOT NULL,
  order_hour INT NOT NULL,
  order_minute INT NOT NULL,
  wait_minutes INT NOT NULL,
  quantity INT NOT NULL
);

-- 60 synthetic lunch orders, five minutes apart. Their wait is calculated
-- from queue load and item count so the demo can compare the model to a baseline.
INSERT INTO sprint4_demo_orders (
  order_no, days_ago, order_hour, order_minute, wait_minutes, quantity
)
SELECT n,
       FLOOR((n - 1) / 10) + 1,
       12,
       MOD(n - 1, 10) * 5,
       5 + 3 * LEAST(MOD(n - 1, 10), 4) + 2 * (1 + MOD(n - 1, 3)),
       1 + MOD(n - 1, 3)
FROM (
  SELECT ones.digit + tens.digit * 10 + 1 AS n
  FROM (
    SELECT 0 AS digit UNION ALL SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4
    UNION ALL SELECT 5 UNION ALL SELECT 6 UNION ALL SELECT 7 UNION ALL SELECT 8 UNION ALL SELECT 9
  ) AS ones
  CROSS JOIN (
    SELECT 0 AS digit UNION ALL SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4 UNION ALL SELECT 5
  ) AS tens
) AS numbers;

INSERT IGNORE INTO users (full_name, identifier, role)
SELECT CONCAT('Демо студент ', d.order_no),
       CONCAT('demo_sprint4_', LPAD(d.order_no, 2, '0')),
       'student'
FROM sprint4_demo_orders d;

INSERT INTO orders (user_id, status, fulfillment_type, target_time, total_amount, created_at)
SELECT u.user_id, 'ready', 'pickup',
       DATE_ADD(TIMESTAMP(DATE_SUB(CURDATE(), INTERVAL d.days_ago DAY), MAKETIME(d.order_hour, d.order_minute, 0)), INTERVAL 30 MINUTE),
       85.00 * d.quantity,
       TIMESTAMP(DATE_SUB(CURDATE(), INTERVAL d.days_ago DAY), MAKETIME(d.order_hour, d.order_minute, 0))
FROM sprint4_demo_orders d
JOIN users u ON u.identifier = CONCAT('demo_sprint4_', LPAD(d.order_no, 2, '0'))
LEFT JOIN orders existing_order ON existing_order.user_id = u.user_id
WHERE existing_order.order_id IS NULL;

INSERT INTO order_items (order_id, item_id, quantity, unit_price)
SELECT o.order_id, m.item_id, d.quantity, m.price
FROM sprint4_demo_orders d
JOIN users u ON u.identifier = CONCAT('demo_sprint4_', LPAD(d.order_no, 2, '0'))
JOIN orders o ON o.user_id = u.user_id
JOIN categories c ON c.title = 'Демо Sprint 4'
JOIN menu_items m ON m.category_id = c.category_id AND m.name = 'Демо: Суп дня'
LEFT JOIN order_items existing_item ON existing_item.order_id = o.order_id
WHERE existing_item.order_item_id IS NULL;

INSERT INTO order_status_history (order_id, status, changed_at)
SELECT o.order_id, 'new', o.created_at
FROM sprint4_demo_orders d
JOIN users u ON u.identifier = CONCAT('demo_sprint4_', LPAD(d.order_no, 2, '0'))
JOIN orders o ON o.user_id = u.user_id
WHERE NOT EXISTS (
  SELECT 1 FROM order_status_history h WHERE h.order_id = o.order_id AND h.status = 'new'
);

INSERT INTO order_status_history (order_id, status, changed_at)
SELECT o.order_id, 'accepted', DATE_ADD(o.created_at, INTERVAL 1 MINUTE)
FROM sprint4_demo_orders d
JOIN users u ON u.identifier = CONCAT('demo_sprint4_', LPAD(d.order_no, 2, '0'))
JOIN orders o ON o.user_id = u.user_id
WHERE NOT EXISTS (
  SELECT 1 FROM order_status_history h WHERE h.order_id = o.order_id AND h.status = 'accepted'
);

INSERT INTO order_status_history (order_id, status, changed_at)
SELECT o.order_id, 'cooking', DATE_ADD(o.created_at, INTERVAL 2 MINUTE)
FROM sprint4_demo_orders d
JOIN users u ON u.identifier = CONCAT('demo_sprint4_', LPAD(d.order_no, 2, '0'))
JOIN orders o ON o.user_id = u.user_id
WHERE NOT EXISTS (
  SELECT 1 FROM order_status_history h WHERE h.order_id = o.order_id AND h.status = 'cooking'
);

INSERT INTO order_status_history (order_id, status, changed_at)
SELECT o.order_id, 'ready', DATE_ADD(o.created_at, INTERVAL d.wait_minutes MINUTE)
FROM sprint4_demo_orders d
JOIN users u ON u.identifier = CONCAT('demo_sprint4_', LPAD(d.order_no, 2, '0'))
JOIN orders o ON o.user_id = u.user_id
WHERE NOT EXISTS (
  SELECT 1 FROM order_status_history h WHERE h.order_id = o.order_id AND h.status = 'ready'
);

DROP TEMPORARY TABLE sprint4_demo_orders;
