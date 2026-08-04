"""旅游 MCP 服务：租车/保险查询（MySQL）+ 旅游团查询（Milvus 向量检索）+ 预订（模拟）。

- query_car_rental / query_insurance：从 travel_rag 数据库读取真实数据
- query_tour_group：将查询文本用 DashScope text-embedding-v3 转成 1024 维向量，
  再到 Milvus（collection=tour_groups）做向量检索
- 预订工具保持 MVP 风格：print + 返回模拟字符串
- 数据库/Milvus/embedding 配置均读取自 config.py
"""

import json
import os
import warnings
from datetime import datetime, timedelta

import pymysql
import requests
from pymilvus import MilvusClient
from pymysql.cursors import DictCursor

from config import Config
from python_a2a.mcp import FastMCP

# pymilvus 自带的 protobuf 版本提示与功能无关，仅屏蔽告警
warnings.filterwarnings("ignore", message="Protobuf gencode version.*")

conf = Config()
_service_conf = conf.mcp_servers["travel"]

server = FastMCP(
    name="travel-mcp",
    version="1.0.0",
    description="旅游 MCP 服务：租车、旅游团、保险的查询与预订。",
)


# ==================== MySQL ====================


def _connect():
    """创建 MySQL 连接（配置来自 config.py）。"""
    return pymysql.connect(
        host=conf.host,
        port=conf.mysql_port,
        user=conf.user,
        password=conf.password,
        database=conf.database,
        charset="utf8mb4",
        cursorclass=DictCursor,
        connect_timeout=5,
        read_timeout=10,
        write_timeout=10,
    )


