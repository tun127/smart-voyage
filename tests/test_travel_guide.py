import unittest
from unittest.mock import Mock, patch

import requests
from fastapi.testclient import TestClient
from api_server import create_app
from demo_mode import DemoChatService
from travel_guide import _cache, query_city_guide


class TestTravelGuide(unittest.TestCase):
    def setUp(self):
        _cache.clear()
        self.addCleanup(_cache.clear)

    def test_guide_endpoint_preserves_source_order_and_attribution(self):
        response = Mock()
        response.json.return_value = {"query": {"pages": [{
            "title": "武汉", "lastrevid": 123, "extract": (
                "城市简介。\n== 观光 ==\n湖北美术馆，接着看湖北省博物馆。\n== 住宿 ==\n住宿指南。"
            ),
        }]}}
        with patch("travel_guide.requests.get", return_value=response) as fetch:
            with TestClient(create_app(DemoChatService(), demo=True), base_url="http://127.0.0.1") as client:
                result = client.get("/api/guide", params={"city": "武汉"}).json()
                self.assertEqual(result["status"], "success")
                self.assertEqual([place["name"] for place in result["places"]], ["湖北美术馆", "湖北省博物馆"])
                self.assertEqual([section["title"] for section in result["sections"]], ["观光", "住宿"])
                self.assertTrue(result["revision"].endswith("oldid=123"))
                self.assertIn("by-sa/4.0", result["license"])
                self.assertEqual(query_city_guide(" 武汉 "), result)
                fetch.assert_called_once()

    def test_missing_and_network_failure_are_distinct(self):
        response = Mock()
        response.json.return_value = {"query": {"pages": [{"missing": True}]}}
        with patch("travel_guide.requests.get", return_value=response):
            self.assertEqual(query_city_guide("不存在的城市")["status"], "no_data")
        with patch("travel_guide.requests.get", side_effect=requests.Timeout()):
            self.assertEqual(query_city_guide("武汉")["status"], "error")
