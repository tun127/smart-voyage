import unittest
from datetime import timedelta
from unittest.mock import patch

import requests
from mcp.shared.memory import create_connected_server_and_client_session

from mcp_server import mcp_ticket_server as ticket
from mcp_server import mcp_trip_server as trip
from mcp_server import mcp_weather_server as weather

DAY = "2026-11-14"


class TestWeatherFallback(unittest.TestCase):
    def test_invalid_request_does_not_query_either_backend(self):
        with patch.object(weather.service, "query_weather_sql") as sql, patch.object(weather, "query_api_weather") as api:
            for args in [(" ", DAY, DAY), ("北京", "2026-02-30", DAY), ("北京", DAY, "2026-11-13")]:
                with self.subTest(args=args):
                    self.assertEqual(weather.query_weather(*args)["status"], "error")
            sql.assert_not_called()
            api.assert_not_called()

    def test_mysql_hit_does_not_call_api(self):
        rows = [{"city": "北京", "fx_date": DAY}]
        with patch.object(weather.service, "query_weather_sql", return_value=rows), patch.object(weather, "query_api_weather") as api:
            result = weather.query_weather("北京", DAY, DAY)
        self.assertEqual(result, {"status": "success", "source": "mysql", "data": rows})
        api.assert_not_called()

    def test_mysql_miss_falls_back_and_filters_forecast_dates(self):
        forecast = {
            "updateTime": "2026-11-14T08:30:00+08:00",
            "daily": [
                {"fxDate": day, "tempMax": "19", "tempMin": "10"}
                for day in ("2026-11-13", DAY, "2026-11-15", "2026-11-16")
            ],
        }
        with patch.object(weather.service, "query_weather_sql", return_value=[]), patch.object(
            weather, "resolve_location", return_value="101010100",
        ) as resolve, patch.object(weather, "fetch_weather_data", return_value=forecast) as fetch:
            result = weather.query_weather(" 北京 ", DAY, "2026-11-15")
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["source"], "api")
        self.assertEqual([row["fx_date"] for row in result["data"]], [DAY, "2026-11-15"])
        self.assertEqual(result["data"][0]["temp_max"], 19)
        resolve.assert_called_once_with("北京")
        fetch.assert_called_once_with("101010100")

    def test_api_empty_and_api_failure_are_different(self):
        with patch.object(weather.service, "query_weather_sql", return_value=[]):
            with patch.object(weather, "query_api_weather", return_value=[]):
                self.assertEqual(weather.query_weather("北京", DAY, DAY)["status"], "no_data")
            with patch.object(weather, "query_api_weather", side_effect=requests.Timeout("internal details")):
                with self.assertLogs("SmartVoyage", level="WARNING"):
                    result = weather.query_weather("北京", DAY, DAY)
            self.assertEqual(result["status"], "error")
            self.assertNotIn("internal details", result["message"])
            self.assertNotIn("data", result)


class TestTicketAndTripInputs(unittest.TestCase):
    def test_invalid_dates_are_rejected_before_querying(self):
        with patch.object(ticket.service, "query_train") as train, patch.object(
            ticket, "query_rows",
        ) as ticket_sql, patch.object(trip, "query_rows") as trip_sql:
            for query, args in [
                (ticket.query_train, ("北京", "成都")), (ticket.query_flight, ("北京", "成都")),
                (ticket.query_concert, ("成都", "华晨宇")), (trip.query_car_rental, ("成都", "成都")),
            ]:
                with self.subTest(tool=query.__name__):
                    self.assertEqual(query(*args, "2026-02-30")["status"], "error")
            self.assertEqual(ticket.query_train(" ", "成都", DAY)["status"], "error")
            train.assert_not_called()
            ticket_sql.assert_not_called()
            trip_sql.assert_not_called()

    def test_orders_are_simulated_and_invalid_orders_are_rejected(self):
        for order, args, date_index, required_index in [
            (ticket.order_train, (DAY, "G89", "二等座", 1), 0, 1),
            (ticket.order_flight, (DAY, "CA1234", "经济舱", 1), 0, 1),
            (ticket.order_concert, (DAY, "华晨宇", "场馆", "看台", 1), 0, 1),
            (trip.order_car_rental, (DAY, "SUV", 1), 0, 1),
            (trip.order_tour_group, (DAY, "成都三日游", 1), 0, 1),
            (trip.order_insurance, ("综合型", DAY, 1), 1, 0),
        ]:
            with self.subTest(tool=order.__name__):
                result = order(*args)
                self.assertEqual(result["status"], "success")
                self.assertIs(result["simulated"], True)
                self.assertIn("未实际下单", result["message"])
            for index, bad_value in [(-1, 0), (-1, -1), (date_index, "2026-02-30"), (required_index, " ")]:
                with self.subTest(tool=order.__name__, invalid=bad_value):
                    invalid = list(args)
                    invalid[index] = bad_value
                    result = order(*invalid)
                    self.assertEqual(result["status"], "error")
                    self.assertFalse(result.get("simulated"))


