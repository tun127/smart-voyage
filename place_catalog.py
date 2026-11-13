"""可在回复中标注的地点。坐标采用 WGS84，不由模型生成。"""

PLACES = (
    {
        "id": "beijing-forbidden-city", "name": "故宫博物院",
        "aliases": ("北京故宫", "紫禁城", "故宫"),
        "lat": 39.915833, "lng": 116.390833,
        "source": "https://www.wikidata.org/wiki/Q80290",
    },
    {
        "id": "beijing-tiananmen-square", "name": "天安门广场",
        "lat": 39.904569, "lng": 116.391389,
        "source": "https://www.wikidata.org/wiki/Q164055",
    },
    {
        "id": "beijing-temple-of-heaven", "name": "天坛",
        "aliases": ("天坛公园",),
        "lat": 39.882231, "lng": 116.406639,
        "source": "https://whc.unesco.org/en/list/881/",
    },
    {
        "id": "beijing-summer-palace", "name": "颐和园",
        "lat": 39.997500, "lng": 116.268889,
        "source": "https://www.wikidata.org/wiki/Q4132",
    },
    {
        "id": "hubei-provincial-museum",
        "name": "湖北省博物馆",
        "lat": 30.56374,
        "lng": 114.35973,
        "source": "https://www.openstreetmap.org/way/363656371",
    },
    {
        "id": "hubei-museum-of-art",
        "name": "湖北美术馆",
        "lat": 30.56632,
        "lng": 114.36017,
        "source": "https://www.openstreetmap.org/way/363656367",
    },
    {
        "id": "wuhan-yellow-crane-tower",
        "name": "黄鹤楼",
        "lat": 30.546944,
        "lng": 114.296944,
        "source": "https://www.wikidata.org/wiki/Q462372",
    },
    {
        "id": "wuhan-university",
        "name": "武汉大学",
        "lat": 30.540833,
        "lng": 114.361111,
        "source": "https://www.wikidata.org/wiki/Q1108197",
    },
    {
        "id": "wuhan-east-lake-tingtao",
        "name": "东湖风景区（听涛景区行吟阁）",
        "aliases": ("东湖风景区", "东湖生态旅游风景区", "东湖风景名胜区", "听涛景区", "行吟阁"),
        "lat": 30.56733,
        "lng": 114.37112,
        "source": "https://www.openstreetmap.org/way/126869184",
    },
    {
        "id": "wuhan-guiyuan-temple",
        "name": "归元禅寺",
        "aliases": ("归元寺",),
        "lat": 30.548082,
        "lng": 114.254673,
        "source": "https://www.wikidata.org/wiki/Q5616939",
    },
    {
        "id": "wuhan-jianghan-road",
        "name": "江汉路步行街（江汉关一端）",
        "aliases": ("江汉路步行街",),
        "lat": 30.57858,
        "lng": 114.292,
        "source": "https://www.openstreetmap.org/way/128400530",
    },
    {
        "id": "chengdu-tianfu-square",
        "name": "天府广场",
        "lat": 30.65988,
        "lng": 104.06333,
        "source": "https://www.wikidata.org/wiki/Q10939558",
    },
    {
        "id": "chengdu-museum",
        "name": "成都博物馆新馆",
        "aliases": ("成都博物馆",),
        "lat": 30.65967,
        "lng": 104.06113,
        "source": "https://www.openstreetmap.org/way/929666443",
    },
    {
        "id": "chengdu-kuanzhai-alley",
        "name": "宽窄巷子",
        "aliases": ("宽窄巷",),
        "lat": 30.66734,
        "lng": 104.04918,
        "source": "https://www.wikidata.org/wiki/Q10951691",
    },
    {
        "id": "chengdu-chunxi-road",
        "name": "春熙路",
        "lat": 30.65870,
        "lng": 104.07860,
        "source": "https://www.wikidata.org/wiki/Q5116461",
    },
)


def find_places(reply: str) -> list[dict]:
    """提取已收录且在回复中出现的地点，按首次出现排序、去重。"""
    hits = []
    for place in PLACES:
        names = (place["name"], *place.get("aliases", ()))
        if place["id"] == "beijing-forbidden-city" and ("北京" not in reply or "沈阳故宫" in reply):
            names = names[:-1]
        offsets = [index for name in names if (index := reply.find(name)) >= 0]
        if offsets:
            hits.append((min(offsets), {key: value for key, value in place.items() if key != "aliases"}))
    return [place for _, place in sorted(hits, key=lambda hit: hit[0])]
