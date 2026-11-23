# Task 8 on OpenAI Agents SDK：设计

把 Task 8 并发基准（Task 8 Concurrency Benchmark: Design）搬到 OpenAI Agents SDK 上：工作负载和指标不变，Agent 用 SDK 写，Dory 经 `dory-openai-agents` 接入，模型用 fake LLM。

## 范围

- 不变：数据和夹具（模板库、fixture 版本 5、manifest、h 与 zipf 分配）、四个数据库工具的 SQL、每个请求的截止时间、业务检查和一致性检查、记录与汇总的格式、各个 stage。
- 变：一次请求不再是固定八步的函数（`task8_body`），而是一个 SDK Agent，由模型一步步决定调哪个工具；不用 DBOS。
- 方法还是四种：plain、long-ssi、dory、dory-facts。
- 数据库：PostgreSQL 和 SQL Server，由 `TASK8_DATABASE_URL` 决定。SQL Server 上的 long-ssi 就是 Long-2PL。

## 一次请求

Agent 有四个函数工具，输入是客户 ID 加请求原文。一次请求是 5 次模型调用和 4 次工具调用，没有冲突时约 5d（d 是一次模型调用的时间）：

| # | 步骤 | 类型 | 碰到的数据 |
| --- | --- | --- | --- |
| 1 | 模型：要客户资料（lookup_user） | 模型调用 | |
| 2 | `get_user_details` | 工具 | 客户自己的资料和支付方式 |
| 3 | 模型：选历史预订（pick_history） | 模型调用 | |
| 4 | `get_reservation_details` | 工具 | 客户自己的历史预订 |
| 5 | 模型：定搜索条件（search_params） | 模型调用 | |
| 6 | `search_direct_flight` | 工具 | 热点读：这个日期的座位 |
| 7 | 模型：确认订票（confirm_booking） | 模型调用 | |
| 8 | `book_reservation` | 工具 | 热点写：座位；客户的新预订和代金券 |
| 9 | 模型：答复客户（final_response） | 模型调用 | |

第 1 步是多出来的：DBOS 版由代码直接读客户资料，那里是 4 次模型调用。模型决定不订（比如没座位）时第 7 步直接答复，没有第 8、9 步；订票被工具拒绝时，工具把原因返回给模型，请求以 rejected 结束。

## 方法

```
步骤         模型  user  模型  history  模型  search  模型  book  模型   validate
plain              [提交]      [提交]         [提交]        [提交]
long-ssi           [======== 一个事务，一直开到最终答复，最后提交 ========]
dory               (回滚)      (回滚)         (回滚)        (回滚)        [重放并提交]
```

| 方法 | 怎么跑 | 数据库工具 | 冲突时 |
| --- | --- | --- | --- |
| plain | `Runner.run` | 每次调用一个 SERIALIZABLE 事务，执行完提交 | 只重试这一次工具调用 |
| long-ssi | 整次 `Runner.run` 包在一个 SERIALIZABLE 事务里 | 都用这个事务的会话 | 回滚，整次运行从头再来 |
| dory | `DoryRunner.run` | `@db_tool`，每次调用是一个 db step | validate 未命中，repair 只重跑受影响的 step |
| dory-facts | 同 dory，加 `RunConfig.call_model_input_filter` | 同 dory | 同 dory；搜索之后的两次模型调用只看到 `{flight_number, price, seats_for_2, seats_for_1}`，输入不变就复用 |

- 两个基线的重试等待与 DBOS 相同：1 ms 起，每次乘 1.5，最长 2 s，没有抖动。
- 每个请求一个截止时间。plain 和 long-ssi 在每次工具调用开头检查并设语句超时；Dory 的 `deadline_seconds` 就是它，其余限额同 DBOS 版（`max_attempts` 1000、`max_step_executions` 100000、`progress_stall_seconds` 等于截止时间）。
- dory-facts 的投影在工作流代码里做（模型输入过滤器），搜索工具的结果仍是完整的座位数，所以一致性检查照常能做。
- 基线的工具是 async 函数，直接在 worker 线程上执行 SQL；SDK 会把同步工具挪到别的线程，而请求的连接在 worker 线程上。Dory 的工具是同步函数（`db_tool` 的要求）。
- 订票被拒发生在任何写入之前，所以三种做法下都不留痕迹：基线里工具返回 `{"error": ...}`，Dory 里是 db step 的错误结果，再变成同样的文本交给模型。

