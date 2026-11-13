"""给攻略里的景点查真实坐标，坐标使用 WGS84。"""
import asyncio
import os
from time import monotonic

import httpx

from place_catalog import PLACES, find_places

PHOTON_URL = "https://photon.komoot.io/api/"
WIKI_URL = "https://zh.wikipedia.org/w/api.php"
CACHE_SECONDS = 7 * 24 * 60 * 60


def city_key(value: str) -> str:
    return value.strip().casefold().removesuffix("市")


def coordinates(lat, lng):
    if isinstance(lat, (int, float)) and isinstance(lng, (int, float)):
        if -90 <= lat <= 90 and -180 <= lng <= 180:
            return {"lat": lat, "lng": lng}
    return None


class PlaceGeocoder:
    def __init__(self):
        self.photon_url = os.getenv("PHOTON_SEARCH_URL") or PHOTON_URL
        self.cache = {}

    async def search_photon(self, client, city, name):
        response = await client.get(self.photon_url, params={"q": f"{name}, {city}", "limit": 5})
        response.raise_for_status()
        for feature in response.json()["features"]:
            props = feature["properties"]
            same_city = any(
                city_key(props.get(key) or "") == city_key(city)
                for key in ("city", "county", "district", "state")
            )
            if (not same_city or props.get("name", "").casefold() != name.casefold()
                    or props.get("osm_key") in {"railway", "public_transport", "highway", "place"}):
                continue
            kind = {"N": "node", "W": "way", "R": "relation"}.get(props.get("osm_type"))
            osm_id = props.get("osm_id")
            lng, lat = feature["geometry"]["coordinates"]
            if kind and isinstance(osm_id, int) and (point := coordinates(lat, lng)):
                return {"id": f"osm-{kind}-{osm_id}", "name": name, **point,
                        "source": f"https://www.openstreetmap.org/{kind}/{osm_id}"}

    async def search_wikipedia(self, client, city, name):
        response = await client.get(WIKI_URL, params={
            "action": "query", "format": "json", "formatversion": 2,
            "prop": "coordinates|extracts", "titles": name,
            "redirects": 1, "converttitles": 1, "variant": "zh-cn",
            "exintro": 1, "explaintext": 1, "exchars": 400,
        })
        response.raise_for_status()
        for page in response.json()["query"]["pages"]:
            # 只取导言首句明确落在目标城市的文章。
            first_sentence = page.get("extract", "").partition("。")[0]
            city_name = city_key(city)
            location = first_sentence.partition("位于")[2]
            if not location or city_name not in location.casefold():
                continue
            for value in page.get("coordinates", []):
                if value.get("globe") == "earth" and (point := coordinates(value.get("lat"), value.get("lon"))):
                    page_id = page["pageid"]
                    return {"id": f"zhwiki-{page_id}", "name": name, **point,
                            "source": f"https://zh.wikipedia.org/?curid={page_id}"}

    async def lookup(self, client, city, name):
        key = (city_key(city), name.casefold())
        if (cached := self.cache.get(key)) and monotonic() < cached[0]:
            return cached[1]
        for search in (self.search_photon, self.search_wikipedia):
            try:
                place = await search(client, city, name)
            except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
                continue
            if place:
                if len(self.cache) >= 512 and key not in self.cache:
                    self.cache.pop(next(iter(self.cache)))
                self.cache[key] = (monotonic() + CACHE_SECONDS, place)
                return place

    async def resolve(self, answer, candidates):
        local = find_places(answer)
        catalog = {p["id"]: p for p in PLACES}
        local_names = {
            name for p in local
            for name in (p["name"], *catalog[p["id"]].get("aliases", ()))
        }
        unknown = {}
        for place in candidates:
            if place.name in answer and place.name not in local_names:
                unknown.setdefault((city_key(place.city), place.name), place)
        if not unknown:
            return local

        gate = asyncio.Semaphore(3)
        agent_name = os.getenv("PLACE_LOOKUP_USER_AGENT") or "SmartVoyage/0.2 (local travel app) httpx"
        async with httpx.AsyncClient(timeout=2.5, headers={"User-Agent": agent_name}) as client:
            async def lookup_one(place):
                async with gate:
                    return await self.lookup(client, place.city, place.name)

            tasks = [asyncio.create_task(lookup_one(place)) for place in list(unknown.values())[:6]]
            try:
                await asyncio.wait(tasks, timeout=6)
                remote = [task.result() for task in tasks if task.done()]
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

        merged = {place["id"]: place for place in [*local, *filter(None, remote)]}

        def text_position(place):
            names = (place["name"], *catalog.get(place["id"], {}).get("aliases", ()))
            return min(answer.index(name) for name in names if name in answer)

        return sorted(merged.values(), key=text_position)
