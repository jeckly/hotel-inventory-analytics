-- ============================================================
-- 12_procurement_forensics.sql
-- Version 4.2 — Procure-to-Consume Forensics
-- Price-Creep Detection & Split-Voucher Structuring Analysis
-- ============================================================

-- ─────────────────────────────────────────────────────────────
-- SECTION 1: Idempotent seed of 18 RECEIVING transactions with
--            forensic anomaly patterns (price creep + split-
--            voucher structuring + 3-way match variance)
-- ─────────────────────────────────────────────────────────────

DO $$
DECLARE
    v_txn_id   INT;
    v_loc_id   INT := 1;  -- Berlin front desk (default)
    v_wh_id    INT := 1;  -- Berlin Main Store
BEGIN
    -- ── Block A: PRICE CREEP (18-45% above baseline for item_id 1,2,3) ──

    -- PO-AUDIT-2026-01: Bath Soap 30g baseline RECEIVING (normal)
    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-01') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 2, 'PO-AUDIT-2026-01',
                'Procurement', '2026-07-10',
                'Supplier: Henkel GmbH | Invoice qty: 500 | Received qty: 500 | 3WM: OK')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 1, 500, 'PCS', 0.15, 'BT-A01');
    END IF;

    -- PO-AUDIT-2026-02: Bath Soap 30g — PRICE CREEP +28% (0.192 vs baseline 0.15)
    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-02') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 2, 'PO-AUDIT-2026-02',
                'Procurement', '2026-08-15',
                'Supplier: Henkel GmbH | Invoice qty: 500 | Received qty: 500 | 3WM: OK')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 1, 500, 'PCS', 0.192, 'BT-A02');
    END IF;

    -- PO-AUDIT-2026-03: Bath Soap 30g — PRICE CREEP +45% (0.218 vs baseline 0.15)
    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-03') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 2, 'PO-AUDIT-2026-03',
                'Procurement', '2026-09-20',
                'Supplier: Henkel GmbH | Invoice qty: 500 | Received qty: 490 | 3WM: QTY_VARIANCE -10')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 1, 490, 'PCS', 0.218, 'BT-A03');
    END IF;

    -- PO-AUDIT-2026-04: Shampoo 30ml baseline RECEIVING (normal)
    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-04') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 2, 'PO-AUDIT-2026-04',
                'Procurement', '2026-07-11',
                'Supplier: Beiersdorf AG | Invoice qty: 400 | Received qty: 400 | 3WM: OK')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 2, 400, 'PCS', 0.22, 'BT-B01');
    END IF;

    -- PO-AUDIT-2026-05: Shampoo 30ml — PRICE CREEP +36% (0.299 vs baseline 0.22)
    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-05') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 2, 'PO-AUDIT-2026-05',
                'Procurement', '2026-09-22',
                'Supplier: Beiersdorf AG | Invoice qty: 400 | Received qty: 400 | 3WM: OK')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 2, 400, 'PCS', 0.299, 'BT-B02');
    END IF;

    -- PO-AUDIT-2026-06: Conditioner 30ml baseline RECEIVING (normal)
    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-06') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 2, 'PO-AUDIT-2026-06',
                'Procurement', '2026-07-12',
                'Supplier: Procter & Gamble | Invoice qty: 350 | Received qty: 350 | 3WM: OK')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 3, 350, 'PCS', 0.22, 'BT-C01');
    END IF;

    -- PO-AUDIT-2026-07: Conditioner 30ml — PRICE CREEP +41% (0.310 vs baseline 0.22)
    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-07') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 2, 'PO-AUDIT-2026-07',
                'Procurement', '2026-10-05',
                'Supplier: Procter & Gamble | Invoice qty: 350 | Received qty: 335 | 3WM: QTY_VARIANCE -15')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 3, 335, 'PCS', 0.310, 'BT-C02');
    END IF;

    -- ── Block B: SPLIT-VOUCHER STRUCTURING (same date, same user, below €2000 each) ──

    -- PO-AUDIT-2026-08: Body Lotion split voucher #1 (user_id=2, date=2026-10-01)
    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-08') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 2, 'PO-AUDIT-2026-08',
                'Procurement', '2026-10-01',
                'Supplier: L-Oreal Deutschland | Invoice qty: 7500 | Received qty: 7500 | 3WM: OK')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 4, 7500, 'PCS', 0.258, 'BT-D01');
        -- 7500 * 0.258 = €1935.00 (below €2000 GM approval threshold)
    END IF;

    -- PO-AUDIT-2026-09: Body Lotion split voucher #2 — same user, same day
    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-09') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 2, 'PO-AUDIT-2026-09',
                'Procurement', '2026-10-01',
                'Supplier: L-Oreal Deutschland | Invoice qty: 7200 | Received qty: 7200 | 3WM: OK')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 4, 7200, 'PCS', 0.267, 'BT-D02');
        -- 7200 * 0.267 = €1922.40 (below €2000 GM approval threshold — STRUCTURING)
    END IF;

    -- PO-AUDIT-2026-10: Body Lotion split voucher #3 — same user, same day
    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-10') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 2, 'PO-AUDIT-2026-10',
                'Procurement', '2026-10-01',
                'Supplier: L-Oreal Deutschland | Invoice qty: 7100 | Received qty: 7100 | 3WM: OK')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 4, 7100, 'PCS', 0.271, 'BT-D03');
        -- 7100 * 0.271 = €1924.10 (below €2000 — STRUCTURING, 3rd voucher = CRITICAL)
    END IF;

    -- PO-AUDIT-2026-11: Dental Kit split voucher #1 (user_id=2, date=2026-10-15)
    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-11') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 2, 'PO-AUDIT-2026-11',
                'Procurement', '2026-10-15',
                'Supplier: Colgate-Palmolive GmbH | Invoice qty: 6400 | Received qty: 6400 | 3WM: OK')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 5, 6400, 'PCS', 0.302, 'BT-E01');
        -- 6400 * 0.302 = €1932.80
    END IF;

    -- PO-AUDIT-2026-12: Dental Kit split voucher #2 — same user, same day
    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-12') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 2, 'PO-AUDIT-2026-12',
                'Procurement', '2026-10-15',
                'Supplier: Colgate-Palmolive GmbH | Invoice qty: 6200 | Received qty: 6150 | 3WM: QTY_VARIANCE -50')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 5, 6150, 'PCS', 0.315, 'BT-E02');
        -- 6150 * 0.315 = €1937.25
    END IF;

    -- ── Block C: COMBINED (Price Creep + Split-Voucher on same day) ──

    -- PO-AUDIT-2026-13: Shower Cap combined anomaly #1 (user_id=2, date=2026-11-01)
    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-13') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 2, 'PO-AUDIT-2026-13',
                'Procurement', '2026-11-01',
                'Supplier: Vileda GmbH | Invoice qty: 35000 | Received qty: 35000 | 3WM: OK')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 6, 35000, 'PCS', 0.055, 'BT-F01');
        -- baseline=0.05, unit_price=0.055 → +10% creep; 35000*0.055=€1925.00
    END IF;

    -- PO-AUDIT-2026-14: Shower Cap combined anomaly #2 (same user, same day, +28% price creep)
    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-14') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 2, 'PO-AUDIT-2026-14',
                'Procurement', '2026-11-01',
                'Supplier: Vileda GmbH | Invoice qty: 29000 | Received qty: 28500 | 3WM: QTY_VARIANCE -500')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 6, 28500, 'PCS', 0.064, 'BT-F02');
        -- baseline=0.05, unit_price=0.064 → +28% creep; 28500*0.064=€1824.00 (split+creep)
    END IF;

    -- PO-AUDIT-2026-15 to 2026-18: Additional RECEIVING (mostly normal, for Benford baseline)
    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-15') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 2, 'PO-AUDIT-2026-15',
                'Procurement', '2026-07-25', 'Supplier: Henkel GmbH | 3WM: OK')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 1, 600, 'PCS', 0.150, 'BT-G01');
    END IF;

    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-16') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 2, 'PO-AUDIT-2026-16',
                'Procurement', '2026-08-20', 'Supplier: Beiersdorf AG | 3WM: OK')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 2, 450, 'PCS', 0.220, 'BT-H01');
    END IF;

    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-17') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 6, 'PO-AUDIT-2026-17',
                'Management', '2026-09-30', 'Supplier: Procter & Gamble | 3WM: OK')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 3, 300, 'PCS', 0.220, 'BT-I01');
    END IF;

    IF NOT EXISTS (SELECT 1 FROM transactions WHERE reference_no = 'PO-AUDIT-2026-18') THEN
        INSERT INTO transactions (txn_type, location_id, warehouse_id, user_id, reference_no,
                                  department_requestor, txn_date, remarks)
        VALUES ('RECEIVING', v_loc_id, v_wh_id, 6, 'PO-AUDIT-2026-18',
                'Management', '2026-10-28', 'Supplier: Vileda GmbH | 3WM: OK')
        RETURNING txn_id INTO v_txn_id;
        INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
        VALUES (v_txn_id, 6, 40000, 'PCS', 0.050, 'BT-J01');
    END IF;

    RAISE NOTICE 'Phase 1: 18 procurement transactions seeded (idempotent).';
