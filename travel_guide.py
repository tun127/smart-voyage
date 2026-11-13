"""通过维基导游 Action API 获取城市攻略，数据仅用于展示和摘要。"""

import os
import re
from time import monotonic
from urllib.parse import quote

import requests

from place_catalog import find_places

WIKI_API = "https://zh.wikivoyage.org/w/api.php"
LICENSE = "https://creativecommons.org/licenses/by-sa/4.0/deed.zh"
HEADING = re.compile(r"^==\s*([^=\n]+?)\s*==[ \t]*$", re.MULTILINE)
TOPICS = {"观光", "觀光", "活动", "活動", "交通", "用餐", "住宿", "抵达", "抵達", "到达", "到達"}
CACHE_SECONDS = 900
_cache = {}


def query_city_guide(city: str) -> dict:
    city = city.strip()
    if not city or len(city) > 40:
        return {"status": "invalid", "message": "请输入 1–40 个字符的城市名称。"}

    now = monotonic()
    cached = _cache.get(city)
    if cached and now - cached[0] < CACHE_SECONDS:
        return cached[1]

    try:
        response = requests.get(
            WIKI_API,
            params={
                "action": "query", "format": "json", "formatversion": 2,
                "prop": "extracts|info", "explaintext": 1, "exsectionformat": "wiki",
                "titles": city, "redirects": 1, "converttitles": 1,
            },
            headers={"User-Agent": os.getenv(
                "WIKIVOYAGE_USER_AGENT",
                "SmartVoyage/0.1 (local single-user travel guide) requests",
            )},
            timeout=(4, 8),
        )
        response.raise_for_status()
        page = response.json()["query"]["pages"][0]
        if page.get("missing"):
            return {"status": "no_data", "message": "维基导游没有收录这个名称，试试简写，如“武汉”。"}
        extract = page.get("extract", "").strip()
        if not extract:
            return {"status": "no_data", "message": "这个页面暂时没有可展示的攻略。"}
        revision = int(page["lastrevid"])
        title = page["title"]
    except (requests.RequestException, ValueError, KeyError, TypeError, IndexError):
        return {"status": "error", "message": "维基导游暂时无法访问，请稍后重试。"}

    matches = list(HEADING.finditer(extract))
    sections = []
    content = [extract[:matches[0].start()] if matches else extract]
    for index, heading in enumerate(matches):
        name = heading.group(1).strip()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(extract)
        body = extract[heading.end():end].strip()
        if name in TOPICS and body:
            sections.append({"title": name, "excerpt": body[:450]})
            if name in {"观光", "觀光", "活动", "活動"}:
                content.append(body)

    result = {
        "status": "success", "title": title, "intro": content[0].strip()[:260],
        "sections": sections,
        "places": find_places("\n".join(content)),
        "source": f"https://zh.wikivoyage.org/wiki/{quote(title, safe='')}",
        "revision": f"https://zh.wikivoyage.org/w/index.php?oldid={revision}",
        "license": LICENSE,
    }
    if len(_cache) >= 64:
        _cache.pop(next(iter(_cache)), None)
    _cache[city] = (monotonic(), result)
    return result
