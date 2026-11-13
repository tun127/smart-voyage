import os
import unittest
from datetime import date

from mcp_server import mcp_ticket_server, mcp_trip_server, mcp_weather_server
from utils.mcp_helpers import query_rows


@unittest.skipUnless(os.getenv("RUN_DB_E2E") == "1", "requires populated MySQL fixtures")
class TestWeatherMCPIntegration(unittest.TestCase):
    def test_query_weather_from_mysql(self):
        # 天气数据会更新，取库里北京最近一天的记录来测。
        days = query_rows(
            "SELECT MAX(fx_date) AS day FROM weather_data WHERE city = %s", ("北京",)
        )
        day = days[0]["day"]
        self.assertIsNotNone(day, "请先运行天气采集脚本，将北京天气写入 MySQL")

        result = mcp_weather_server.query_weather("北京", day, day)

        self.assertEqual(result["status"], "success", result)
        self.assertEqual(result["source"], "mysql")
        self.assertEqual(len(result["data"]), 1)
        self.assertEqual(result["data"][0]["city"], "北京")
        self.assertEqual(result["data"][0]["fx_date"], day)

    def test_query_weather_sql_no_data(self):
        day = date(2026, 11, 14)
        rows = mcp_weather_server.service.query_weather_sql("测试城市", day, day)
        self.assertEqual(rows, [])


@unittest.skipUnless(os.getenv("RUN_DB_E2E") == "1", "requires populated MySQL fixtures")
class TestTicketMCPIntegration(unittest.TestCase):
    def test_query_train_with_seat(self):
        day = "2026-11-14"
        result = mcp_ticket_server.query_train("北京", "成都", day, seat_type="二等座")

        self.assertEqual(result["status"], "success", result)
        self.assertTrue(result["data"])
        for row in result["data"]:
            self.assertEqual(row["departure_city"], "北京")
            self.assertEqual(row["arrival_city"], "成都")
            self.assertEqual(row["departure_time"][:10], day)
            self.assertEqual(row["seat_type"], "二等座")

    def test_query_flight(self):
        day = "2026-11-14"
        result = mcp_ticket_server.query_flight("北京", "成都", day, cabin_type="经济舱")

        self.assertEqual(result["status"], "success", result)
        self.assertTrue(result["data"])
        for row in result["data"]:
            self.assertEqual(row["departure_city"], "北京")
            self.assertEqual(row["arrival_city"], "成都")
            self.assertEqual(row["departure_time"][:10], day)
            self.assertEqual(row["cabin_type"], "经济舱")

    def test_query_concert(self):
        day = "2026-11-14"
        result = mcp_ticket_server.query_concert("成都", "华晨宇", day)

        self.assertEqual(result["status"], "success", result)
        self.assertTrue(result["data"])
        for row in result["data"]:
            self.assertEqual(row["city"], "成都")
            self.assertEqual(row["artist"], "华晨宇")
            self.assertEqual(row["start_time"][:10], day)


@unittest.skipUnless(os.getenv("RUN_DB_E2E") == "1", "requires populated MySQL fixtures")
class TestTripMCPIntegration(unittest.TestCase):
    def test_query_car_rental(self):
        day = "2026-11-14"
        result = mcp_trip_server.query_car_rental("成都", "成都", day, car_type="经济型")

        self.assertEqual(result["status"], "success", result)
        self.assertTrue(result["data"])
        for row in result["data"]:
            self.assertEqual(row["pickup_city"], "成都")
            self.assertEqual(row["return_city"], "成都")
            self.assertEqual(row["pickup_date"], day)
            self.assertEqual(row["car_type"], "经济型")

    def test_query_insurance_with_type(self):
        result = mcp_trip_server.query_insurance("综合型")

        self.assertEqual(result["status"], "success", result)
        self.assertTrue(result["data"])
        for row in result["data"]:
            self.assertEqual(row["insurance_type"], "综合型")
