import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from api_server import create_app
from chat_service import ChatService


class TestOnlinePlaces(unittest.TestCase):
    def test_chat_opt_in_geocodes_only_places_in_answer_then_reuses_cache(self):
        route = '{"requests":[{"intent":"city_guide","query":"查武汉古德寺"}],"message":""}'
        prose = "武汉可以参观古德寺和湖北省博物馆。"
        mapped = json.dumps({
            "places": [{"city": "武汉", "name": "古德寺"}, {"city": "武汉", "name": "晴川阁"}],
        }, ensure_ascii=False)
        model = AsyncMock()
        model.ainvoke.side_effect = [
            AIMessage(content=value) for value in [route, prose, route, prose, mapped, route, prose, mapped]
        ]
        service = ChatService(model=model)
        service._call_agent_intent = AsyncMock(return_value="公开攻略相关内容")

        requests = []
        def respond(request):
            requests.append(request)
            def feature(city, category, osm_id, lng):
                return {"properties": {
                    "name": "古德寺", "city": city, "osm_key": category, "osm_type": "W", "osm_id": osm_id,
                }, "geometry": {"coordinates": [lng, 30.6]}}
            return httpx.Response(200, json={"features": [
                feature("其他市", "amenity", 1, 100),
                feature("武汉市", "railway", 2, 110),
                feature("武汉市", "amenity", 3, 114.3),
            ]})

        client_factory = httpx.AsyncClient
        def fake_client(**kwargs):
            return client_factory(transport=httpx.MockTransport(respond), **kwargs)

        with patch("place_geocoder.httpx.AsyncClient", side_effect=fake_client):
            with TestClient(create_app(service), base_url="http://127.0.0.1") as web:
                payload = {"message": "武汉古德寺"}
                first = web.post("/api/chat", json=payload).json()
                self.assertEqual([pin["name"] for pin in first["places"]], ["湖北省博物馆"])
                self.assertEqual(requests, [])
                payload["online_places"] = True
                for _ in range(2):
                    result = web.post("/api/chat", json=payload).json()
                    self.assertEqual(result["message"], prose)
                    self.assertEqual([pin["name"] for pin in result["places"]], ["古德寺", "湖北省博物馆"])
                    self.assertEqual(result["places"][0]["lng"], 114.3)
                saved = web.get("/api/memory").json()["data"]["messages"][-1]
                self.assertEqual(saved["places"], result["places"])
                self.assertEqual(len(requests), 1)
                self.assertEqual(requests[0].url.params["q"], "古德寺, 武汉")
