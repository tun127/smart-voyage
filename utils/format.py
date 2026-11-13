"""把 MySQL 查询结果中的常见类型转为 JSON 可用的值。"""

from datetime import date, timedelta
from decimal import Decimal


def default_encoder(value):
    if isinstance(value, date):  # datetime 也是 date 的子类
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    return value
