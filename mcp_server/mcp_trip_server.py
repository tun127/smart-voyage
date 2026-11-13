"""租车、旅游团和旅行保险 MCP 服务。"""

from datetime import date as calendar_date
import os
from pathlib import Path
import sys

from mcp.server.fastmcp import FastMCP
from pymilvus import MilvusClient
from pymilvus.exceptions import MilvusException
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import config
from travel_guide import query_city_guide
from logger import logger
from scripts.to_milvus import get_embedding
from utils.mcp_helpers import query_result, query_rows, simulate_order

PORT = int(os.getenv("TRIP_MCP_PORT", "8003"))
mcp = FastMCP("TripTools", host="127.0.0.1", port=PORT)


@mcp.tool()
def query_car_rental(
    pickup_city: str, return_city: str, date: str, car_type: str | None = None,
) -> dict[str, object]:
    """按取车城市、还车城市、取车日期 YYYY-MM-DD 查租车；车型可选。"""
    try:
        day = calendar_date.fromisoformat(date)
    except ValueError:
        return {"status": "error", "message": "取车日期请使用 YYYY-MM-DD 格式。"}
    sql = """
        SELECT id, company, pickup_city, return_city, pickup_date, car_type,
               car_model, price_per_day, total_available, transmission, seats, deposit
        FROM car_rentals WHERE pickup_city = %s AND return_city = %s AND pickup_date = %s
    """
    params = [pickup_city.strip(), return_city.strip(), day]
    if car_type and car_type.strip():
        sql += " AND car_type = %s"
        params.append(car_type.strip())
    return query_result(query_rows(sql + " ORDER BY price_per_day", params), "没有匹配的租车记录。")


@mcp.tool()
def query_insurance(insurance_type: str | None = None) -> dict[str, object]:
    """查询本地旅行保险产品；可按综合型、意外型、医疗型或境外型过滤。"""
    sql = """
        SELECT id, insurance_type, name, company, coverage, price, duration_days,
               max_coverage, medical_coverage, baggage_coverage, flight_delay
        FROM insurances
    """
    params = []
    if insurance_type and insurance_type.strip():
        sql += " WHERE insurance_type = %s"
        params.append(insurance_type.strip())
    return query_result(query_rows(sql + " ORDER BY price", params), "没有匹配的保险产品。")


@mcp.tool()
def query_tour_group(query_text: str, city: str | None = None) -> dict[str, object]:
    """根据旅游需求做语义搜索，例如“带小孩轻松玩”；城市可选。"""
    if not query_text.strip():
        return {"status": "error", "message": "请描述你想找什么样的旅游团。"}
    client = None
    try:
        client = MilvusClient(uri=f"http://{config.milvus_host}:{config.milvus_port}", timeout=5)
        collection = config.tour_group_collection
        if not client.has_collection(collection, timeout=5):
            return {"status": "no_data", "message": "旅游团集合尚未导入。"}
        vector = get_embedding(query_text.strip())
        client.load_collection(collection, timeout=10)
        city_filter = {"filter": "city == {city}", "filter_params": {"city": city.strip()}} if city and city.strip() else {}
        hits = client.search(
            collection_name=collection, data=[vector], anns_field="embedding",
            search_params={"metric_type": "COSINE", "params": {"nprobe": 10}},
            limit=5, output_fields=["tour_id", "tour_name", "city", "days", "price", "highlights"],
            timeout=10, **city_filter,
        )
        rows = [
            {**hit["entity"], "similarity": round(hit["distance"], 4)}
            for hit in (hits[0] if hits else [])
        ]
    except (MilvusException, requests.RequestException, ValueError, KeyError, IndexError) as exc:
        logger.warning("旅游团查询失败：%s", type(exc).__name__)
        return {"status": "error", "message": "旅游团查询失败，请检查向量服务和 Milvus。"}
    finally:
        if client is not None:
            client.close()
    return query_result(rows, "没有匹配的旅游团。")


@mcp.tool()
def query_travel_guide(city: str) -> dict[str, object]:
    """查询公开维基导游城市攻略，输入简短城市名，例如武汉。答复应保留原文链接；摘录不能保证营业信息实时。"""
    return query_city_guide(city)


@mcp.tool()
def order_car_rental(date: str, car_type: str, number: int) -> dict[str, object]:
    """模拟预订租车，date 是取车日期，number 是车辆数。"""
    return simulate_order(date, number, "辆", car_type)


@mcp.tool()
def order_tour_group(date: str, tour_name: str, number: int) -> dict[str, object]:
    """模拟报名旅游团，date 是出发日期，number 是报名人数。"""
    return simulate_order(date, number, "人", tour_name)


@mcp.tool()
def order_insurance(insurance_type: str, date: str, number: int) -> dict[str, object]:
    """模拟购买旅行保险，date 是生效日期，number 是份数。"""
    return simulate_order(date, number, "份", insurance_type)


if __name__ == "__main__":
    logger.info("行程 MCP 监听 http://127.0.0.1:%s/mcp", PORT)
    mcp.run(transport="streamable-http")
