-- Витрины для дашборда и API. Создаются после расчёта признаков.

CREATE OR REPLACE VIEW v_monthly AS
SELECT strftime(vi.visit_date, '%Y-%m') AS month,
       COALESCE(SUM(vs.amount), 0) AS revenue,
       COUNT(DISTINCT vi.visit_id) AS cards,
       COUNT(DISTINCT vi.patient_id) AS patients
FROM visits vi LEFT JOIN visit_services vs USING (visit_id)
GROUP BY 1;

CREATE OR REPLACE VIEW v_services AS
SELECT s.service_id, s.name_norm AS name, s.category,
       COUNT(*) AS lines,
       COUNT(DISTINCT vi.patient_id) AS patients,
       SUM(vs.amount) AS revenue,
       SUM(vs.qty * vs.price) AS list_revenue,
       CASE WHEN s.cost_price IS NULL THEN NULL
            ELSE SUM(vs.amount) - SUM(vs.qty * s.cost_price) END AS margin
FROM visit_services vs
JOIN services s USING (service_id)
JOIN visits vi USING (visit_id)
GROUP BY s.service_id, s.name_norm, s.category, s.cost_price;

CREATE OR REPLACE VIEW v_recency AS
SELECT CASE WHEN recency_days <= 90 THEN '1) 0-90'
            WHEN recency_days <= 180 THEN '2) 91-180'
            WHEN recency_days <= 270 THEN '3) 181-270'
            ELSE '4) 271+' END AS bucket,
       COUNT(*) AS patients
FROM features GROUP BY 1;

CREATE OR REPLACE VIEW v_concentration AS
WITH r AS (
    SELECT monetary, ntile(5) OVER (ORDER BY monetary DESC) AS quintile
    FROM features WHERE monetary > 0)
SELECT quintile, COUNT(*) AS patients, SUM(monetary) AS revenue,
       SUM(monetary) / (SELECT SUM(monetary) FROM r) AS share
FROM r GROUP BY quintile;
