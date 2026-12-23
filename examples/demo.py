"""Synthetic records only. Generates an ephemeral key; never prints tokens or raw data."""
import privyrex
import base64
import json
import os
import secrets
from pathlib import Path
import pandas as pd
from privyrex import PrivacyEngine

ROOT = Path(__file__).resolve().parent

def main():
    # Demo runs in its own process. The key is never persisted or printed.
    os.environ["PRIVYREX_DEMO_KEY_V1"] = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    customers = pd.DataFrame([
        {"customer_id":"synthetic-1", "full_name":"TEST PERSON A", "phone":"00000001234", "iin":"TEST-IIN-A", "age":37, "birth_date":"1989-03-15", "status":"active"},
        {"customer_id":"synthetic-2", "full_name":"TEST PERSON B", "phone":"00000005678", "iin":"TEST-IIN-B", "age":41, "birth_date":"1985-08-09", "status":"active"},
    ])
    orders = pd.DataFrame([
        {"customer_id":"synthetic-1", "order_id":"test-o1", "amount":1200},
        {"customer_id":"synthetic-1", "order_id":"test-o2", "amount":800},
        {"customer_id":"synthetic-2", "order_id":"test-o3", "amount":500},
    ])
    c = PrivacyEngine.from_yaml(ROOT / "customers.yaml").transform_pandas(customers)
    o = PrivacyEngine.from_yaml(ROOT / "orders.yaml").transform_pandas(orders)
    joined = o.data.merge(c.data, on="customer_id", validate="many_to_one")
    if len(joined) != 3 or joined["amount"].sum() != 2500 or not c.data["iin"].isna().all():
        raise RuntimeError("Synthetic privacy smoke test failed")
    print(f"Privyrex v{privyrex.__version__} | synthetic smoke test")
    print(json.dumps(c.audit.to_dict(), indent=2))
    print(json.dumps(o.audit.to_dict(), indent=2))
    print("JOIN: PASS (3 rows, sum=2500)")
    print("Suppression: PASS")
    print("Synthetic demo: PASS")

if __name__ == "__main__":
    main()
