"""从和风天气拉取每日预报，按城市和日期写入 MySQL。"""

import argparse
from datetime import datetime, timedelta
import os
from pathlib import Path
import sys
import time

import pymysql
import pytz
import requests
import schedule

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import config
from logger import logger

TIMEZONE = pytz.timezone("Asia/Shanghai")
CITY_CODES = {
    "北京": "101010100",
    "上海": "101020100",
    "杭州": "101210101",
    "南京": "101190101",
    "武汉": "101200101",
}

# 左边是 MySQL 列名，右边是和风天气 JSON 的字段名。
DAILY_FIELDS = {
    "fx_date": "fxDate",
    "sunrise": "sunrise", "sunset": "sunset",
    "moonrise": "moonrise", "moonset": "moonset",
    "moon_phase": "moonPhase", "moon_phase_icon": "moonPhaseIcon",
    "temp_max": "tempMax", "temp_min": "tempMin",
    "icon_day": "iconDay", "text_day": "textDay",
    "icon_night": "iconNight", "text_night": "textNight",
    "wind360_day": "wind360Day", "wind_dir_day": "windDirDay",
    "wind_scale_day": "windScaleDay", "wind_speed_day": "windSpeedDay",
    "wind360_night": "wind360Night", "wind_dir_night": "windDirNight",
    "wind_scale_night": "windScaleNight", "wind_speed_night": "windSpeedNight",
    "precip": "precip", "uv_index": "uvIndex", "humidity": "humidity",
    "pressure": "pressure", "vis": "vis", "cloud": "cloud",
}


def connect_db():
    return pymysql.connect(
        host=config.host, port=config.port, user=config.user,
        password=config.password, database=config.database, charset="utf8mb4",
    )


def fetch_weather_data(location):
    host = os.getenv("QWEATHER_HOST", "").strip().removeprefix("https://").rstrip("/")
    key = os.getenv("QWEATHER_API_KEY", "").strip()
    days = os.getenv("QWEATHER_DAYS", "7d")
    if not host or not key:
        raise ValueError("请在项目 .env 填写 QWEATHER_HOST 和 QWEATHER_API_KEY")

    response = requests.get(
        f"https://{host}/v7/weather/{days}",
        params={"location": location, "lang": "zh"},
        headers={"X-QW-Api-Key": key},
        timeout=10,
    )
    response.raise_for_status()
    # requests 已自动解压 gzip；这里直接解析 JSON。
    data = response.json()
    if str(data.get("code")) != "200" or not data.get("daily"):
        raise ValueError(f"和风天气返回状态 {data.get('code')}，未取得每日预报")
    return data


def get_latest_update_time(cursor, city):
    cursor.execute("SELECT MAX(update_time) FROM weather_data WHERE city = %s", (city,))
    return cursor.fetchone()[0]


def should_update_data(latest_time, force_update=False):
    now = datetime.now(TIMEZONE).replace(tzinfo=None)
    return force_update or latest_time is None or now - latest_time >= timedelta(hours=6)


def store_weather_data(cursor, city, data):
    # MySQL DATETIME 不带时区，先转换为北京时间再存入。
    updated = datetime.fromisoformat(data["updateTime"]).astimezone(TIMEZONE).replace(tzinfo=None)
    columns = ("city", *DAILY_FIELDS, "update_time")
    placeholders = ", ".join(["%s"] * len(columns))
    updates = ", ".join(f"{column} = VALUES({column})" for column in columns[2:])
    sql = f"""
        INSERT INTO weather_data ({', '.join(columns)})
        VALUES ({placeholders})
        ON DUPLICATE KEY UPDATE {updates}
    """
    # 空的月出、月落时间用 None 对应 MySQL NULL。
    rows = [
        (city, *(None if day.get(field) == "" else day.get(field)
                 for field in DAILY_FIELDS.values()), updated)
        for day in data["daily"]
    ]
    cursor.executemany(sql, rows)
    return len(rows)


def update_weather(force_update=False, city=None):
    cities = (city,) if city else CITY_CODES
    with connect_db() as conn, conn.cursor() as cursor:
        for name in cities:
            latest = get_latest_update_time(cursor, name)
            if not should_update_data(latest, force_update):
                logger.info("%s 预报未满 6 小时，跳过", name)
                continue
            data = fetch_weather_data(CITY_CODES[name])
            count = store_weather_data(cursor, name, data)
            conn.commit()
            logger.info("%s 已写入 %s 天预报", name, count)


def setup_scheduler(force_update=False, city=None):
    schedule.every().day.at("01:00", "Asia/Shanghai").do(
        update_weather, force_update=force_update, city=city,
    )
    logger.info("已安排每天北京时间 01:00 更新天气")
    while True:
        schedule.run_pending()
        time.sleep(60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--city", choices=CITY_CODES, help="只采集一个城市")
    parser.add_argument("--force", action="store_true", help="忽略 24 小时检查")
    parser.add_argument("--schedule", action="store_true", help="持续运行，每天定时采集")
    args = parser.parse_args()
    if args.schedule:
        setup_scheduler(force_update=args.force, city=args.city)
    else:
        update_weather(force_update=args.force, city=args.city)
