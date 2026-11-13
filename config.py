import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(PROJECT_ROOT / ".env", override=False, encoding="utf-8-sig")


class Config:
    def __init__(self):
        # 与当前 .env 中的 OPENAI_* 配置保持一致。
        self.model_name = os.getenv("MODEL_NAME")
        self.base_url = os.getenv("OPENAI_BASE_URL")
        self.api_key = os.getenv("OPENAI_API_KEY")

        # Python 在宿主机运行，连接 Docker 映射出的端口。
        self.host = os.getenv("MYSQL_HOST", "127.0.0.1")
        self.port = int(os.getenv("MYSQL_PORT", "3311"))
        self.user = os.getenv("MYSQL_USER", "smart_voyage")
        self.password = os.getenv("MYSQL_PASSWORD")
        self.database = os.getenv("MYSQL_DATABASE", "travel_rag")

        # 旅游团向量检索：导入和后续查询必须使用同一个模型与维度。
        self.milvus_host = os.getenv("MILVUS_HOST", "127.0.0.1")
        self.milvus_port = int(os.getenv("MILVUS_PORT", "19531"))
        self.tour_group_collection = os.getenv("TOUR_GROUP_COLLECTION", "tour_groups")
        self.embedding_api_key = os.getenv("DASHSCOPE_API_KEY", "")
        self.embedding_url = os.getenv("EMBEDDING_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings")
        self.embedding_model = os.getenv("EMBEDDING_MODEL", "text-embedding-v3")
        self.embedding_dim = int(os.getenv("EMBEDDING_DIM", "1024"))

        # 相对路径以项目目录为基准，不受启动目录影响。
        self.log_file = PROJECT_ROOT / (os.getenv("LOG_FILE") or "logs/app.log")
        self.log_file.parent.mkdir(parents=True, exist_ok=True)


config = Config()

if __name__ == "__main__":
    print(config.log_file)
