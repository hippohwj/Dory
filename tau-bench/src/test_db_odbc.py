from premise_bench.airline_to_odbc import materialize_airline_db

from tau2.domains.airline.data_model import FlightDB
from tau2.domains.airline.utils import AIRLINE_DB_PATH


db = FlightDB.load(AIRLINE_DB_PATH)

conn = materialize_airline_db(db)
cursor = conn.cursor()

cursor.execute("SELECT COUNT(*) FROM users")
print("users:", cursor.fetchone()[0])

cursor.execute("SELECT COUNT(*) FROM flights")
print("flights:", cursor.fetchone()[0])

cursor.execute("SELECT COUNT(*) FROM reservations")
print("reservations:", cursor.fetchone()[0])

cursor.close()
conn.close()