def _fetch_rows(sql: str, params: tuple) -> list:
    """执行查询并返回 dict 列表。"""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def _parse_date(text: str) -> str:
    """把用户输入的日期解析为 YYYY-MM-DD，空值默认当天。"""
    if not text or not str(text).strip():
        return datetime.now().strftime("%Y-%m-%d")
    s = str(text).strip().replace("年", "-").replace("月", "-").replace("日", "")
    if s in ("今天", "今日"):
        return datetime.now().strftime("%Y-%m-%d")
    if s == "明天":
        return (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    if s == "后天":
        return (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d")
    parts = s.split("-")
    if len(parts) == 2:  # 只给了月-日时补上当前年份
        s = f"{datetime.now().year}-{s}"
    try:
        return datetime.strptime(s, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        return s


# ==================== Embedding / Milvus ====================


def _embed(texts) -> list:
    """调用 DashScope text-embedding-v3 生成向量。"""
    api_key = conf.embedding_api_key or os.getenv("DASHSCOPE_API_KEY")
    if not api_key:
        raise ValueError("缺少 DASHSCOPE_API_KEY")
    resp = requests.post(
        conf.embedding_url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": conf.embedding_model,
            "input": texts,
            "dimensions": conf.embedding_dim,
        },
        timeout=10,
    )
    resp.raise_for_status()
    data = resp.json()
    if "data" not in data:
        raise ValueError(f"embedding 接口返回异常：{data}")
    return [item["embedding"] for item in data["data"]]


def _milvus_client() -> MilvusClient:
    return MilvusClient(
        uri=f"http://{conf.milvus_host}:{conf.milvus_port}",
        timeout=10,
    )


def _milvus_ready() -> bool:
    """快速探测 Milvus 是否可用（短超时），避免连接失败时长时间等待。"""
    try:
        client = MilvusClient(
            uri=f"http://{conf.milvus_host}:{conf.milvus_port}",
            timeout=2,
        )
        return client.has_collection(conf.tour_group_collection)
    except Exception as exc:
        print(f"[travel_mcp] Milvus 探测失败：{exc}")
        return False


def _search_tour_groups(query_text: str, city: str = "", limit: int = 10) -> list:
    """向量检索旅游团（按城市过滤），返回原始 hits 列表。"""
    vector = _embed([query_text])[0]
    client = _milvus_client()
    output_fields = [
        "tour_name", "city", "days", "price", "agency",
        "rating", "highlights", "departure_dates",
    ]
    expr = f'city == "{city}"' if city else None
    return client.search(
        collection_name=conf.tour_group_collection,
        data=[vector],
        limit=limit,
        filter=expr,
        output_fields=output_fields,
    )[0]


def _tour_dates(hit: dict) -> list:
    """解析旅游团的出发日期列表。"""
    try:
        dates = json.loads(hit["entity"].get("departure_dates") or "[]")
        return [str(d) for d in dates] if isinstance(dates, list) else []
    except (json.JSONDecodeError, TypeError):
        return []


def _format_tour_hit(hit: dict) -> str:
    """格式化单条旅游团结果。"""
    e = hit["entity"]
    date_str = "、".join(_tour_dates(hit)[:3]) or "-"
    return (
        f"{e['tour_name']}（{e['city']} {e['days']}天 ¥{e['price']:.0f}）"
        f"{e['agency']} 评分{e['rating']:.1f}\n"
        f"  出发日期：{date_str}\n"
        f"  亮点：{e['highlights']}"
    )


# ==================== 工具 ====================


@server.tool()
def query_car_rental(city: str, date: str = "") -> str:
    """查询指定城市、指定日期的租车信息（数据库）。

    Args:
        city: 取车城市，如：成都
        date: 取车日期，可选，缺省为当天；支持 YYYY-MM-DD、今天/明天/8月1日 等写法

    Returns:
        租车列表字符串；无数据时给出提示。
    """
    target = _parse_date(date)
    print(
        f"[travel_mcp] query_car_rental(city={city}, "
        f"date={date or '(默认今天)'} -> {target})"
    )
    try:
        rows = _fetch_rows(
            "SELECT * FROM car_rentals WHERE pickup_city=%s AND pickup_date=%s "
            "ORDER BY price_per_day",
            (city, target),
        )
        if not rows:
            return f"未查询到 {city} 在 {target} 的租车信息。"
        lines = [f"【租车】{city}，{target}："]
        for r in rows:
            lines.append(
                f"{r['company']} {r['car_model']}（{r['car_type']}）"
                f" ¥{r['price_per_day']:.2f}/天 余{r['total_available']}辆 "
                f"{r['transmission']} {r['seats']}座 押金¥{r['deposit']:.0f}"
            )
        return "\n".join(lines)
    except Exception as exc:
        print(f"[travel_mcp] 租车查询异常：{exc}")
        return "租车查询服务暂时不可用（数据库连接失败），请稍后重试。"


@server.tool()
def query_tour_group(city: str = "", date: str = "") -> str:
    """通过 Milvus 向量检索查询旅游团（语义搜索）。

    Args:
        city: 目的地城市，可选，如：成都、丽江
        date: 出发日期，可选，缺省不限；支持 YYYY-MM-DD、今天/明天/8月1日 等写法

    Returns:
        与查询最相关的旅游团列表字符串。
    """
    target = _parse_date(date) if date else ""
    query_text = " ".join(x for x in [city, target, "旅游团"] if x) or "旅游团"
    print(
        f"[travel_mcp] query_tour_group(city={city or '不限'}, "
        f"date={date or '不限'} -> 向量检索：{query_text})"
    )
    try:
        if not _milvus_ready():
            return "旅游团查询服务暂时不可用（向量检索服务连接失败），请稍后重试。"
        hits = _search_tour_groups(query_text, city)
        if target:  # departure_dates 为 VARCHAR，Milvus 不支持 json_contains，Python 侧过滤
            matched = [h for h in hits if target in _tour_dates(h)]
            if matched:
                hits = matched[:5]
            else:
                lines = [f"未找到 {city or '该城市'} 在 {target} 出发的旅游团，以下是相近推荐："]
                lines.extend(_format_tour_hit(h) for h in hits[:5])
                return "\n".join(lines)
        else:
            hits = hits[:5]
        if not hits:
            return f"未检索到与“{query_text}”相关的旅游团。"
        lines = [f"【旅游团】与“{query_text}”最相关："]
        for hit in hits:
            lines.append(_format_tour_hit(hit))
        return "\n".join(lines)
    except Exception as exc:
        print(f"[travel_mcp] 旅游团查询异常：{exc}")
        return "旅游团查询服务暂时不可用（检索服务连接失败），请稍后重试。"


@server.tool()
def query_insurance(insurance_type: str) -> str:
    """查询指定类型的旅行保险产品（数据库）。

    Args:
        insurance_type: 保险类型，如：综合型、意外型、医疗型、境外型

    Returns:
        保险产品列表字符串；无数据时给出提示。
    """
    print(f"[travel_mcp] query_insurance(insurance_type={insurance_type})")
    try:
        rows = _fetch_rows(
            "SELECT * FROM insurances WHERE insurance_type=%s ORDER BY price",
            (insurance_type,),
        )
        if not rows:
            return f"未查询到 {insurance_type} 类型的保险产品。"
        lines = [f"【保险】{insurance_type}："]
        for r in rows:
            lines.append(
                f"{r['name']}（{r['company']}）¥{r['price']:.2f}/{r['duration_days']}天 "
                f"最高赔付¥{r['max_coverage']:.0f}\n  保障：{r['coverage']}"
            )
        return "\n".join(lines)
    except Exception as exc:
        print(f"[travel_mcp] 保险查询异常：{exc}")
        return "保险查询服务暂时不可用（数据库连接失败），请稍后重试。"


@server.tool()
def book_car_rental(
    company: str,
    car_model: str,
    city: str,
    pickup_date: str,
    passenger_name: str,
) -> str:
    """预订租车（模拟）。

    Args:
        company: 租车公司，如：神州租车
        car_model: 车型，如：丰田卡罗拉
        city: 取车城市，如：成都
        pickup_date: 取车日期，格式 YYYY-MM-DD
        passenger_name: 取车人姓名

    Returns:
        模拟的预订结果字符串。
    """
    print(
        f"[travel_mcp] book_car_rental(company={company}, car_model={car_model}, "
        f"city={city}, pickup_date={pickup_date}, passenger_name={passenger_name})"
    )
    return (
        f"【模拟预订成功】{company} {car_model}，{city} {pickup_date} 取车，"
        f"取车人：{passenger_name}。"
    )


@server.tool()
def book_tour_group(tour_id: str, passenger_name: str) -> str:
    """预订旅游团（模拟）。

    Args:
        tour_id: 旅游团编号，如：SC001
        passenger_name: 参团人姓名

    Returns:
        模拟的预订结果字符串。
    """
    print(
        f"[travel_mcp] book_tour_group(tour_id={tour_id}, "
        f"passenger_name={passenger_name})"
    )
    return f"【模拟预订成功】旅游团 {tour_id}，参团人：{passenger_name}。"


@server.tool()
def book_insurance(
    insurance_name: str,
    passenger_name: str,
    duration_days: int,
) -> str:
    """预订旅行保险（模拟）。

    Args:
        insurance_name: 保险产品名称，如：平安旅行综合保障计划
        passenger_name: 被保险人姓名
        duration_days: 保障天数

    Returns:
        模拟的预订结果字符串。
    """
    print(
        f"[travel_mcp] book_insurance(insurance_name={insurance_name}, "
        f"passenger_name={passenger_name}, duration_days={duration_days})"
    )
    return (
        f"【模拟预订成功】{insurance_name}，保障 {duration_days} 天，"
        f"被保险人：{passenger_name}。"
    )


if __name__ == "__main__":
    print(f"启动旅游 MCP 服务，端口 {_service_conf['port']}")
    server.run(transport="fastapi", host="127.0.0.1", port=_service_conf["port"])
