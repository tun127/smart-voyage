"""读取旅游团 JSONL，每个旅游团生成一个向量，然后写入 Milvus。"""
import json
import os
from pathlib import Path
import sys

import requests
from pymilvus import Collection, CollectionSchema, DataType, FieldSchema, connections, utility

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
from config import Config

conf = Config()


def load_tours(path):
    """一行 JSON 就是一个完整的旅游团。"""
    with open(path, encoding="utf-8-sig") as file:
        return [json.loads(line) for line in file if line.strip()]


def to_embed_text(row):
    """提取适合语义搜索的字段，拼成一段文字；不切分单个旅游团。"""
    return (
        f"{row['tour_name']}。城市：{row['city']}。"
        f"天数：{row['days']}。亮点：{row['highlights']}。"
    )


def get_embedding(text):
    """调用阿里云，把这段文字转换成向量。"""
    response = requests.post(
        conf.embedding_url,
        headers={"Authorization": f"Bearer {conf.embedding_api_key}"},
        json={
            "model": conf.embedding_model,
            "input": [text],
            "dimensions": conf.embedding_dim,
            "encoding_format": "float",
        },
        timeout=30,
    )
    response.raise_for_status()
    return response.json()["data"][0]["embedding"]


def ensure_collection():
    """连接 Milvus；集合不存在时创建，不删除已有集合。"""
    connections.connect(host=conf.milvus_host, port=conf.milvus_port)
    if not utility.has_collection(conf.tour_group_collection):
        fields = [
            FieldSchema(name="tour_id", dtype=DataType.VARCHAR, is_primary=True, max_length=32),
            FieldSchema(name="tour_name", dtype=DataType.VARCHAR, max_length=100),
            FieldSchema(name="city", dtype=DataType.VARCHAR, max_length=50),
            FieldSchema(name="days", dtype=DataType.INT64),
            FieldSchema(name="price", dtype=DataType.FLOAT),
            FieldSchema(name="total_seats", dtype=DataType.INT64),
            FieldSchema(name="remaining_seats", dtype=DataType.INT64),
            FieldSchema(name="agency", dtype=DataType.VARCHAR, max_length=100),
            FieldSchema(name="rating", dtype=DataType.FLOAT),
            FieldSchema(name="departure_dates", dtype=DataType.VARCHAR, max_length=200),
            FieldSchema(name="highlights", dtype=DataType.VARCHAR, max_length=2000),
            FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=conf.embedding_dim),
        ]
        schema = CollectionSchema(fields, description="旅游团语义检索")
        Collection(conf.tour_group_collection, schema=schema)

    collection = Collection(conf.tour_group_collection)
    if not collection.indexes:
        _ = collection.create_index(
            "embedding",
            {"index_type": "IVF_FLAT", "metric_type": "COSINE", "params": {"nlist": 128}},
        )
    collection.load()
    return collection


def ingest():
    # 相对路径从项目根目录开始计算，而不是从终端当前目录计算。
    local_path = PROJECT_ROOT / "scripts/tour_groups.jsonl"
    default_path = local_path if local_path.is_file() else PROJECT_ROOT / "scripts/tour_groups.example.jsonl"
    path = PROJECT_ROOT / (os.getenv("TOUR_GROUP_JSONL") or default_path)
    rows = load_tours(path)
    collection = ensure_collection()
    entities = []
    for row in rows:
        text = to_embed_text(row)
        vector = get_embedding(text)
        # 保留原字段，增加一个 embedding 字段。
        entities.append({**row, "embedding": vector})
        print(f"已向量化：{row['tour_id']} {row['tour_name']}")

    # 相同 tour_id 更新，新 tour_id 插入。
    collection.upsert(entities)
    collection.flush()
    print(f"完成：{len(entities)} 条旅游团写入 {conf.tour_group_collection}")


if __name__ == "__main__":
    ingest()