END $$;


-- ─────────────────────────────────────────────────────────────
-- SECTION 2: v_procurement_price_anomalies
-- Detects: PRICE_CREEP, SPLIT_VOUCHER_STRUCTURING, COMBINED_PROCUREMENT_RISK
-- ─────────────────────────────────────────────────────────────

CREATE OR REPLACE VIEW v_procurement_price_anomalies AS
WITH receiving_lines AS (
    -- All RECEIVING transaction lines with transaction metadata
    SELECT
        tl.line_id,
        tl.txn_id,
        t.txn_date,
        t.user_id,
        t.reference_no,
        t.remarks,
        tl.item_id,
        i.item_name,
        tl.quantity,
        tl.unit_price,
        (tl.quantity * tl.unit_price)   AS line_total_eur
    FROM transaction_lines tl
    JOIN transactions t  ON tl.txn_id  = t.txn_id
    JOIN items        i  ON tl.item_id = i.item_id
    WHERE t.txn_type = 'RECEIVING'
),
item_price_stats AS (
    -- Median unit_price per item across all RECEIVING transactions
    SELECT
        item_id,
        PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY unit_price) AS median_unit_price,
        AVG(unit_price)                                          AS avg_unit_price,
        COUNT(*)                                                 AS purchase_count
    FROM receiving_lines
    GROUP BY item_id
),
daily_supplier_stats AS (
    -- Count of RECEIVING vouchers per (user, item, date) — detects split-PO structuring
    SELECT
        user_id,
        item_id,
        txn_date::DATE          AS txn_day,
        COUNT(*)                AS daily_voucher_count,
        SUM(line_total_eur)     AS daily_total_eur
    FROM receiving_lines
    GROUP BY user_id, item_id, txn_date::DATE
),
flagged AS (
    SELECT
        rl.line_id,
        rl.txn_id,
        rl.reference_no,
        rl.txn_date,
        rl.user_id,
        u.full_name             AS buyer_name,
        rl.item_id,
        rl.item_name,
        rl.quantity,
        rl.unit_price,
        rl.line_total_eur,
        ps.median_unit_price,
        ROUND(
            ((rl.unit_price - ps.median_unit_price)
            / NULLIF(ps.median_unit_price, 0) * 100)::NUMERIC, 2
        )                       AS price_deviation_pct,
        ds.daily_voucher_count,
        ds.daily_total_eur,
        rl.remarks,
        CASE
            WHEN rl.remarks LIKE '%QTY_VARIANCE%' THEN TRUE
            ELSE FALSE
        END                     AS has_3way_match_variance,
        CASE
            WHEN (rl.unit_price - ps.median_unit_price)
                 / NULLIF(ps.median_unit_price, 0) * 100 > 15
                 AND ds.daily_voucher_count >= 2
                 THEN 'COMBINED_PROCUREMENT_RISK'
            WHEN (rl.unit_price - ps.median_unit_price)
                 / NULLIF(ps.median_unit_price, 0) * 100 > 15
                 THEN 'PRICE_CREEP'
            WHEN ds.daily_voucher_count >= 2
                 AND rl.line_total_eur < 2000
                 AND ds.daily_total_eur >= 2000  -- split below €2,000 dual-approval cap
                 THEN 'SPLIT_VOUCHER_STRUCTURING'
            ELSE 'NORMAL'
        END                     AS anomaly_category,
        ROUND(
            ((rl.unit_price - ps.median_unit_price) * rl.quantity)::NUMERIC, 2
        )                       AS estimated_overpayment_eur
    FROM receiving_lines       rl
    JOIN item_price_stats  ps  ON rl.item_id = ps.item_id
    JOIN daily_supplier_stats ds
        ON  ds.user_id  = rl.user_id
        AND ds.item_id  = rl.item_id
        AND ds.txn_day  = rl.txn_date::DATE
    JOIN users u ON rl.user_id = u.user_id
)
SELECT
    line_id,
    txn_id,
    reference_no,
    txn_date,
    user_id,
    buyer_name,
    item_id,
    item_name,
    quantity,
    unit_price,
    median_unit_price,
    price_deviation_pct,
    daily_voucher_count,
    daily_total_eur,
    estimated_overpayment_eur,
    anomaly_category,
    CASE
        WHEN anomaly_category = 'COMBINED_PROCUREMENT_RISK' THEN 'CRITICAL'
        WHEN anomaly_category = 'PRICE_CREEP'
             AND price_deviation_pct > 30               THEN 'CRITICAL'
        WHEN anomaly_category IN ('PRICE_CREEP', 'SPLIT_VOUCHER_STRUCTURING')
                                                        THEN 'HIGH'
        ELSE 'NORMAL'
    END                                                 AS procurement_risk_level,
    has_3way_match_variance,
    remarks
FROM flagged
ORDER BY
    CASE anomaly_category
        WHEN 'COMBINED_PROCUREMENT_RISK'  THEN 1
        WHEN 'PRICE_CREEP'                THEN 2
        WHEN 'SPLIT_VOUCHER_STRUCTURING'  THEN 3
        ELSE 4
    END,
    estimated_overpayment_eur DESC NULLS LAST;

-- Verification
SELECT
    anomaly_category,
    procurement_risk_level,
    COUNT(*)                            AS records,
    SUM(estimated_overpayment_eur)      AS total_overpayment_eur
FROM v_procurement_price_anomalies
GROUP BY anomaly_category, procurement_risk_level
ORDER BY 1;
