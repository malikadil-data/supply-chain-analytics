import pandas as pd
import numpy as np
import os

# Cleans the DataCo sales file and the generated files, then saves them in data/clean

os.makedirs("data/clean", exist_ok=True)

# ---- Sales data ----

sales = pd.read_csv("DataCoSupplyChainDataset.csv", encoding="latin-1")
print("Sales rows at start:", len(sales))

# Clean column names
sales.columns = (sales.columns.str.strip().str.lower()
                 .str.replace(r"[^0-9a-z]+", "_", regex=True).str.strip("_"))

# Shorter names for a few columns
sales = sales.rename(columns={
    "days_for_shipping_real": "days_shipping_real",
    "days_for_shipment_scheduled": "days_shipment_scheduled",
    "order_date_dateorders": "order_date",
    "shipping_date_dateorders": "shipping_date",
    "product_card_id": "product_id"
})

# Drop personal data and columns we do not need
columns_to_drop = [
    "customer_email", "customer_password", "customer_fname", "customer_lname",
    "customer_street", "customer_zipcode",
    "product_image", "product_description", "product_status",
    "order_zipcode", "order_customer_id", "order_item_cardprod_id",
    "product_category_id", "latitude", "longitude"
]
sales = sales.drop(columns=columns_to_drop, errors="ignore")
print("Sales columns after dropping:", sales.shape[1])

# Convert dates from text to real dates
sales["order_date"] = pd.to_datetime(sales["order_date"], format="%m/%d/%Y %H:%M", errors="coerce")
sales["shipping_date"] = pd.to_datetime(sales["shipping_date"], format="%m/%d/%Y %H:%M", errors="coerce")
print("Missing order dates:", sales["order_date"].isna().sum())

# Remove extra spaces
text_columns = ["category_name", "department_name", "product_name", "market",
                "order_region", "order_country", "order_state", "order_city",
                "customer_segment", "shipping_mode", "delivery_status", "order_status"]
for col in text_columns:
    if col in sales.columns:
        sales[col] = sales[col].str.strip().str.replace(r"\s+", " ", regex=True)

# Remove duplicates
before = len(sales)
sales = sales.drop_duplicates()
sales = sales.drop_duplicates(subset="order_item_id")
print("Duplicates removed:", before - len(sales))

# Remove rows with missing values
before = len(sales)
sales = sales.dropna(subset=["product_id", "order_date", "order_item_quantity", "sales"])
print("Rows removed for missing values:", before - len(sales))

# Remove impossible values
before = len(sales)
sales = sales[sales["order_item_quantity"] > 0]
sales = sales[sales["sales"] >= 0]
sales = sales[~(sales["shipping_date"] < sales["order_date"])]  # shipped before ordered
print("Impossible rows removed:", before - len(sales))

# New columns
sales["order_month"] = sales["order_date"].dt.to_period("M").dt.to_timestamp()
sales["order_year"] = sales["order_date"].dt.year
sales["delay_days"] = sales["days_shipping_real"] - sales["days_shipment_scheduled"]
sales["late_flag"] = (sales["delay_days"] > 0).astype(int)  # 1 = late, 0 = on time

print("Sales rows at end:", len(sales))
print("Date range:", sales["order_date"].min(), "to", sales["order_date"].max())
print("Share of late orders:", round(sales["late_flag"].mean() * 100, 1), "%")

# The project's 'today' is the last sale date
as_of_date = sales["order_date"].max().normalize()
print("As-of date:", as_of_date)

# ---- Products and suppliers ----

products = pd.read_csv("data/raw/product_master.csv")
suppliers = pd.read_csv("data/raw/suppliers.csv")
products["product_name"] = products["product_name"].str.strip()
print("Products:", len(products), "| Suppliers:", len(suppliers))

# ---- Inventory ----

inv = pd.read_csv("data/raw/inventory_raw.csv")
print("Inventory rows at start:", len(inv))

