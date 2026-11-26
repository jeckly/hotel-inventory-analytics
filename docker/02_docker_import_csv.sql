-- ═══════════════════════════════════════════════════════════════
--  docker/02_docker_import_csv.sql
--  Container Initialization: Bulk CSV Ingestion from /mock_data
--  (Executed automatically by postgres:15-alpine on first boot)
-- ═══════════════════════════════════════════════════════════════

COPY locations(location_id, location_name, location_type, address, city, country, created_at)
FROM '/mock_data/01_locations.csv'
WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

COPY suppliers(supplier_id, supplier_name, contact_person, phone, email, address, city, country, lead_time_days, is_active, created_at)
FROM '/mock_data/02_suppliers.csv'
WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

COPY items(item_id, category_id, item_code, item_name, brand, purchase_uom, usage_uom, conversion_factor, unit_cost, selling_price, reorder_point, is_hazardous, is_active, created_at, updated_at)
FROM '/mock_data/04_items.csv'
WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

COPY warehouses(warehouse_id, location_id, warehouse_name, zone, created_at)
FROM '/mock_data/06_warehouses.csv'
WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

COPY users(user_id, full_name, role, location_id, is_active, created_at)
FROM '/mock_data/07_users.csv'
WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

COPY item_suppliers(item_supplier_id, item_id, supplier_id, last_purchase_price, last_supply_date, is_preferred)
FROM '/mock_data/05_item_suppliers.csv'
WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

COPY inventory_stock(stock_id, item_id, warehouse_id, batch_no, qty_on_hand, qty_reserved, expiry_date, rack_location, last_counted, updated_at)
FROM '/mock_data/08_inventory_stock.csv'
WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

COPY transactions(txn_id, txn_type, location_id, warehouse_id, supplier_id, user_id, reference_no, department_requestor, txn_date, remarks, created_at)
FROM '/mock_data/09_transactions.csv'
WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

COPY transaction_lines(line_id, txn_id, item_id, quantity, uom, unit_price, batch_no, expiry_date, room_number, remarks)
FROM '/mock_data/10_transaction_lines.csv'
WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

-- Reset auto-increment sequences after bulk load
SELECT setval('locations_location_id_seq',          (SELECT COALESCE(MAX(location_id), 1)       FROM locations));
SELECT setval('suppliers_supplier_id_seq',          (SELECT COALESCE(MAX(supplier_id), 1)       FROM suppliers));
SELECT setval('item_categories_category_id_seq',    (SELECT COALESCE(MAX(category_id), 1)       FROM item_categories));
SELECT setval('items_item_id_seq',                  (SELECT COALESCE(MAX(item_id), 1)           FROM items));
SELECT setval('item_suppliers_item_supplier_id_seq', (SELECT COALESCE(MAX(item_supplier_id), 1) FROM item_suppliers));
SELECT setval('warehouses_warehouse_id_seq',        (SELECT COALESCE(MAX(warehouse_id), 1)      FROM warehouses));
SELECT setval('users_user_id_seq',                  (SELECT COALESCE(MAX(user_id), 1)           FROM users));
SELECT setval('inventory_stock_stock_id_seq',       (SELECT COALESCE(MAX(stock_id), 1)          FROM inventory_stock));
SELECT setval('transactions_txn_id_seq',            (SELECT COALESCE(MAX(txn_id), 1)            FROM transactions));
SELECT setval('transaction_lines_line_id_seq',      (SELECT COALESCE(MAX(line_id), 1)           FROM transaction_lines));
