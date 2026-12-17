import pandas as pd

# Builds the reorder plan: which products to order, how many, and from whom
# Needs openpyxl to write Excel files: pip install openpyxl

# Months of demand to order for
months_of_cover = 2

# Read the clean files
inv = pd.read_csv("data/clean/inventory_clean.csv")
products = pd.read_csv("data/clean/products.csv")
suppliers = pd.read_csv("data/clean/suppliers.csv")
po = pd.read_csv("data/clean/purchase_orders_clean.csv")

# Supplier on-time % (delivered orders only)
delivered = po[po["delivered"] == 1]
# is_late is 1 for late, 0 for on time, so 1 - average = share on time
supplier_on_time = (1 - delivered.groupby("supplier_id")["is_late"].mean()) * 100
supplier_on_time = supplier_on_time.round(1).reset_index()
supplier_on_time.columns = ["supplier_id", "on_time_pct"]

# Keep products below the reorder level
plan = inv[inv["stock_on_hand"] < inv["reorder_level"]].copy()
print("Products below reorder level:", len(plan))

# Add monthly demand, supplier name and on-time %
plan = plan.merge(products[["product_id", "avg_monthly_demand"]], on="product_id")
plan = plan.merge(suppliers[["supplier_id", "supplier_name"]], on="supplier_id")
plan = plan.merge(supplier_on_time, on="supplier_id", how="left")

# Days of stock left = stock / (monthly demand / 30)
plan["days_of_stock_left"] = (plan["stock_on_hand"] / (plan["avg_monthly_demand"] / 30)).round(1)

# Units to order = demand for months_of_cover minus current stock
plan["suggested_order_qty"] = plan["avg_monthly_demand"] * months_of_cover - plan["stock_on_hand"]
plan["suggested_order_qty"] = plan["suggested_order_qty"].clip(lower=0).round().astype(int)

# Cost of the order
plan["estimated_cost"] = (plan["suggested_order_qty"] * plan["unit_cost"]).round(0)

# Priority based on days of stock left
priority_list = []
for days in plan["days_of_stock_left"]:
    if days == 0:
        priority_list.append("URGENT - out of stock")
    elif days < 7:
        priority_list.append("High")
    elif days < 14:
        priority_list.append("Medium")
    else:
        priority_list.append("Normal")
plan["priority"] = priority_list

# Biggest orders first
plan = plan.sort_values("estimated_cost", ascending=False)

# Keep the columns we want
plan = plan[["product_id", "product_name", "supplier_name", "on_time_pct", "stock_on_hand",
             "reorder_level", "avg_monthly_demand", "days_of_stock_left", "unit_cost",
             "suggested_order_qty", "estimated_cost", "priority"]]

# Summary by supplier
by_supplier = plan.groupby("supplier_name")[["suggested_order_qty", "estimated_cost"]].sum()
by_supplier["products_to_reorder"] = plan.groupby("supplier_name")["product_id"].count()
by_supplier["on_time_pct"] = plan.groupby("supplier_name")["on_time_pct"].mean()
by_supplier["urgent_products"] = plan[plan["priority"] == "URGENT - out of stock"].groupby("supplier_name")["product_id"].count()
by_supplier["urgent_products"] = by_supplier["urgent_products"].fillna(0).astype(int)
by_supplier = by_supplier.sort_values("estimated_cost", ascending=False).reset_index()

# Print the main results
total_cost = plan["estimated_cost"].sum()
print(f"Total estimated cost for {months_of_cover} months of cover: ${total_cost:,.0f}")
print("Products out of stock:", len(plan[plan["days_of_stock_left"] == 0]))
print("Products with less than 7 days of stock:", len(plan[plan["days_of_stock_left"] < 7]))
biggest = plan.iloc[0]
print(f"Biggest order: {biggest['product_name']} from {biggest['supplier_name']}, "
      f"{biggest['suggested_order_qty']} units, ${biggest['estimated_cost']:,.0f}")

# Save to Excel with two sheets
with pd.ExcelWriter("reorder_plan.xlsx") as writer:
    plan.to_excel(writer, sheet_name="Reorder Plan", index=False)
    by_supplier.to_excel(writer, sheet_name="By Supplier", index=False)
print("Done. Saved reorder_plan.xlsx")
