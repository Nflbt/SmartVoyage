"""票务 MCP 服务：机票、火车票、演唱会门票查询（MySQL 数据库）+ 预订（模拟）。

查询工具从 travel_rag 数据库读取真实数据：
- flight_tickets / train_tickets / concert_tickets 三张表
- 数据库连接信息（主机/账号/密码/库名）读取自 config.py
预订工具保持 MVP 风格：print + 返回模拟字符串。
"""

from datetime import datetime, timedelta

import pymysql
from pymysql.cursors import DictCursor

from config import Config
from python_a2a.mcp import FastMCP

conf = Config()
_service_conf = conf.mcp_servers["ticket"]

server = FastMCP(
    name="ticket-mcp",
    version="1.0.0",
    description="票务 MCP 服务：机票、火车票、演唱会门票的查询（数据库）与预订。",
)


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


def _fetch_rows(sql: str, params: tuple) -> list:
    """执行查询并返回 dict 列表。"""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


@server.tool()
def query_flight(departure_city: str, arrival_city: str, date: str = "") -> str:
    """查询指定日期的航班机票信息（数据库）。

    Args:
        departure_city: 出发城市，如：上海
        arrival_city: 到达城市，如：南京
        date: 日期，可选，缺省为当天；支持 YYYY-MM-DD、今天/明天/8月1日 等写法

    Returns:
        航班列表字符串；无数据时给出提示。
    """
    target = _parse_date(date)
    print(
        f"[ticket_mcp] query_flight(departure_city={departure_city}, "
        f"arrival_city={arrival_city}, date={date or '(默认今天)'} -> {target})"
    )
    try:
        rows = _fetch_rows(
            "SELECT * FROM flight_tickets WHERE departure_city=%s AND arrival_city=%s "
            "AND DATE(departure_time)=%s ORDER BY departure_time, flight_number, cabin_type",
            (departure_city, arrival_city, target),
        )
        if not rows:
            return (
                f"未查询到 {departure_city} → {arrival_city} 在 {target} 的航班信息。"
            )
        lines = [f"【航班】{departure_city} → {arrival_city}，{target}："]
        for r in rows:
            dep = r["departure_time"].strftime("%H:%M")
            arr = r["arrival_time"].strftime("%H:%M")
            lines.append(
                f"{r['flight_number']} {dep}-{arr} {r['cabin_type']} "
                f"¥{r['price']:.2f} 余票{r['remaining_seats']}"
            )
        return "\n".join(lines)
    except Exception as exc:
        print(f"[ticket_mcp] 航班查询异常：{exc}")
        return "航班查询服务暂时不可用（数据库连接失败），请稍后重试。"


@server.tool()
def query_train(departure_city: str, arrival_city: str, date: str = "") -> str:
    """查询指定日期的火车票信息（数据库）。

    Args:
        departure_city: 出发城市，如：上海
        arrival_city: 到达城市，如：南京
        date: 日期，可选，缺省为当天；支持 YYYY-MM-DD、今天/明天/8月1日 等写法

    Returns:
        火车班次列表字符串；无数据时给出提示。
    """
    target = _parse_date(date)
    print(
        f"[ticket_mcp] query_train(departure_city={departure_city}, "
        f"arrival_city={arrival_city}, date={date or '(默认今天)'} -> {target})"
    )
    try:
        rows = _fetch_rows(
            "SELECT * FROM train_tickets WHERE departure_city=%s AND arrival_city=%s "
            "AND DATE(departure_time)=%s ORDER BY departure_time, train_number, seat_type",
            (departure_city, arrival_city, target),
        )
        if not rows:
            return (
                f"未查询到 {departure_city} → {arrival_city} 在 {target} 的火车票信息。"
            )
        lines = [f"【火车票】{departure_city} → {arrival_city}，{target}："]
        for r in rows:
            dep = r["departure_time"].strftime("%H:%M")
            arr = r["arrival_time"].strftime("%H:%M")
            lines.append(
                f"{r['train_number']} {dep}-{arr} {r['seat_type']} "
                f"¥{r['price']:.2f} 余票{r['remaining_seats']}"
            )
        return "\n".join(lines)
    except Exception as exc:
        print(f"[ticket_mcp] 火车票查询异常：{exc}")
        return "火车票查询服务暂时不可用（数据库连接失败），请稍后重试。"


@server.tool()
def query_concert(city: str, date: str = "") -> str:
    """查询指定城市、指定日期的演唱会门票信息（数据库）。

    Args:
        city: 城市名称，如：南京、上海、成都
        date: 日期，可选，缺省为当天；支持 YYYY-MM-DD、今天/明天/8月1日 等写法

    Returns:
        演唱会列表字符串；无数据时给出提示。
    """
    target = _parse_date(date)
    print(
        f"[ticket_mcp] query_concert(city={city}, "
        f"date={date or '(默认今天)'} -> {target})"
    )
    try:
        rows = _fetch_rows(
            "SELECT * FROM concert_tickets WHERE city=%s AND DATE(start_time)=%s "
            "ORDER BY start_time, artist, ticket_type",
            (city, target),
        )
        if not rows:
            return f"未查询到 {city} 在 {target} 的演唱会信息。"
        lines = [f"【演唱会】{city}，{target}："]
        for r in rows:
            start = r["start_time"].strftime("%H:%M")
            lines.append(
                f"{r['artist']} 演唱会（{r['venue']}）{start} {r['ticket_type']} "
                f"¥{r['price']:.2f} 余票{r['remaining_seats']}"
            )
        return "\n".join(lines)
    except Exception as exc:
        print(f"[ticket_mcp] 演唱会查询异常：{exc}")
        return "演唱会查询服务暂时不可用（数据库连接失败），请稍后重试。"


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
