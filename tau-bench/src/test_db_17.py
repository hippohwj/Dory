from tau2.domains.airline.data_model import get_db
from premise_bench.airline_to_sqlite import materialize_airline_db

db = get_db()
sqlite_db = materialize_airline_db(db)

print("Python flights:", len(db.flights))


rows = sqlite_db.execute(
    """
    SELECT 
    EXISTS (
        SELECT 1 
        FROM reservations r
        JOIN reservation_flights rf ON r.reservation_id = rf.reservation_id
        JOIN flight_dates fd ON rf.flight_number = fd.flight_number AND rf.date = fd.date
        WHERE r.reservation_id = 'FQ8APE' 
          AND r.user_id = 'omar_rossi_1241'
          AND r.cabin = 'basic_economy'
          AND fd.status = 'available'
    )
    AND EXISTS (
        SELECT 1 
        FROM users u 
        WHERE u.user_id = 'omar_rossi_1241' 
          AND u.membership = 'gold'
    )
    AND EXISTS (
        SELECT 1 
        FROM user_payment_methods upm 
        WHERE upm.user_id = 'omar_rossi_1241' 
          AND upm.payment_method_id = 'gift_card_8190333'
          AND upm.source = 'gift_card'
          AND upm.amount >= 209
    );
    """
).fetchall()

for row in rows:
    print(row)


print("BEFORE MUTATION===")
r = sqlite_db.execute("""
                      SELECT available_economy
                      FROM flight_dates 
                      WHERE flight_dates.date = '2024-05-25'
                      AND flight_number = 'HAT056'
                      
  """).fetchall()

print("avilable seat before mutation ", r)

m = sqlite_db.execute("""UPDATE flight_dates AS fd
                        SET available_economy = 0
                        FROM reservations AS r
                        JOIN reservation_flights AS rf
                        ON r.reservation_id = rf.reservation_id
                        WHERE fd.flight_number = rf.flight_number
                        AND fd.date = rf.date
                        AND r.user_id = 'omar_rossi_1241'
                        AND r.reservation_id = 'FQ8APE';
  """).fetchall()

r = sqlite_db.execute("""
                      SELECT available_economy
                      FROM flight_dates 
                      WHERE flight_dates.date = '2024-05-25'
                      AND flight_number = 'HAT056'
                      
  """).fetchall()

print("avilable seat after mutation ", r)

print("AFTER MUTATION===")
premise_result = sqlite_db.execute(
    """
    SELECT 
    EXISTS (
        SELECT 1 
        FROM reservations r
        JOIN reservation_flights rf ON r.reservation_id = rf.reservation_id
        JOIN flight_dates fd ON rf.flight_number = fd.flight_number AND rf.date = fd.date
        WHERE r.reservation_id = 'FQ8APE' 
          AND r.user_id = 'omar_rossi_1241'
          AND r.cabin = 'basic_economy'
          AND fd.status = 'available'
    )
    AND EXISTS (
        SELECT 1 
        FROM users u 
        WHERE u.user_id = 'omar_rossi_1241' 
          AND u.membership = 'gold'
    )
    AND EXISTS (
        SELECT 1 
        FROM user_payment_methods upm 
        WHERE upm.user_id = 'omar_rossi_1241' 
          AND upm.payment_method_id = 'gift_card_8190333'
          AND upm.source = 'gift_card'
          AND upm.amount >= 209
    );
    """
).fetchall()

for row in rows:
    print(row)
    

print(premise_result)
sqlite_db.close()