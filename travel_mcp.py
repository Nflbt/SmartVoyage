"""旅游 MCP 服务：租车、旅游团、保险的查询与预订（MVP 模拟实现）。

使用 python_a2a.mcp.FastMCP 构建，作为独立 FastAPI 服务运行，
端口等配置从 config.py 的 MCP_SERVERS 中读取。
"""

from config import Config
from python_a2a.mcp import FastMCP

conf = Config()
_service_conf = conf.mcp_servers["travel"]

server = FastMCP(
    name="travel-mcp",
    version="1.0.0",
    description="旅游 MCP 服务：租车、旅游团、保险的查询与预订。",
)


@server.tool()
def query_car_rental(city: str, date: str) -> str:
    """查询指定城市、指定日期的租车信息。

    Args:
        city: 取车城市，如：成都
        date: 取车日期，格式 YYYY-MM-DD

    Returns:
        模拟的租车列表字符串。
    """
    print(f"[travel_mcp] query_car_rental(city={city}, date={date})")
    return (
        f"【模拟租车】{city}，{date}：\n"
        "神州租车 丰田卡罗拉 经济型 ¥168/天 余15辆\n"
        "一嗨租车 比亚迪秦Plus 经济型 ¥148/天 余16辆"
    )


@server.tool()
def query_tour_group(city: str, date: str) -> str:
    """查询指定城市、指定日期的旅游团信息。

    Args:
        city: 目的地城市，如：成都
        date: 出发日期，格式 YYYY-MM-DD

    Returns:
        模拟的旅游团列表字符串。
    """
    print(f"[travel_mcp] query_tour_group(city={city}, date={date})")
    return (
        f"【模拟旅游团】{city}，{date}：\n"
        "成都经典4日游 成人 ¥1880/人 余位12\n"
        "九寨沟深度5日游 成人 ¥2980/人 余位8"
    )


@server.tool()
def query_insurance(insurance_type: str) -> str:
    """查询指定类型的旅行保险产品。

    Args:
        insurance_type: 保险类型，如：综合型、意外型、医疗型、境外型

    Returns:
        模拟的保险产品列表字符串。
    """
    print(f"[travel_mcp] query_insurance(insurance_type={insurance_type})")
    return (
        f"【模拟保险】{insurance_type}：\n"
        "平安旅行综合保障计划 ¥88/7天 意外50万+医疗10万\n"
        "中国人寿尊享旅行计划 ¥168/7天 意外100万+医疗20万"
    )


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
        tour_id: 旅游团编号，如：CT-001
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
