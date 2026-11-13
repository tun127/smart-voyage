"""票务与行程工具共用的查询和模拟预订。"""

from datetime import date

import pymysql
from pymysql.cursors import DictCursor

from config import config
from utils.format import default_encoder


def query_rows(sql, params=()):
    with pymysql.connect(
        host=config.host, port=config.port, user=config.user,
        password=config.password, database=config.database,
        charset="utf8mb4", cursorclass=DictCursor, connect_timeout=5,
    ) as conn, conn.cursor() as cursor:
        cursor.execute(sql, params)
        return [
            {key: default_encoder(value) for key, value in row.items()}
            for row in cursor.fetchall()
        ]


def query_result(rows, message):
    if not rows:
        return {"status": "no_data", "message": message}
    return {"status": "success", "data": rows}


def simulate_order(order_date, number, unit, *details):
    try:
        day = date.fromisoformat(order_date)
    except ValueError:
        return {"status": "error", "message": "日期请使用 YYYY-MM-DD 格式。"}
    if number <= 0 or any(not value.strip() for value in details):
        return {"status": "error", "message": "请填写预订信息，数量必须大于 0。"}
    description = "，".join(value.strip() for value in details)
    return {
        "status": "success",
        "simulated": True,
        "message": f"模拟预订：{day}，{description}，{number}{unit}。未实际下单。",
    }
