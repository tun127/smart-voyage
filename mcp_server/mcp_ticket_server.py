"""火车票查询与模拟预订 MCP 服务。"""

from datetime import date as calendar_date, timedelta
import os
from pathlib import Path
import sys

from mcp.server.fastmcp import FastMCP
import requests
import pymysql
from pymysql.cursors import DictCursor

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import config
from logger import logger
from utils.format import default_encoder
from utils.mcp_helpers import query_result, query_rows, simulate_order

PORT = int(os.getenv("TICKET_MCP_PORT", "8001"))
mcp = FastMCP("TicketTools", host="127.0.0.1", port=PORT)


class TicketService:
    def query_train(self, departure_city, arrival_city, travel_date, seat_type):
        sql = """
            SELECT id, departure_city, arrival_city, departure_time, arrival_time,
                   train_number, seat_type, price, remaining_seats
            FROM train_tickets
            WHERE departure_city = %s AND arrival_city = %s
              AND departure_time >= %s AND departure_time < %s
        """
        params = [departure_city, arrival_city, travel_date, travel_date + timedelta(days=1)]
        if seat_type:
            sql += " AND seat_type = %s"
            params.append(seat_type)
        sql += " ORDER BY departure_time, train_number, seat_type"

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


def query_train_api(departure_city, arrival_city, travel_date, seat_type=None):
    """读取第三方余票；价格及未知余票数量不自行补齐。"""
    try:
        response = requests.get(
            "https://api.vsaa.cn/api/toolbox/train/train.php",
            params={"from": departure_city, "to": arrival_city,
                    "date": travel_date.isoformat(), "available": 1, "limit": 50},
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("code") != 1:
            return {"status": "error", "message": "第三方查票接口未能完成查询，请稍后重试。"}
        data = payload.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("trains"), list):
            return {"status": "error", "message": "第三方查票接口返回格式异常。"}
        rows = []
        for train in data["trains"]:
            for seat in train.get("seats", []):
                if seat_type and seat.get("name") != seat_type:
                    continue
                if not train.get("can_buy") or not seat.get("ok"):
                    continue
                left = seat.get("left")
                rows.append({
                    "train_number": train["code"], "departure_city": departure_city,
                    "arrival_city": arrival_city, "departure_station": train["from"],
                    "arrival_station": train["to"], "travel_date": travel_date.isoformat(),
                    "departure_time": train["start"], "arrival_time": train["arrive"],
                    "duration": train.get("duration"), "seat_type": seat["name"],
                    "remaining_seats": left if isinstance(left, int) and left >= 0 else None,
                    "availability": seat.get("value"), "price": None,
                })
        return {
            "status": "success" if rows else "no_data", "source": "train_api",
            "data": rows, "cached": data.get("cached", False), "stale": data.get("stale", False),
            "message": ("第三方余票参考：接口未提供票价；有票不代表具体数量，最终以购票平台为准。"
                        if rows else "第三方接口返回的车次中没有符合条件的可售座席。"),
        }
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError) as exc:
        logger.warning("第三方查票失败：%s", type(exc).__name__)
        return {"status": "error", "message": "第三方查票服务暂时不可用，请稍后重试。"}


service = TicketService()


@mcp.tool()
def query_train(
    departure_city: str, arrival_city: str, date: str, seat_type: str | None = None,
) -> dict[str, object]:
    """查询火车票，先查本地 MySQL，无记录或数据库不可用时查询第三方余票。date 为 YYYY-MM-DD；seat_type 可选。第三方未提供价格时不可编造；预订仅为模拟。"""
    departure_city, arrival_city = departure_city.strip(), arrival_city.strip()
    if not departure_city or not arrival_city:
        return {"status": "error", "message": "请填写出发城市和到达城市。"}
    try:
        travel_date = calendar_date.fromisoformat(date)
    except ValueError:
        return {"status": "error", "message": "出发日期请使用 YYYY-MM-DD 格式。"}
    seat_type = seat_type.strip() if seat_type else None
    try:
        rows = service.query_train(departure_city, arrival_city, travel_date, seat_type)
    except pymysql.MySQLError as exc:
        logger.warning("本地火车票查询失败，尝试第三方接口：%s", type(exc).__name__)
        rows = []
    if rows:
        return {"status": "success", "source": "mysql", "data": rows}
    return query_train_api(departure_city, arrival_city, travel_date, seat_type)