# Remove duplicates
before = len(inv)
inv = inv.drop_duplicates()
inv = inv.drop_duplicates(subset="product_id")
print("Inventory duplicates removed:", before - len(inv))

# Use the clean product names from the products table
inv = inv.drop(columns=["product_name"])
inv = inv.merge(products[["product_id", "product_name", "category"]], on="product_id", how="left")

# Stock must be a number
inv["stock_on_hand"] = pd.to_numeric(inv["stock_on_hand"], errors="coerce")

# Negative stock is an entry error, set to 0
print("Negative stock rows:", (inv["stock_on_hand"] < 0).sum())
inv.loc[inv["stock_on_hand"] < 0, "stock_on_hand"] = 0

# Fill missing stock with the category median
# stock_imputed = 1 marks the filled values
inv["stock_imputed"] = inv["stock_on_hand"].isna().astype(int)
print("Missing stock rows:", inv["stock_imputed"].sum())
category_median = inv.groupby("category")["stock_on_hand"].transform("median")
inv["stock_on_hand"] = inv["stock_on_hand"].fillna(category_median)
inv["stock_on_hand"] = inv["stock_on_hand"].fillna(inv["stock_on_hand"].median())
inv["stock_on_hand"] = inv["stock_on_hand"].round().astype(int)

# Blank dates stay blank but are flagged
inv["last_received_date"] = pd.to_datetime(inv["last_received_date"], errors="coerce")
inv["received_date_unknown"] = inv["last_received_date"].isna().astype(int)
print("Blank received dates:", inv["received_date_unknown"].sum())

# New columns
inv["stock_value"] = (inv["stock_on_hand"] * inv["unit_cost"]).round(2)
inv["age_days"] = (as_of_date - inv["last_received_date"]).dt.days

# Keep only products and suppliers that exist in the master tables
inv = inv[inv["product_id"].isin(products["product_id"])]
inv = inv[inv["supplier_id"].isin(suppliers["supplier_id"])]
print("Inventory rows at end:", len(inv))

# ---- Purchase orders ----

po = pd.read_csv("data/raw/purchase_orders_raw.csv")
print("Purchase order rows at start:", len(po))

# Remove duplicates
before = len(po)
po = po.drop_duplicates()
po = po.drop_duplicates(subset="po_id")
print("PO duplicates removed:", before - len(po))

# Dates come in two formats (2017-03-05 and 05/03/2017), try both
for col in ["order_date", "promised_date", "actual_delivery_date"]:
    first_try = pd.to_datetime(po[col], format="%Y-%m-%d", errors="coerce")
    second_try = pd.to_datetime(po[col], format="%d/%m/%Y", errors="coerce")
    po[col] = first_try.fillna(second_try)

# Blank delivery date = not delivered yet
po["delivered"] = po["actual_delivery_date"].notna().astype(int)
print("Not delivered yet:", (po["delivered"] == 0).sum())

# New columns
po["delay_days"] = (po["actual_delivery_date"] - po["promised_date"]).dt.days
po["is_late"] = np.where(po["delivered"] == 1, (po["delay_days"] > 0).astype(int), np.nan)
po["po_value"] = (po["qty_ordered"] * po["unit_cost"]).round(2)

# Keep only products and suppliers that exist in the master tables
po = po[po["product_id"].isin(products["product_id"])]
po = po[po["supplier_id"].isin(suppliers["supplier_id"])]

print("Purchase order rows at end:", len(po))
print("Overall on-time rate:", round((1 - po["is_late"].mean()) * 100, 1), "%")

# ---- Save the clean files ----

sales.to_csv("data/clean/sales_clean.csv", index=False)
inv.to_csv("data/clean/inventory_clean.csv", index=False)
po.to_csv("data/clean/purchase_orders_clean.csv", index=False)
products.to_csv("data/clean/products.csv", index=False)
suppliers.to_csv("data/clean/suppliers.csv", index=False)
print("Done. 5 clean files saved in data/clean")
