# Builds examples/shop.db: a small made-up shop as a star, to try the harness on.
#   python examples/make_shop.py [path]
import random
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

CUSTOMERS = [
    ("Ada", "Athens", "retail"), ("Bram", "Athens", "trade"), ("Chidi", "Corinth", "retail"),
    ("Dora", "Corinth", "retail"), ("Emre", "Delos", "trade"), ("Fenna", "Delos", "retail"),
    ("Goran", "Athens", "retail"), ("Hana", "Thebes", "trade"), ("Ilse", "Thebes", "retail"),
    ("Jonas", "Corinth", "trade"), ("Kirra", "Delos", "retail"), ("Lev", "Athens", "retail"),
]
PRODUCTS = [
    ("olive oil", "pantry", 12.0), ("honey", "pantry", 18.5), ("figs", "fruit", 6.0),
    ("bread", "bakery", 3.25), ("cheese", "dairy", 9.0), ("wine", "cellar", 30.5),
    ("olives", "pantry", 4.75), ("grapes", "fruit", 5.5), ("yoghurt", "dairy", 2.8),
    ("barley cake", "bakery", 7.4),
]


def build(path):
    path = Path(path)
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    con.executescript("""
        create table dim_date (date_key integer primary key, day text, month text, weekday text);
        create table dim_customer (customer_key integer primary key, name text, city text, segment text);
        create table customer_contact (customer_key integer, kind text, value text);
        create table dim_product (product_key integer primary key, name text, category text, unit_price real);
        create table fact_sales (sale_id integer primary key, date_key integer, customer_key integer,
                                 product_key integer, quantity integer, amount real);
    """)
    start = date(2026, 1, 1)
    days = [start + timedelta(n) for n in range(90)]
    con.executemany("insert into dim_date values (?, ?, ?, ?)",
                    [(int(d.strftime("%Y%m%d")), d.isoformat(), d.strftime("%Y-%m"), d.strftime("%A")) for d in days])
    con.executemany("insert into dim_customer values (?, ?, ?, ?)", [(n, *c) for n, c in enumerate(CUSTOMERS, 1)])
    # Two contact rows for every customer: join through this and every row doubles.
    for n, (name, _, _) in enumerate(CUSTOMERS, 1):
        con.execute("insert into customer_contact values (?, 'email', ?)", (n, f"{name.lower()}@example.com"))
        con.execute("insert into customer_contact values (?, 'phone', ?)", (n, f"555-01{n:02d}"))
    con.executemany("insert into dim_product values (?, ?, ?, ?)", [(n, *p) for n, p in enumerate(PRODUCTS, 1)])
    r = random.Random(7)
    buyers = range(1, 11)  # the last two customers never buy anything
    for sale in range(1, 241):
        d, product = r.choice(days), r.randrange(len(PRODUCTS))
        quantity = r.choice([1, 1, 1, 2, 2, 3, 4, 5, 6])
        con.execute("insert into fact_sales values (?, ?, ?, ?, ?, ?)",
                    (sale, int(d.strftime("%Y%m%d")), r.choice(buyers), product + 1, quantity,
                     round(quantity * PRODUCTS[product][2], 2)))
    con.commit()
    con.close()
    return path


if __name__ == "__main__":
    out = build(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("shop.db"))
    print(f"wrote {out}")
