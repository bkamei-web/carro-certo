"""Load a partner feed into the market database.
Usage: python -m scripts.ingest listings path/to/file.csv
       python -m scripts.ingest transactions path/to/file.csv
       python -m scripts.ingest purge-synthetic   # run once real data is flowing"""
import sys
from app import db
from app.valuation import ingest

if __name__ == "__main__":
    db.init_db()
    kind = sys.argv[1]
    if kind == "purge-synthetic":
        with db.session() as con:
            a = con.execute("DELETE FROM listings WHERE synthetic=1").rowcount
            b = con.execute("DELETE FROM transactions WHERE synthetic=1").rowcount
        print({"listings_removed": a, "transactions_removed": b})
    else:
        rows = ingest.read_csv(open(sys.argv[2], encoding="utf-8-sig").read())
        print((ingest.ingest_listings if kind == "listings" else ingest.ingest_transactions)(rows))
