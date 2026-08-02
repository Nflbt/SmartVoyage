"""环境连通性检查脚本。

用于验证本项目依赖的外部服务是否可用：
1. Milvus 向量数据库（默认 127.0.0.1:19530）
2. MySQL 数据库（默认 127.0.0.1:3306，账号 root / 密码 root）
"""

import sys
import warnings

# pymilvus 3.0 自带的 protobuf 版本提示与本次检查无关，仅屏蔽该告警
warnings.filterwarnings("ignore", message="Protobuf gencode version.*")

# ============ 连接配置 ============
MILVUS_HOST = "127.0.0.1"
MILVUS_PORT = "19530"

MYSQL_HOST = "127.0.0.1"
MYSQL_PORT = 3306
MYSQL_USER = "root"
MYSQL_PASSWORD = "root"
MYSQL_DATABASE = None  # 不指定默认数据库，如需可改为 "smart_voyage"
# =================================


def check_milvus() -> bool:
    """检查 Milvus 连接，成功时输出服务版本。"""
    try:
        from pymilvus import MilvusClient

        client = MilvusClient(uri=f"http://{MILVUS_HOST}:{MILVUS_PORT}")
        version = client.get_server_version()
        print(f"[OK] Milvus 连接成功，服务版本: {version}")
        return True
    except Exception as exc:
        print(f"[FAIL] Milvus 连接失败: {exc}")
        return False


def check_mysql() -> bool:
    """检查 MySQL 连接，成功时输出数据库版本。"""
    try:
        import pymysql

        conn = pymysql.connect(
            host=MYSQL_HOST,
            port=MYSQL_PORT,
            user=MYSQL_USER,
            password=MYSQL_PASSWORD,
            database=MYSQL_DATABASE,
            connect_timeout=5,
        )
        with conn.cursor() as cursor:
            cursor.execute("SELECT VERSION()")
            version = cursor.fetchone()[0]
        conn.close()
        print(f"[OK] MySQL 连接成功，数据库版本: {version}")
        return True
    except Exception as exc:
        print(f"[FAIL] MySQL 连接失败: {exc}")
        return False


def main() -> int:
    print("=" * 50)
    print("环境连通性检查")
    print("=" * 50)

    results = {
        "Milvus": check_milvus(),
        "MySQL": check_mysql(),
    }

    print("-" * 50)
    all_ok = all(results.values())
    for name, ok in results.items():
        print(f"{name}: {'通过' if ok else '未通过'}")

    print("-" * 50)
    if all_ok:
        print("所有服务连接正常。")
    else:
        print("存在连接失败的服务，请检查对应服务是否已启动及配置是否正确。")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
