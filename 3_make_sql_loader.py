import pandas as pd
import os

# Creates load_data.sql. Run it in MySQL Workbench to create the 5 tables and load the data.

DB_NAME = "supply_chain"

# Folder MySQL allows for file loading (secure_file_priv). Leave empty to load from data/clean instead.
SERVER_FOLDER = "C:/ProgramData/MySQL/MySQL Server 8.0/Uploads/"

# table name: (csv file, date columns)
tables = {
    "sales": ("data/clean/sales_clean.csv", ["order_date", "shipping_date", "order_month"]),
    "inventory": ("data/clean/inventory_clean.csv", ["last_received_date"]),
    "purchase_orders": ("data/clean/purchase_orders_clean.csv",
                        ["order_date", "promised_date", "actual_delivery_date"]),
    "products": ("data/clean/products.csv", []),
    "suppliers": ("data/clean/suppliers.csv", []),
}

sql = []
sql.append(f"CREATE DATABASE IF NOT EXISTS {DB_NAME};")
sql.append(f"USE {DB_NAME};")
if SERVER_FOLDER == "":
    sql.append("SET GLOBAL local_infile = 1;")
sql.append("")

for table_name, (file_path, date_columns) in tables.items():
    df = pd.read_csv(file_path, parse_dates=date_columns)
    print("Reading", table_name, "-", len(df), "rows")

    # MySQL type of every column
    column_definitions = []
    for col in df.columns:
        if col in date_columns:
            col_type = "DATETIME"
        elif pd.api.types.is_bool_dtype(df[col]):
            col_type = "TINYINT"
        elif pd.api.types.is_integer_dtype(df[col]):
            col_type = "BIGINT"
        elif pd.api.types.is_float_dtype(df[col]):
            col_type = "DOUBLE"
        else:
            longest = df[col].dropna().astype(str).str.len().max()
            col_type = "VARCHAR(255)" if (pd.isna(longest) or longest <= 255) else "TEXT"
        column_definitions.append(f"    `{col}` {col_type}")

    # Check how lines end in this file (Windows uses \r\n)
    with open(file_path, "rb") as f:
        first_bytes = f.read(5000)
    line_ending = "\\r\\n" if b"\r\n" in first_bytes else "\\n"

    sql.append(f"DROP TABLE IF EXISTS `{table_name}`;")
    sql.append(f"CREATE TABLE `{table_name}` (")
    sql.append(",\n".join(column_definitions))
    sql.append(");")

    # Empty values in the CSV become NULL
    variables = ", ".join(f"@c{i}" for i in range(len(df.columns)))
    set_parts = ",\n    ".join(f"`{col}` = NULLIF(@c{i}, '')" for i, col in enumerate(df.columns))
    if SERVER_FOLDER != "":
        # The CSV files must be copied into SERVER_FOLDER
        full_path = SERVER_FOLDER.replace("\\", "/").rstrip("/") + "/" + os.path.basename(file_path)
        load_command = "LOAD DATA INFILE"
    else:
        full_path = os.path.abspath(file_path).replace("\\", "/")
        load_command = "LOAD DATA LOCAL INFILE"
    full_path = full_path.replace("'", "\\'")

    sql.append(f"{load_command} '{full_path}'")
    sql.append(f"INTO TABLE `{table_name}`")
    sql.append("CHARACTER SET utf8mb4")
    sql.append("FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '\"' ESCAPED BY ''")
    sql.append(f"LINES TERMINATED BY '{line_ending}'")
    sql.append("IGNORE 1 LINES")
    sql.append(f"({variables})")
    sql.append(f"SET {set_parts};")
    sql.append("")

# Index to speed up queries on the sales table
sql.append("CREATE INDEX idx_sales_product ON `sales`(`product_id`);")
sql.append("")

# Row counts to check the load
sql.append("SELECT 'sales' AS table_name, COUNT(*) AS row_count FROM sales")
sql.append("UNION ALL SELECT 'inventory', COUNT(*) FROM inventory")
sql.append("UNION ALL SELECT 'purchase_orders', COUNT(*) FROM purchase_orders")
sql.append("UNION ALL SELECT 'products', COUNT(*) FROM products")
sql.append("UNION ALL SELECT 'suppliers', COUNT(*) FROM suppliers;")

with open("load_data.sql", "w", encoding="utf-8") as f:
    f.write("\n".join(sql))

print("\nDone. Created load_data.sql in this folder.")
print("Next: open it in MySQL Workbench and run it (Ctrl+Shift+Enter).")
