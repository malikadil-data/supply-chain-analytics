# Generates SIMULATED inventory, suppliers and purchase orders from the real DataCo sales file.
# Output goes to data/raw. Needs DataCoSupplyChainDataset.csv in the same folder.

import os
import numpy as np
import pandas as pd

SALES_FILE = "DataCoSupplyChainDataset.csv"
OUT_DIR = os.path.join("data", "raw")
SEED = 42

rng = np.random.default_rng(SEED)
os.makedirs(OUT_DIR, exist_ok=True)

# Load sales
use_cols = [
    "Product Card Id", "Product Name", "Category Name", "Product Price",
    "order date (DateOrders)", "Order Item Quantity",
]
sales = pd.read_csv(SALES_FILE, encoding="latin-1", usecols=use_cols)
raw_dates = sales["order date (DateOrders)"].astype(str).str.strip()
parsed = pd.to_datetime(raw_dates, format="%m/%d/%Y %H:%M", errors="coerce")
# try flexible parsing for rows that did not match
fallback = pd.to_datetime(raw_dates[parsed.isna()], errors="coerce")
parsed = parsed.fillna(fallback)
sales["order_date"] = parsed
bad = sales["order_date"].isna() | (sales["order_date"] < "2000-01-01") | (sales["order_date"] > "2030-12-31")
print(f"Dropping {int(bad.sum())} rows with missing or impossible dates")
sales = sales[~bad]

as_of = sales["order_date"].max().normalize()
first = sales["order_date"].min().normalize()
span_days = max(int((as_of - first) / pd.Timedelta(days=1)), 60)
months_span = max(span_days / 30.0, 1)
print(f"Sales date range: {first.date()} to {as_of.date()} ({span_days} days)")

# Product master
prod = (
    sales.groupby("Product Card Id")
    .agg(
        product_name=("Product Name", "first"),
        category=("Category Name", "first"),
        list_price=("Product Price", "median"),
        total_qty=("Order Item Quantity", "sum"),
    )
    .reset_index()
    .rename(columns={"Product Card Id": "product_id"})
)
prod["avg_monthly_demand"] = (prod["total_qty"] / months_span).round(1)
prod["unit_cost"] = (prod["list_price"] * rng.uniform(0.55, 0.80, len(prod))).round(2)

# Suppliers
supplier_names = [
    "Alpha Traders", "Beta Supply Co", "Crescent Wholesale", "Delta Sourcing",
    "Eagle Imports", "Falcon Logistics", "Golden Mart", "Horizon Distributors",
    "Indus Suppliers", "Jupiter Trading", "Karakoram Goods", "Lahore Bulk House",
]
n_sup = len(supplier_names)
suppliers = pd.DataFrame({
    "supplier_id": [f"S{str(i + 1).zfill(2)}" for i in range(n_sup)],
    "supplier_name": supplier_names,
    "country": rng.choice(["Pakistan", "China", "UAE", "Turkey"], n_sup, p=[0.5, 0.25, 0.15, 0.10]),
    "promised_lead_days": rng.integers(5, 21, n_sup),
    # some suppliers are good, some are bad
    "late_probability": np.round(rng.uniform(0.05, 0.60, n_sup), 2),
})

# Each category gets 1-3 suppliers, each product gets one of them
cats = prod["category"].unique()
cat_suppliers = {c: rng.choice(suppliers["supplier_id"], size=int(rng.integers(1, 4)), replace=False) for c in cats}
prod["supplier_id"] = [rng.choice(cat_suppliers[c]) for c in prod["category"]]

# Inventory
# healthy / overstocked / low stock
status = rng.choice(["healthy", "over", "low"], len(prod), p=[0.50, 0.25, 0.25])
demand = prod["avg_monthly_demand"].clip(lower=1).to_numpy()
reorder = np.ceil(demand * rng.uniform(0.8, 1.5, len(prod))).astype(int)

stock, days_ago = [], []
for s, d, r in zip(status, demand, reorder):
    if s == "healthy":
        stock.append(int(d * rng.uniform(1.0, 2.5)))
        days_ago.append(int(rng.integers(0, 60)))
    elif s == "over":
        stock.append(int(d * rng.uniform(6, 15)))
        days_ago.append(int(rng.integers(90, 400)))
    else:
        stock.append(int(r * rng.uniform(0.0, 0.7)))
        days_ago.append(int(rng.integers(0, 45)))

