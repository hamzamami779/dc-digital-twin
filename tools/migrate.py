"""Apply every SQL file in db/migrations/ (in name order) to the running database."""
import glob, os, psycopg
DSN = os.environ.get("DCTWIN_DSN", "postgresql://dctwin:dctwin_local@localhost:5432/dctwin")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with psycopg.connect(DSN, autocommit=True) as conn:
    for path in sorted(glob.glob(os.path.join(ROOT, "db", "migrations", "*.sql"))):
        conn.execute(open(path, encoding="utf-8").read())
        print(f"[ok] applied {os.path.basename(path)}")
