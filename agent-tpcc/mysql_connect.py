import os
import mysql.connector


MYSQL_CONFIG = {
    "host": os.getenv("TPCC_MYSQL_HOST", "localhost"),
    "port": int(os.getenv("TPCC_MYSQL_PORT", "3306")),
    "user": os.getenv("TPCC_MYSQL_USER", "root"),
    "password": os.getenv("TPCC_MYSQL_PASSWORD", "hh20080101"),
    "database": os.getenv("TPCC_MYSQL_DATABASE", "tpcc"),
}


def connect_mysql(
    database: str | None = None,
    *,
    autocommit: bool = False,
):
    config = dict(MYSQL_CONFIG)

    if database is None:
        database = config["database"]
    else:
        config["database"] = database

    conn = mysql.connector.connect(**config)
    conn.autocommit = autocommit

    return conn