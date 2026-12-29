import os
from dotenv import load_dotenv
from sqlalchemy import event, Engine, text
from dory import Dory, sql_session

load_dotenv(".env")

url = os.environ["NEON_DATABASE_URL"].replace(
    "postgresql://", "postgresql+psycopg://", 1
)

d = Dory(
    url,
    neon_project_id=os.environ["NEON_PROJECT_ID"],
    early_validation="off",
)

hosts = []
calls = []


# 检查 SQL 实际在哪个数据库上执行
@event.listens_for(Engine, "before_cursor_execute")
def trace(conn, cursor, sql, params, context, many):
    if sql == "SELECT 42":
        host = conn.engine.url.host
        hosts.append(host)

        if host == d.engine.url.host:
            print("SQL on main")
        else:
            print("SQL on branch")


# 模拟一次 LLM 调用
def fake_llm(n):
    print("LLM called")
    calls.append(n)
    return n + 1


# 最简单的 Dory workflow
def workflow(_):
    n = d.data_call(
        {},
        lambda: sql_session().scalar(text("SELECT 42")),
    )

    return d.reason_call(
        {"n": n},
        lambda: fake_llm(n),
    )


try:
    result = d.run(None, workflow)

    print("Result:", result)
    print("SQL calls:", len(hosts))
    print("LLM calls:", len(calls))

    assert result == 43
    assert calls == [42]
    assert len(hosts) == 2
    assert hosts[0] != hosts[1]
    assert hosts[1] == d.engine.url.host

    print("PASS!")

finally:
    d.close()