inv = pd.DataFrame({
    "product_id": prod["product_id"],
    "product_name": prod["product_name"],
    "warehouse": rng.choice(["Lahore-Main", "Karachi", "Islamabad"], len(prod)),
    "stock_on_hand": stock,
    "reorder_level": reorder,
    "unit_cost": prod["unit_cost"],
    "last_received_date": [(as_of - pd.Timedelta(days=int(x))).strftime("%Y-%m-%d") for x in days_ago],
    "supplier_id": prod["supplier_id"],
})

# Make the data messy on purpose
inv = inv.astype({"stock_on_hand": "object"})
n = len(inv)
inv.loc[rng.choice(n, max(1, int(n * 0.04)), replace=False), "last_received_date"] = np.nan  # blank dates
inv.loc[rng.choice(n, max(1, int(n * 0.02)), replace=False), "stock_on_hand"] = -5  # entry errors
inv.loc[rng.choice(n, max(1, int(n * 0.03)), replace=False), "stock_on_hand"] = np.nan  # missing stock
names = inv["product_name"].astype(str)
upper = rng.choice(n, max(1, int(n * 0.10)), replace=False)
spaced = rng.choice(n, max(1, int(n * 0.10)), replace=False)
names.iloc[upper] = names.iloc[upper].str.upper()
names.iloc[spaced] = "  " + names.iloc[spaced] + " "
inv["product_name"] = names
inv = pd.concat([inv, inv.sample(max(1, int(n * 0.03)), random_state=SEED)], ignore_index=True)  # duplicates
inv = inv.sample(frac=1, random_state=SEED).reset_index(drop=True)

# Purchase orders
sup_lookup = suppliers.set_index("supplier_id")
rows = []
po_no = 1
for _, p in prod.iterrows():
    sup = sup_lookup.loc[p["supplier_id"]]
    n_po = int(rng.integers(3, 9))
    for _ in range(n_po):
        order_dt = as_of - pd.Timedelta(days=int(rng.integers(20, span_days)))
        promised = order_dt + pd.Timedelta(days=int(sup["promised_lead_days"]))
        if rng.random() < sup["late_probability"]:
            actual = promised + pd.Timedelta(days=int(rng.integers(1, 15)))
        else:
            actual = promised - pd.Timedelta(days=int(rng.integers(0, 3)))
        qty = int(max(10, p["avg_monthly_demand"] * rng.uniform(0.8, 2.5)))
        rows.append({
            "po_id": f"PO{str(po_no).zfill(6)}",
            "supplier_id": p["supplier_id"],
            "product_id": p["product_id"],
            "order_date": order_dt,
            "promised_date": promised,
            "actual_delivery_date": actual,
            "qty_ordered": qty,
            "unit_cost": p["unit_cost"],
        })
        po_no += 1

po = pd.DataFrame(rows)
m = len(po)
# Mixed date formats and blanks, on purpose
for col in ["order_date", "promised_date", "actual_delivery_date"]:
    po[col] = po[col].dt.strftime("%Y-%m-%d").astype(object)
alt = rng.choice(m, int(m * 0.04), replace=False)
po.loc[alt, "promised_date"] = pd.to_datetime(po.loc[alt, "promised_date"]).dt.strftime("%d/%m/%Y")
po.loc[rng.choice(m, int(m * 0.03), replace=False), "actual_delivery_date"] = np.nan
po = pd.concat([po, po.sample(int(m * 0.02), random_state=SEED)], ignore_index=True)  # duplicates

# Save
suppliers.drop(columns=["late_probability"]).to_csv(os.path.join(OUT_DIR, "suppliers.csv"), index=False)
prod.drop(columns=["total_qty"]).to_csv(os.path.join(OUT_DIR, "product_master.csv"), index=False)
inv.to_csv(os.path.join(OUT_DIR, "inventory_raw.csv"), index=False)
po.to_csv(os.path.join(OUT_DIR, "purchase_orders_raw.csv"), index=False)

print(f"As-of date (last sale in file): {as_of.date()}")
print(f"Products: {len(prod)} | Suppliers: {n_sup} | Inventory rows: {len(inv)} | PO rows: {len(po)}")
print(f"Files written to: {OUT_DIR}")
