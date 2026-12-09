"""Upgrade script to add auto-capture columns to the customers table."""
from database import engine, init_db

if __name__ == "__main__":
    init_db(reseed=False)
    print("Customers auto-capture schema upgrade complete.")