## 模型

- 每个方法进程启动一个 `dory.FakeLLMServer`，经 OpenAI 的 chat completions 接口回答。
- 它只看请求里的对话：数工具结果的个数知道到了哪一步，用 `task8_common.scripted_answer` 算出答案，以工具调用的形式返回；最后一步返回答复文本。工具结果是 JSON 文本。
- 每次调用至少用时 d（`TASK8_REASONING_SECONDS`），不超过请求的截止时间。
- 模型调用在真正发出请求的地方计数和记时，所以 Dory 复用的调用不算。记录里的 `reasoning` 有五个阶段：`lookup_user` 加原来的四个。
- 每个 worker 线程有自己的事件循环和模型客户端；客户端在放行 worker 之前建好。
- 连接错误、429、5xx 按 DBOS 版的规则重试：最多 `TASK8_LLM_MAX_RETRIES` 次，间隔 1、2、4… 秒，不超过请求的截止时间；一次调用不管重试几次只计一次。
- `TASK8_LLM=real` 时换成真实模型（同样的 Agent 和工具），以后再用。

## 代码

都是新文件，现有的 Task 8 文件不改：

| 文件 | 内容 |
| --- | --- |
| `src/premise_bench/task8_agents.py` | Agent 和四个工具（SQL 用 `task8_common.TOOLS`）、fake LLM 的回答、四种方法、一次运行的生命周期（重置业务库、连接池、fake server、`run_workers`、Dory 事件计数）、命令行（`--variant plain\|long-ssi\|dory\|dory-facts`） |
| `src/premise_bench/task8_agents_compare.py` | `task8_compare` 的矩阵、stage 和汇总，方法换成上面四个；输出目录的文件同前，默认 `--llm fake`，默认目录 `results/task8-agents-<时间>` |
| `tests/test_task8_agents.py` | 下面的测试 |

复用不改：`task8_common`（夹具、manifest、工具 SQL、`run_workers`、两项检查、记录和追踪）、`task8_compare`、`task8_mssql`。

```bash
# 在 tau-bench/ 下
PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-dbos:../dory-core \
    python -m premise_bench.task8_agents_compare run --llm fake \
    --workers 4 --policies hotspot:1 --reasoning-seconds 0.2 --requests-per-worker 2
```

记录里没有 DBOS 的工作流状态：Dory 方法取 `dory_meta.workflow_status`，两个基线取本进程里每个请求的结束状态。

## 测试

`tests/test_task8_agents.py`，用 fake LLM，四种方法都在测试进程里跑（没有 DBOS，一个进程能跑多种方法）。PostgreSQL 用 `TAU2_POSTGRES_*`，设了 `TASK8_DATABASE_URL` 就在 SQL Server 上跑；库名 `tau2_task8_agents_test`。

1. 单个 worker：每个请求 5 次模型调用、4 次工具调用，订票的每项效果通过业务检查和一致性检查。
2. 四种方法各跑 4 个 worker × 2 个请求、私有库存：结束时业务表相同。
3. 注入冲突（某请求搜索之后，另一个订票在同一航班日期提交）：plain 不重跑模型调用；long-ssi 重跑订票前的 4 次；dory 保留搜索前的 3 次，重跑后面 2 次；dory-facts 一次也不重跑。
4. 容量：3 个座位、4 个双人请求，恰好一个订上，其余被拒。
5. 4 个 worker × 2 个请求、h = 1：运行有效，long-ssi、dory、dory-facts 通过一致性检查。
6. 截止时间到了，请求干净地以 timed_out 结束，不留下事务。
7. runner：`task8_agents_compare` 跑一个小矩阵，每个方法一个进程，四次运行都有效。
8. 模型有一次返回 503：这次调用一秒后重试，只计一次，请求照常订上。
9. 48 个 worker 同时发出第一次模型调用：全部成功，没有重试。

SQL Server 上有两处不同：long-ssi 持着读锁，注入的订票提交不了，所以第 3 项不测 long-ssi；Dory 的某次运行可能在订票处因锁等待超时提前结束，最后一次模型调用就比确认订票少。
