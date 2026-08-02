"""天气 MCP 服务：提供天气查询工具（MVP 模拟实现）。

使用 python_a2a.mcp.FastMCP 构建，作为独立 FastAPI 服务运行，
端口等配置从 config.py 的 MCP_SERVERS 中读取。
"""

from config import Config
from python_a2a.mcp import FastMCP

conf = Config()
_service_conf = conf.mcp_servers["weather"]

server = FastMCP(
    name="weather-mcp",
    version="1.0.0",
    description="天气查询 MCP 服务，提供指定城市、指定日期的天气预报查询。",
)


@server.tool()
def query_weather(city: str, date: str) -> str:
    """查询指定城市在指定日期的天气情况。

    Args:
        city: 城市名称，如：北京、成都、上海
        date: 日期，格式 YYYY-MM-DD，如：2026-08-01

    Returns:
        包含天气现象、温度、风向风力等信息的字符串。
    """
    print(f"[weather_mcp] query_weather(city={city}, date={date})")
    return (
        f"【模拟天气】{city} {date}：晴，气温 25~33℃，东南风 2 级，"
        "紫外线指数中等，降水概率 10%。"
    )


if __name__ == "__main__":
    print(f"启动天气 MCP 服务，端口 {_service_conf['port']}")
    server.run(transport="fastapi", host="127.0.0.1", port=_service_conf["port"])