@mcp.tool()
def order_train(departure_date: str, train_number: str, seat_type: str, number: int) -> dict[str, object]:
    """模拟预订火车票，演示用；不会下单、扣库存或付款。"""
    try:
        travel_date = calendar_date.fromisoformat(departure_date)
    except ValueError:
        return {"status": "error", "message": "出发日期请使用 YYYY-MM-DD 格式。"}
    if number <= 0 or not train_number.strip() or not seat_type.strip():
        return {"status": "error", "message": "请填写车次和座席，且张数必须大于 0。"}
    return {
        "status": "success",
        "simulated": True,
        "message": f"模拟预订：{travel_date}，{train_number.strip()}，{seat_type.strip()}，{number} 张。未实际下单。",
    }


@mcp.tool()
def query_flight(
    departure_city: str, arrival_city: str, date: str, cabin_type: str | None = None,
) -> dict[str, object]:
    """按出发地、目的地、出发日期 YYYY-MM-DD 查机票；舱位可选。"""
    try:
        day = calendar_date.fromisoformat(date)
    except ValueError:
        return {"status": "error", "message": "出发日期请使用 YYYY-MM-DD 格式。"}
    sql = """
        SELECT id, departure_city, arrival_city, departure_time, arrival_time,
               flight_number, cabin_type, price, remaining_seats
        FROM flight_tickets
        WHERE departure_city = %s AND arrival_city = %s
          AND departure_time >= %s AND departure_time < %s
    """
    params = [departure_city.strip(), arrival_city.strip(), day, day + timedelta(days=1)]
    if cabin_type and cabin_type.strip():
        sql += " AND cabin_type = %s"
        params.append(cabin_type.strip())
    return query_result(query_rows(sql + " ORDER BY departure_time", params), "没有匹配的机票记录。")


@mcp.tool()
def query_concert(
    city: str, artist: str, date: str, ticket_type: str | None = None,
) -> dict[str, object]:
    """按举办城市、艺人、演出日期 YYYY-MM-DD 查演唱会门票；票种可选。"""
    try:
        day = calendar_date.fromisoformat(date)
    except ValueError:
        return {"status": "error", "message": "演出日期请使用 YYYY-MM-DD 格式。"}
    sql = """
        SELECT id, artist, city, venue, start_time, end_time, ticket_type, price, remaining_seats
        FROM concert_tickets
        WHERE city = %s AND artist = %s AND start_time >= %s AND start_time < %s
    """
    params = [city.strip(), artist.strip(), day, day + timedelta(days=1)]
    if ticket_type and ticket_type.strip():
        sql += " AND ticket_type = %s"
        params.append(ticket_type.strip())
    return query_result(query_rows(sql + " ORDER BY start_time", params), "没有匹配的演唱会门票。")


@mcp.tool()
def order_flight(departure_date: str, flight_number: str, cabin_type: str, number: int) -> dict[str, object]:
    """模拟预订机票；不会实际下单、扣库存或付款。"""
    return simulate_order(departure_date, number, "张", flight_number, cabin_type)


@mcp.tool()
def order_concert(start_date: str, artist: str, venue: str, ticket_type: str, number: int) -> dict[str, object]:
    """模拟预订演唱会票；不会实际下单、扣库存或付款。"""
    return simulate_order(start_date, number, "张", artist, venue, ticket_type)

if __name__ == "__main__":
    logger.info("票务 MCP 监听 http://127.0.0.1:%s/mcp", PORT)
    mcp.run(transport="streamable-http")