class TestTourSearch(unittest.TestCase):
    def test_blank_query_does_not_connect(self):
        with patch.object(trip, "MilvusClient") as client:
            self.assertEqual(trip.query_tour_group(" ")["status"], "error")
        client.assert_not_called()

    def test_search_applies_city_filter_and_returns_similarity(self):
        with patch.object(trip, "MilvusClient") as factory, patch.object(
            trip, "get_embedding", return_value=[0.1, 0.2],
        ) as embedding:
            client = factory.return_value
            client.search.return_value = [[{
                "entity": {"tour_id": 1, "city": "成都", "tour_name": "成都三日游"},
                "distance": 0.87654,
            }]]
            result = trip.query_tour_group(" 亲子游 ", " 成都 ")
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["data"][0]["city"], "成都")
        self.assertEqual(result["data"][0]["similarity"], 0.8765)
        self.assertEqual(client.search.call_args.kwargs["filter_params"], {"city": "成都"})
        self.assertEqual(client.search.call_args.kwargs["data"], [[0.1, 0.2]])
        embedding.assert_called_once_with("亲子游")
        client.close.assert_called_once_with()

    def test_missing_collection_skips_embedding_and_closes_client(self):
        with patch.object(trip, "MilvusClient") as factory, patch.object(trip, "get_embedding") as embedding:
            client = factory.return_value
            client.has_collection.return_value = False
            self.assertEqual(trip.query_tour_group("亲子游")["status"], "no_data")
        embedding.assert_not_called()
        client.close.assert_called_once_with()

    def test_empty_results_return_no_data_and_close_client(self):
        for hits in ([], [[]]):
            with self.subTest(hits=hits), patch.object(trip, "MilvusClient") as factory, patch.object(
                trip, "get_embedding", return_value=[0.1, 0.2],
            ):
                client = factory.return_value
                client.search.return_value = hits
                self.assertEqual(trip.query_tour_group("亲子游")["status"], "no_data")
                client.close.assert_called_once_with()

    def test_embedding_failure_closes_client(self):
        with patch.object(trip, "MilvusClient") as factory, patch.object(
            trip, "get_embedding", side_effect=requests.Timeout,
        ), self.assertLogs("SmartVoyage", level="WARNING"):
            result = trip.query_tour_group("亲子游")
        self.assertEqual(result["status"], "error")
        factory.return_value.search.assert_not_called()
        factory.return_value.close.assert_called_once_with()


class TestMCPProtocol(unittest.IsolatedAsyncioTestCase):
    async def test_call_tool_distinguishes_protocol_and_business_errors(self):
        async with create_connected_server_and_client_session(
            ticket.mcp, read_timeout_seconds=timedelta(seconds=5),
        ) as session:
            tools = await session.list_tools()
            self.assertIn("query_train", {tool.name for tool in tools.tools})
            missing_arguments = await session.call_tool("query_train", {"departure_city": "北京"})
            self.assertTrue(missing_arguments.isError)
            invalid_date = await session.call_tool("query_train", {
                "departure_city": "北京", "arrival_city": "成都", "date": "2026-02-30",
            })
            self.assertFalse(invalid_date.isError)
            self.assertEqual(invalid_date.structuredContent["status"], "error")
