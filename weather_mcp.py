"""天气 MCP 服务：通过和风天气 API 查询真实天气数据。

实现逻辑：
1. 城市解析：优先使用 config.weather_city_codes 中的城市代码，
   否则调用 GeoAPI（/geo/v2/city/lookup）解析城市，得到经纬度；
2. 天气查询：调用每日预报接口（/weather/v1/daily/{纬度}/{经度}），
   支持未来 1-7 天，date 缺省时默认当天；
3. 认证方式：X-QW-Api-Key 请求头。
"""

from datetime import datetime, timedelta

import requests

from config import Config
from python_a2a.mcp import FastMCP

conf = Config()
_service_conf = conf.mcp_servers["weather"]

API_BASE = conf.weather_base_url.rstrip("/")
API_KEY = conf.weather_api_key
HEADERS = {"X-QW-Api-Key": API_KEY}

# 城市名 -> (显示名, LocationID, 纬度, 经度) 运行时缓存
_city_cache = {}

_MOON_PHASE_ZH = {
    "new-moon": "新月",
    "waxing-crescent": "蛾眉月",
    "first-quarter": "上弦月",
    "waxing-gibbous": "盈凸月",
    "full-moon": "满月",
    "waning-gibbous": "亏凸月",
    "last-quarter": "下弦月",
    "waning-crescent": "残月",
}

_WIND_COMPASS_ZH = {
    "n": "北风",
    "nne": "东北偏北风",
    "ne": "东北风",
    "ene": "东北偏东风",
    "e": "东风",
    "ese": "东南偏东风",
    "se": "东南风",
    "sse": "东南偏南风",
    "s": "南风",
    "ssw": "西南偏南风",
    "sw": "西南风",
    "wsw": "西南偏西风",
    "w": "西风",
    "wnw": "西北偏西风",
    "nw": "西北风",
    "nnw": "西北偏北风",
    "none": "无持续风向",
    "vrb": "风向多变",
}

server = FastMCP(
    name="weather-mcp",
    version="1.0.0",
    description="天气查询 MCP 服务，通过和风天气 API 提供指定城市、指定日期的天气预报。",
)


def _today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _parse_date(text: str) -> str:
    """把用户输入的日期解析为 YYYY-MM-DD，空值默认当天。"""
    if not text or not str(text).strip():
        return _today_str()
    s = str(text).strip().replace("年", "-").replace("月", "-").replace("日", "")
    if s in ("今天", "今日"):
        return _today_str()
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


def _city_to_location(city: str):
    """返回 (显示名, LocationID, 纬度, 经度)。"""
    city = city.strip()
    if city in _city_cache:
        return _city_cache[city]

    location_param = conf.weather_city_codes.get(city, city)
    resp = requests.get(
        f"{API_BASE}/geo/v2/city/lookup",
        params={"location": location_param, "range": "cn", "lang": "zh", "number": 5},
        headers=HEADERS,
        timeout=10,
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") != "200" or not data.get("location"):
        raise ValueError(f"未找到城市 [{city}]")
    loc = data["location"][0]
    item = (loc["name"], loc["id"], loc["lat"], loc["lon"])
    _city_cache[city] = item
    return item


def _fetch_daily(lat: str, lon: str) -> list:
    """获取未来 7 天每日预报。"""
    resp = requests.get(
        f"{API_BASE}/weather/v1/daily/{lat}/{lon}",
        params={"days": 7, "lang": "zh", "localTime": "true"},
        headers=HEADERS,
        timeout=10,
    )
    resp.raise_for_status()
    data = resp.json()
    days = data.get("days")
    if not isinstance(days, list):
        raise ValueError(f"天气接口返回异常：{str(data)[:200]}")
    return days


def _pct(value) -> str:
    """把 [0,1] 比例转为百分比字符串，None 返回 '-'。"""
    if value is None:
        return "-"
    return f"{round(float(value) * 100)}%"


def _format_day(name: str, target: str, day: dict) -> str:
    temp_max = day.get("temperatureMax", {}).get("value")
    temp_min = day.get("temperatureMin", {}).get("value")
    temp_max = int(round(temp_max)) if temp_max is not None else "-"
    temp_min = int(round(temp_min)) if temp_min is not None else "-"
    unit = day.get("temperatureMax", {}).get("unit", "°C")
    daytime = day.get("daytime", {})
    nighttime = day.get("nighttime", {})
    cond_day = (daytime.get("condition") or {}).get("text", "未知")
    cond_night = (nighttime.get("condition") or {}).get("text", "未知")
    wind = daytime.get("wind") or {}
    compass_code = (wind.get("direction") or {}).get("compass", "")
    compass = _WIND_COMPASS_ZH.get(compass_code, compass_code or "-")
    scale = wind.get("scale", "-")
    precip = (daytime.get("precipitation") or {}).get("probability")
    humidity = daytime.get("humidity")
    uv = day.get("uvIndexMax", "-")
    astro = day.get("astro", {})
    sunrise = (astro.get("sunrise") or "")[11:16] or "-"
    sunset = (astro.get("sunset") or "")[11:16] or "-"
    moon = _MOON_PHASE_ZH.get(astro.get("moonPhase"), astro.get("moonPhase") or "-")
    return (
        f"【{name} {target}】白天：{cond_day}（夜间：{cond_night}）；"
        f"气温 {temp_min}~{temp_max}{unit}；"
        f"风向 {compass}，风力 {scale} 级；"
        f"降水概率 {_pct(precip)}；湿度 {_pct(humidity)}；"
        f"紫外线指数 {uv}；日出 {sunrise}，日落 {sunset}；月相 {moon}。"
    )


@server.tool()
def query_weather(city: str, date: str = "") -> str:
    """查询指定城市在指定日期的天气情况（和风天气实时预报，未来 7 天）。

    Args:
        city: 城市名称，如：北京、成都、上海、南京
        date: 日期，可选，缺省为当天；支持 YYYY-MM-DD、今天/明天/后天、8月1日 等写法

    Returns:
        包含天气现象、气温、风力、降水概率、湿度、紫外线、日出日落等信息的字符串。
    """
    target = _parse_date(date)
    print(
        f"[weather_mcp] query_weather(city={city}, date={date or '(默认今天)'} -> {target})"
    )
    try:
        name, _, lat, lon = _city_to_location(city)
        days = _fetch_daily(lat, lon)
        day = next(
            (d for d in days if d.get("forecastStartTime", "")[:10] == target),
            None,
        )
        if day is None:
            if not days:
                return f"{name} 暂无可用的天气数据。"
            start = days[0]["forecastStartTime"][:10]
            end = days[-1]["forecastStartTime"][:10]
            return (
                f"未找到 {name} 在 {target} 的预报数据，"
                f"当前可查询 {start} 至 {end}（未来 7 天）。"
            )
        return _format_day(name, target, day)
    except Exception as exc:
        return f"天气查询失败：{exc}"


if __name__ == "__main__":
    print(f"启动天气 MCP 服务，端口 {_service_conf['port']}")
    server.run(transport="fastapi", host="127.0.0.1", port=_service_conf["port"])
