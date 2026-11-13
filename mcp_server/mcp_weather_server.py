"""优先查询 MySQL，未查到预报时使用和风天气。"""

from datetime import date, datetime
import os
from pathlib import Path
import sys

from mcp.server.fastmcp import FastMCP
import pymysql
from pymysql.cursors import DictCursor
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import config
from logger import logger
from scripts.spider_weather import CITY_CODES, TIMEZONE, fetch_weather_data
from utils.format import default_encoder

PORT = int(os.getenv("WEATHER_MCP_PORT", "8012"))
mcp = FastMCP("WeatherTools", host="127.0.0.1", port=PORT)


class WeatherService:
    def query_weather_sql(self, city: str, start_date: date, end_date: date) -> list[dict]:
        sql = """
            SELECT city, fx_date, temp_max, temp_min, text_day, text_night,
                   humidity, wind_dir_day, wind_scale_day, precip, update_time
            FROM weather_data
            WHERE city = %s AND fx_date BETWEEN %s AND %s
            ORDER BY fx_date
        """
        with pymysql.connect(
            host=config.host, port=config.port, user=config.user,
            password=config.password, database=config.database,
            charset="utf8mb4", cursorclass=DictCursor, connect_timeout=5,
        ) as conn, conn.cursor() as cursor:
            cursor.execute(sql, (city, start_date, end_date))
            return [
                {key: default_encoder(value) for key, value in row.items()}
                for row in cursor.fetchall()
            ]


def resolve_location(city: str) -> str | None:
    # 已知城市直接复用采集脚本的编码，其余城市通过 GeoAPI 查找。
    if city in CITY_CODES:
        return CITY_CODES[city]
    host = os.getenv("QWEATHER_HOST", "").strip().removeprefix("https://").rstrip("/")
    key = os.getenv("QWEATHER_API_KEY", "").strip()
    if not host or not key:
        raise ValueError("缺少和风天气配置")
    response = requests.get(
        f"https://{host}/geo/v2/city/lookup",
        params={"location": city, "number": 1, "lang": "zh"},
        headers={"X-QW-Api-Key": key},
        timeout=10,
    )
    if response.status_code == 404:
        return None
    response.raise_for_status()
    data = response.json()
    if str(data.get("code")) == "404":
        return None
    if str(data.get("code")) != "200":
        raise ValueError("城市查询失败")
    locations = data.get("location", [])
    return locations[0]["id"] if locations else None


def query_api_weather(city: str, start: date, end: date) -> list[dict]:
    location = resolve_location(city)
    if not location:
        return []
    data = fetch_weather_data(location)
    updated = datetime.fromisoformat(data["updateTime"]).astimezone(TIMEZONE).replace(tzinfo=None)
    rows = []
    for day in data["daily"]:
        forecast_date = date.fromisoformat(day["fxDate"])
        if start <= forecast_date <= end:
            rows.append({
                "city": city,
                "fx_date": day["fxDate"],
                "temp_max": int(day["tempMax"]),
                "temp_min": int(day["tempMin"]),
                "text_day": day.get("textDay"),
                "text_night": day.get("textNight"),
                "humidity": int(day["humidity"]) if day.get("humidity") else None,
                "wind_dir_day": day.get("windDirDay"),
                "wind_scale_day": day.get("windScaleDay"),
                "precip": float(day["precip"]) if day.get("precip") else None,
                "update_time": default_encoder(updated),
            })
    return rows


service = WeatherService()


@mcp.tool()
def query_weather(city: str, start_date: str, end_date: str) -> dict[str, object]:
    """查询城市天气预报，优先用数据库，无记录时查和风天气。城市如北京，日期格式 YYYY-MM-DD，包含起止两天。"""
    city = city.strip()
    try:
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)
    except ValueError:
        return {"status": "error", "message": "日期请使用 YYYY-MM-DD 格式。"}
    if not city or start > end:
        return {"status": "error", "message": "请填写城市，且开始日期不能晚于结束日期。"}

    rows = service.query_weather_sql(city, start, end)
    if rows:
        return {"status": "success", "source": "mysql", "data": rows}

    try:
        rows = query_api_weather(city, start, end)
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        logger.warning("和风天气查询失败：%s", type(exc).__name__)
        return {"status": "error", "message": "数据库无记录，且和风天气请求失败，请检查天气 API 配置。"}
    if not rows:
        return {"status": "no_data", "message": "该城市在指定日期内没有可用预报。"}
    return {"status": "success", "source": "api", "data": rows}


if __name__ == "__main__":
    logger.info("天气 MCP 监听 http://127.0.0.1:%s/mcp", PORT)
    mcp.run(transport="streamable-http")
