import os

import mysql.connector


MYSQL_CONFIG = {
    "host": os.getenv(
        "TAU2_MYSQL_HOST",
        "localhost",
    ),
    "port": int(
        os.getenv("TAU2_MYSQL_PORT", "3306")
    ),
    "user": os.getenv(
        "TAU2_MYSQL_USER",
        "root",
    ),
    "password": os.getenv(
        "TAU2_MYSQL_PASSWORD",
        "xxxxx",
    ),
    "database": os.getenv(
        "TAU2_MYSQL_DATABASE",
        "tau2_airline",
    ),
}


def connect_mysql(
    database: str | None = None,
    *,
    autocommit: bool = False,
):
    config = dict(MYSQL_CONFIG)

    if database is None:
        config.pop("database", None)
    else:
        config["database"] = database

    conn = mysql.connector.connect(**config)
    cursor = conn.cursor()
    cursor.execute("SELECT CONNECTION_ID()")
    conn_id = cursor.fetchone()[0]
    cursor.close()
    # import traceback
    # traceback.print_stack(limit=8)
    print(f"[TRACE] NEW MYSQL CONNECTION conn={conn_id}")
    conn.autocommit = autocommit

    return conn
