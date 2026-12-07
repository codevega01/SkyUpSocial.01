import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

url = os.getenv("DATABASE_URL")
if not url:
    raise SystemExit("DATABASE_URL is not set in .env")

print("Connecting to:", make_url(url).render_as_string(hide_password=True))

engine = create_engine(url, pool_pre_ping=True)
with engine.connect() as conn:
    print("Database:", conn.execute(text("select current_database()")).scalar())
    print("User:    ", conn.execute(text("select current_user")).scalar())
    print("Version: ", conn.execute(text("select version()")).scalar())

print("Connection OK")
