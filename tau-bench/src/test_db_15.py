from tau2.domains.airline.data_model import get_db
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
rows = sqlite_db.execute(
    """
    SELECT
        f.flight_number,
        f1.flight_number,
        f.origin,
        f.destination,
        fd.price_economy,
        fd1.price_economy
    FROM flights f
    JOIN flight_dates fd
      ON f.flight_number = fd.flight_number
    JOIN flights f1
    ON f1.origin = f.destination
        AND f1.destination = 'PHL'
    JOIN flight_dates fd1
        ON  fd1.flight_number = f1.flight_number
    WHERE fd.date = '2024-05-24'
      AND fd.status = 'available'
      AND fd.available_economy > 0
      AND f.origin = 'ATL' 
      AND fd1.date = '2024-05-24'
      AND fd1.available_economy > 0
    ;
    """
).fetchall()

for row in rows:
    print(row)
    

sqlite_db.execute(
    """
    UPDATE flight_dates
    SET price_economy = 10
    WHERE flight_number = 'HAT139'
      AND date = '2024-05-24';
    """
)
print("after update airlines price")
ows = sqlite_db.execute(
    """
    SELECT
        f.flight_number,
        f1.flight_number,
        f.origin,
        f.destination,
        fd.price_economy,
        fd1.price_economy
    FROM flights f
    JOIN flight_dates fd
      ON f.flight_number = fd.flight_number
    JOIN flights f1
    ON f1.origin = f.destination
        AND f1.destination = 'PHL'
    JOIN flight_dates fd1
        ON  fd1.flight_number = f1.flight_number
    WHERE fd.date = '2024-05-24'
      AND fd.status = 'available'
      AND fd.available_economy > 0
      AND f.origin = 'ATL' 
      AND fd1.date = '2024-05-24'
      AND fd1.available_economy > 0
    ;
    """
).fetchall()

for row in ows:
    print(row)
    

premise_result = sqlite_db.execute("""
                  SELECT 
    EXISTS (
        SELECT 1 
        FROM reservations r
        WHERE r.reservation_id = 'M05KNL'
          AND r.user_id = 'aarav_garcia_1177'
    )
    AND EXISTS (
        SELECT 1 
        FROM user_payment_methods upm
        WHERE upm.user_id = 'aarav_garcia_1177'
          AND upm.payment_method_id = 'gift_card_8887175'
    )
    AND EXISTS (
        SELECT 1 
        FROM flight_dates fd
        WHERE fd.flight_number = 'HAT110' 
          AND fd.date = '2024-05-24'
          AND fd.status = 'available'
          AND fd.available_economy >= 1
    )
    AND EXISTS (
        SELECT 1 
        FROM flight_dates fd
        WHERE fd.flight_number = 'HAT172' 
          AND fd.date = '2024-05-24'
          AND fd.status = 'available'
          AND fd.available_economy >= 1
    )""").fetchall()
schema = "\n\n".join(row[0] for row in schema_rows)
# print("schema ", schema)
print(premise_result)
sqlite_db.close()




# from openai import OpenAI

# client = OpenAI(
#     api_key="7hI7CFUJDCXauVW5eAjVu7Ix1P8Uc8d8PPqvlFC5hv58qeVsp9Q3JQQJ99CEAC4f1cMXJ3w3AAABACOGI0w6",
#     base_url="https://aodmodel.openai.azure.com/openai/v1/"
# )

# response = client.chat.completions.create(
#     model="gpt-4o-mini",
#     messages=[
#         {
#             "role": "user",
#             "content": "Hello! Explain OCC in one sentence."
#         }
#     ]
# )

# print(response.choices[0].message.content)

# from litellm import completion

# response = completion(
#     model="azure/gpt-4o-mini",   # 这里通常写 azure/<deployment-name>
#     messages=[
#         {"role": "user", "content": "Hello! Explain OCC for database in one sentence."}
#     ],
# )

# print(response.choices[0].message.content)