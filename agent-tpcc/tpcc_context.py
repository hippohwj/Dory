
from dataclasses import dataclass
from typing import Any


@dataclass
class TPCCContext:
    conn: Any
    warehouse_id: int
    district_id: int
    customer_id: int


    order_created: bool = False
    new_order_result: Any = None
