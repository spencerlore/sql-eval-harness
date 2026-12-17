# A stand-in for a model, so the harness can be tried with nothing else installed.
# It reads the case as JSON on stdin and prints SQL, like a real --cmd would.
# Five answers are right. Seven carry a mistake of the kind models make.
import json
import sys

ANSWERS = {
    # right, with the columns renamed and the other way round
    "q01": "SELECT unit_price AS price, name AS product FROM dim_product WHERE unit_price > 10 ORDER BY 1",
    "q02": "SELECT name FROM dim_customer WHERE city = 'Athens';",
    # joins through the contact table, which has two rows per customer
    "q03": """SELECT s.sale_id, c.name, s.amount
FROM fact_sales s
JOIN dim_customer c ON c.customer_key = s.customer_key
JOIN customer_contact k ON k.customer_key = c.customer_key
WHERE s.date_key = 20260115""",
    "q04": """SELECT category, SUM(amount) AS revenue
FROM (SELECT p.category, s.amount FROM dim_product p, fact_sales s WHERE p.product_key = s.product_key)
GROUP BY category""",
    # an inner join drops the customers with no sales
    "q05": """SELECT c.name, COUNT(*) AS sales
FROM dim_customer c JOIN fact_sales s ON s.customer_key = c.customer_key
GROUP BY c.name""",
    # right, worked out as a sum over a count
    "q06": """SELECT c.city, SUM(s.amount) / COUNT(*) AS average
FROM dim_customer c JOIN fact_sales s ON s.customer_key = c.customer_key
GROUP BY c.city""",
    # counts sales, not customers
    "q07": """SELECT COUNT(*) AS customers
FROM fact_sales s JOIN dim_date d ON d.date_key = s.date_key
WHERE d.month = '2026-02'""",
    # a DISTINCT nobody asked for
    "q08": """SELECT DISTINCT p.name
FROM fact_sales s JOIN dim_product p ON p.product_key = s.product_key
WHERE s.quantity >= 5""",
    # oldest first
    "q09": """SELECT d.month, SUM(s.amount) AS revenue
FROM fact_sales s JOIN dim_date d ON d.date_key = s.date_key
GROUP BY d.month ORDER BY d.month""",
    # two statements
    "q10": """CREATE TEMP VIEW by_day AS SELECT date_key, SUM(amount) AS revenue FROM fact_sales GROUP BY date_key;
SELECT d.weekday, SUM(v.revenue) FROM by_day v JOIN dim_date d ON d.date_key = v.date_key GROUP BY d.weekday""",
    # right, and wrapped in a code block the way chat models do
    "q11": """Here is the query:

```sql
WITH ranked AS (
  SELECT c.name, s.amount,
         ROW_NUMBER() OVER (PARTITION BY c.customer_key ORDER BY s.amount DESC) AS n
  FROM fact_sales s JOIN dim_customer c ON c.customer_key = s.customer_key
)
SELECT name, amount FROM ranked WHERE n = 1
```""",
    # a column that does not exist
    "q12": """SELECT d.day, SUM(SUM(s.ammount)) OVER (ORDER BY d.day) AS running
FROM fact_sales s JOIN dim_date d ON d.date_key = s.date_key
WHERE d.month = '2026-01' GROUP BY d.day ORDER BY d.day""",
}

case = json.load(sys.stdin)
print(ANSWERS.get(case["id"], ""))
