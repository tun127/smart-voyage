import logging

if __package__:
    from .config import config
else:
    from config import config


def setup_logger(name):
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    # 必须在创建处理器之前判断，避免重复打开日志文件。
    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        "%(name)s - %(asctime)s - %(levelname)s - %(message)s"
    )
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.setLevel(logging.INFO)

    file_handler = logging.FileHandler(config.log_file, encoding="utf-8", mode="a")
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.DEBUG)

    logger.addHandler(console_handler)
    logger.addHandler(file_handler)
    return logger


logger = setup_logger("SmartVoyage")

if __name__ == "__main__":
    logger.info("这是一条info日志")
