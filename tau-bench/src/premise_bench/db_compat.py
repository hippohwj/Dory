class ODBCCursorCompat:
    """
    Make a pyodbc cursor look like the subset of mysql.connector cursor
    used by tau2 AirlineTools.

    This only adapts driver API differences:
      - %s parameter markers -> ?
      - dictionary=True rows -> dict

    It does NOT translate SQL dialects or transaction semantics.
    """

    def __init__(self, cursor, dictionary: bool = False):
        self._cursor = cursor
        self._dictionary = dictionary

    def execute(self, query, params=None):
        # Our workload uses %s only as parameter placeholders.
        query = query.replace("%s", "?")

        if params is None:
            self._cursor.execute(query)
        else:
            self._cursor.execute(query, params)

        return self

    def _convert_row(self, row):
        if row is None or not self._dictionary:
            return row

        columns = [desc[0] for desc in self._cursor.description]
        return dict(zip(columns, row))

    def fetchone(self):
        return self._convert_row(self._cursor.fetchone())

    def fetchall(self):
        return [
            self._convert_row(row)
            for row in self._cursor.fetchall()
        ]

    def close(self):
        self._cursor.close()


class ODBCConnectionCompat:
    """
    Thin compatibility wrapper around pyodbc.Connection.
    """

    def __init__(self, conn):
        self._conn = conn

    def cursor(self, dictionary: bool = False):
        return ODBCCursorCompat(
            self._conn.cursor(),
            dictionary=dictionary,
        )

    def commit(self):
        return self._conn.commit()

    def rollback(self):
        return self._conn.rollback()

    def close(self):
        return self._conn.close()
    
    def begin_serializable(self):
        print("BEGIN SERIALIZABLE TX POSTGRESQL")
        cursor = self._conn.cursor()
        try:
            cursor.execute(
                "BEGIN TRANSACTION ISOLATION LEVEL SERIALIZABLE"
            )
        finally:
            cursor.close()

class MySQLConnectionCompat:
    def __init__(self, conn):
        self._conn = conn

    def cursor(self, dictionary: bool = False):
        return self._conn.cursor(dictionary=dictionary)

    def begin_serializable(self):
        print("BEGIN SERIALIZABLE TX MYSQL")
        self._conn.start_transaction(
            isolation_level="SERIALIZABLE"
        )

    def commit(self):
        return self._conn.commit()

    def rollback(self):
        return self._conn.rollback()

    def close(self):
        return self._conn.close()