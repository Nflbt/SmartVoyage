"""票务 MCP 服务：机票、火车票、演唱会门票的查询与预订（MVP 模拟实现）。

使用 python_a2a.mcp.FastMCP 构建，作为独立 FastAPI 服务运行，
端口等配置从 config.py 的 MCP_SERVERS 中读取。
"""

from config import Config
from python_a2a.mcp import FastMCP

conf = Config()
_service_conf = conf.mcp_servers["ticket"]

server = FastMCP(
    name="ticket-mcp",
    version="1.0.0",
    description="票务 MCP 服务：机票、火车票、演唱会门票的查询与预订。",
)


@server.tool()
def query_flight(departure_city: str, arrival_city: str, date: str) -> str:
    """查询指定日期的航班机票信息。

    Args:
        departure_city: 出发城市，如：上海
        arrival_city: 到达城市，如：南京
        date: 日期，格式 YYYY-MM-DD

    Returns:
        模拟的航班列表字符串。
    """
    print(
        f"[ticket_mcp] query_flight(departure_city={departure_city}, "
        f"arrival_city={arrival_city}, date={date})"
    )
    return (
        f"【模拟机票】{departure_city} → {arrival_city}，{date}：\n"
        "CA4116 07:20-10:15 经济舱 ¥1580 余票12\n"
        "MU5448 08:30-11:25 经济舱 ¥1490 余票34"
    )


@server.tool()
def query_train(departure_city: str, arrival_city: str, date: str) -> str:
    """查询指定日期的火车票信息。

    Args:
        departure_city: 出发城市，如：上海
        arrival_city: 到达城市，如：南京
        date: 日期，格式 YYYY-MM-DD

    Returns:
        模拟的火车班次列表字符串。
    """
    print(
        f"[ticket_mcp] query_train(departure_city={departure_city}, "
        f"arrival_city={arrival_city}, date={date})"
    )
    return (
        f"【模拟火车票】{departure_city} → {arrival_city}，{date}：\n"
        "G351 06:30-14:45 二等座 ¥796 余票128\n"
        "G349 08:00-16:20 二等座 ¥796 余票67"
    )


@server.tool()
def query_concert(city: str, date: str) -> str:
    """查询指定城市、指定日期的演唱会门票信息。

    Args:
        city: 城市名称，如：成都
        date: 日期，格式 YYYY-MM-DD

    Returns:
        模拟的演唱会列表字符串。
    """
    print(f"[ticket_mcp] query_concert(city={city}, date={date})")
    return (
        f"【模拟演唱会】{city}，{date}：\n"
        "薛之谦《天外来物》成都站 19:00 VIP内场 ¥1680 余票89\n"
        "邓紫棋《I AM GLORIA》成都站 19:30 看台A区 ¥880 余票1234"
    )


@server.tool()
def book_flight(
    flight_number: str,
    date: str,
    cabin_type: str,
    passenger_name: str,
    passenger_id: str,
) -> str:
    """预订机票（模拟）。

    Args:
        flight_number: 航班号，如：CA4116
        date: 乘机日期，格式 YYYY-MM-DD
        cabin_type: 舱位类型，如：经济舱
        passenger_name: 乘客姓名
        passenger_id: 乘客身份证号

    Returns:
        模拟的预订结果字符串。
    """
    print(
        f"[ticket_mcp] book_flight(flight_number={flight_number}, date={date}, "
        f"cabin_type={cabin_type}, passenger_name={passenger_name}, "
        f"passenger_id={passenger_id})"
    )
    return (
        f"【模拟预订成功】航班 {flight_number} {date} {cabin_type}，"
        f"乘客：{passenger_name}（{passenger_id}），请凭身份证到柜台办理值机。"
    )


@server.tool()
def book_train(
    train_number: str,
    date: str,
    seat_type: str,
    passenger_name: str,
    passenger_id: str,
) -> str:
    """预订火车票（模拟）。

    Args:
        train_number: 车次，如：G351
        date: 乘车日期，格式 YYYY-MM-DD
        seat_type: 座位类型，如：二等座
        passenger_name: 乘客姓名
        passenger_id: 乘客身份证号

    Returns:
        模拟的预订结果字符串。
    """
    print(
        f"[ticket_mcp] book_train(train_number={train_number}, date={date}, "
        f"seat_type={seat_type}, passenger_name={passenger_name}, "
        f"passenger_id={passenger_id})"
    )
    return (
        f"【模拟预订成功】车次 {train_number} {date} {seat_type}，"
        f"乘客：{passenger_name}（{passenger_id}），请提前 30 分钟到站取票。"
    )


@server.tool()
def book_concert(
    artist: str,
    city: str,
    date: str,
    ticket_type: str,
    passenger_name: str,
    passenger_id: str,
) -> str:
    """预订演唱会门票（模拟）。

    Args:
        artist: 艺人名称，如：薛之谦
        city: 举办城市，如：成都
        date: 演出日期，格式 YYYY-MM-DD
        ticket_type: 票档，如：VIP内场
        passenger_name: 乘客姓名
        passenger_id: 乘客身份证号

    Returns:
        模拟的预订结果字符串。
    """
    print(
        f"[ticket_mcp] book_concert(artist={artist}, city={city}, date={date}, "
        f"ticket_type={ticket_type}, passenger_name={passenger_name}, "
        f"passenger_id={passenger_id})"
    )
    return (
        f"【模拟预订成功】{artist}演唱会 {city} {date} {ticket_type}，"
        f"乘客：{passenger_name}（{passenger_id}），电子票将发送至手机。"
    )


if __name__ == "__main__":
    print(f"启动票务 MCP 服务，端口 {_service_conf['port']}")
    server.run(transport="fastapi", host="127.0.0.1", port=_service_conf["port"])
