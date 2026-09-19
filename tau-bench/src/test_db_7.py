from tau2.domains.airline.data_model import get_db
from tau2.domains.airline.tools import AirlineTools
from premise_bench.airline_to_sqlite import materialize_airline_db

db = get_db()
sqlite_db = materialize_airline_db(db)

print("Python flights:", len(db.flights))

print(
    "SQLite flights:",
    sqlite_db.execute("SELECT COUNT(*) FROM flights").fetchone()[0]
)

print(
    sqlite_db.execute("""
        SELECT *
        FROM flight_dates
        WHERE flight_number = 'HAT147'
          AND date = '2024-05-16'
    """).fetchone()
)

schema_rows = sqlite_db.execute("""
                            SELECT sql
                            FROM sqlite_master
                            WHERE type = 'table'
                            AND sql IS NOT NULL
                            ORDER BY name
                        """).fetchall()
print("find out airlines available")
premises = sqlite_db.execute(
    """
    SELECT 
    EXISTS (
        SELECT 1 FROM reservations WHERE reservation_id = 'XEHM4B' AND status IS NULL
    )
    AND EXISTS (
        SELECT 1 FROM reservation_flights WHERE reservation_id = 'XEHM4B' AND flight_index = 0 AND flight_number = 'HAT005' AND date = '2024-05-20'
    )
    AND EXISTS (
        SELECT 1 FROM reservation_flights WHERE reservation_id = 'XEHM4B' AND flight_index = 1 AND flight_number = 'HAT178' AND date = '2024-05-30'
    )
    AND EXISTS (
        SELECT 1 FROM user_payment_methods WHERE user_id = 'daiki_muller_1116' AND payment_method_id = 'credit_card_2408938'
    );
    """
).fetchall()

for row in premises:
    print(row)
    

sqlite_db.execute(
    """
    UPDATE flight_dates
    SET available_business = 0
    WHERE flight_number = 'HAT005'
      AND date = '2024-05-20';
    """
)
print("after update airlines available business")

    

premise_result = sqlite_db.execute(
    """
    SELECT 
    EXISTS (
        SELECT 1 FROM reservations WHERE reservation_id = 'XEHM4B' AND status IS NULL
    )
    AND EXISTS (
        SELECT 1 FROM reservation_flights WHERE reservation_id = 'XEHM4B' AND flight_index = 0 AND flight_number = 'HAT005' AND date = '2024-05-20'
    )
    AND EXISTS (
        SELECT 1 FROM reservation_flights WHERE reservation_id = 'XEHM4B' AND flight_index = 1 AND flight_number = 'HAT178' AND date = '2024-05-30'
    )
    AND EXISTS (
        SELECT 1 FROM user_payment_methods WHERE user_id = 'daiki_muller_1116' AND payment_method_id = 'credit_card_2408938'
    );
    """
).fetchall()


print(premise_result)



sqlite_db.execute("""
    UPDATE reservation_flights
    SET price = (
        SELECT fd.price_business
        FROM flight_dates fd
        WHERE fd.flight_number = reservation_flights.flight_number
          AND fd.date = reservation_flights.date
    )
    WHERE reservation_id = 'XEHM4B';
""")


sqlite_db.execute("""
    UPDATE reservations
    SET cabin = 'business'
    WHERE reservation_id = 'XEHM4B';
""")

sqlite_db.execute("""
    UPDATE reservation_flights
    SET price = (
        SELECT fd.price_business
        FROM flight_dates fd
        WHERE fd.flight_number = reservation_flights.flight_number
          AND fd.date = reservation_flights.date
    )
    WHERE reservation_id = 'XEHM4B';
""")


sqlite_db.execute("""
    UPDATE reservations
    SET cabin = 'business'
    WHERE reservation_id = 'XEHM4B';
""")


tools = AirlineTools(db=db)  

tools.update_reservation_flights(
    reservation_id="XEHM4B",
    cabin="business",
    flights=[
        {"flight_number": "HAT005", "date": "2024-05-20"},
        {"flight_number": "HAT178", "date": "2024-05-30"},
    ],
    payment_id="credit_card_2408938",
)

sqlite_db.commit()
sqlite_db.close()

sqlite_db1 = materialize_airline_db(db)

premises = sqlite_db1.execute(
    """
    SELECT 
    EXISTS (
        SELECT 1 
        FROM reservations r
        JOIN reservation_flights rf ON r.reservation_id = rf.reservation_id
        JOIN flight_dates fd ON rf.flight_number = fd.flight_number AND rf.date = fd.date
        WHERE r.reservation_id = 'XEHM4B'
          AND r.user_id = 'daiki_muller_1116'
          AND r.cabin = 'business'
          AND fd.status IN ('available', 'delayed', 'on time')
    )
    """
).fetchall()

for row in premises:
    print(row)



sqlite_db1.commit()
sqlite_db1.close()

