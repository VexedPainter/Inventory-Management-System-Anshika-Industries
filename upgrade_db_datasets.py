"""Upgrade script to add the datasets registry table and seed the initial active dataset record."""
import json
import datetime
from database import engine, Base, SessionLocal, Dataset, Inventory, Vendor, Customer, StockMovement, Procurement

def upgrade():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(Dataset).count() == 0:
            counts = {
                "items": db.query(Inventory).filter(Inventory.is_active == True).count(),
                "suppliers": db.query(Vendor).count(),
                "customers": db.query(Customer).count(),
                "movements": db.query(StockMovement).count(),
                "purchase_orders": db.query(Procurement).count(),
            }
            db.add(Dataset(
                name="Anishka Demo Welding Catalog",
                uploaded_by="system",
                uploaded_at=datetime.datetime.now().isoformat(timespec="seconds"),
                source_files=json.dumps(["seed_data.py"]),
                row_counts_json=json.dumps(counts),
                quality_score=100.0,
                mode="SEED",
                status="ACTIVE",
                mapping_json=json.dumps({}),
                is_synthetic=True,
            ))
            db.commit()
        print("datasets table verified.")
    finally:
        db.close()

if __name__ == "__main__":
    upgrade()
