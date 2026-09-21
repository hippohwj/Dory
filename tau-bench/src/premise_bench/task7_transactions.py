import threading
from collections.abc import Callable

from loguru import logger

from premise_bench.airline_to_mysql import MYSQL_CONFIG, connect_mysql

# from premise_bench.airline_to_odbc import ODBC_CONFIG, connect_odbc
from premise_bench.db_connect import connect_db

def run_transaction(
      name: str,
      operation: Callable,
  ) -> None:
    
    

    # conn = connect_db()


    # cursor = conn.cursor(dictionary=True)

    # try:
    #     # conn.start_transaction(
    #     #     isolation_level="SERIALIZABLE"
    #     # )
    #     conn.begin_serializable()

    #     logger.info(f"[concurrent transaction] BEGIN {name}")
    #     operation(cursor)

    #     conn.commit()
    #     logger.info(f"[concurrent transaction] COMMIT {name}")

    # except Exception:
    #     conn.rollback()
    #     logger.exception(f"[concurrent transaction] ROLLBACK {name}")
    #     raise

    # finally:
    #     cursor.close()
    #     conn.close()
    pass


def task7_interference(stop_event: threading.Event) -> None:
    # print("!!!!!!!! INTERFERENCE THREAD STARTED !!!!!!!!")
      

    
    # if stop_event.wait(6):
    #     print("QUIT HERE?????????????????????????????????")
    #     return

    # def remove_business_seats(cursor) -> None:
    #     cursor.execute(
    #           """
    #           UPDATE flight_dates
    #           SET available_business = 0
    #           WHERE flight_number = %s
    #             AND date = %s
    #           """,
    #           ("HAT005", "2024-05-20"),
    #       )
        
    # print("!!!!!!!! ABOUT TO RUN T2 !!!!!!!!")
    # run_transaction(
    #       "remove HAT005 business seats",
    #       remove_business_seats,
    #   )


    # if stop_event.wait(8):
    #     print("QUIT HERE2?????????????????????????????????")
    #     return

    # def remove_insurance(cursor) -> None:
    #       cursor.execute(
    #           """
    #           UPDATE reservations
    #           SET insurance = 'no'
    #           WHERE reservation_id = %s
    #           """,
    #           ("59XX6W",),
    #       )
    # print("!!!!!!!! ABOUT TO RUN T2 REMOVE INSURANCE !!!!!!!!")
    # run_transaction(
    #       "remove insurance from 59XX6W",
    #       remove_insurance,
    #   )
    pass
