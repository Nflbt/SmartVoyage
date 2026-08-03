"""
需求：管理SmartVoyage项目的配置信息，包括大模型、数据库、日志等配置
思路步骤：
1. 定义项目根目录路径
2. 设置环境变量（生产/测试/开发/预生产）
3. 创建Config类管理所有配置项
4. 配置大模型参数（API地址、密钥、模型名称）
5. 配置数据库参数（主机、用户名、密码、数据库名）
6. 配置日志文件路径
7. 配置票务查询接口地址
8. 配置意图映射字典
9. 实现根据环境获取不同数据库配置的方法
"""

import os

# 项目根目录
project_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")

# 生产环境
# env = "prod"
# 测试环境
env = "test"
# 开发环境
# env = "dev"
# 预生产环境
# env = "pre_prod"


# 定义配置文件
class Config:
    def __init__(self):
        # 大模型配置
        # TODO: 需要修改成自己的API Key,此处是从环境变量中读取的，可以直接把KEY写成字符串
        # self.base_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"
        # self.api_key = os.getenv("DASHSCOPE_API_KEY")
        # self.model_name = "qwen3.7-plus"
        self.base_url = "https://api.deepseek.com"
        self.api_key = os.getenv("DEEPSEEK_API_KEY")
        self.model_name = "deepseek-v4-flash"

        # 数据库配置
        # TODO: 需要修改成自己的数据库配置
        self.host = "localhost"
        self.user = "root"
        self.password = "root"  # 不是root
        self.database = "travel_rag"

        # 日志配置
        self.log_file = os.path.join(project_root, "logs", "logs/app.log")

        # # 票务查询的12306接口地址
        # self.url_123 = ""

        # 路由：意图和对应的Agent的对应关系
        self.intent = {
            "weather": "WeatherQueryAssistant",
            "flight": "TicketAssistant",
            "train": "TicketAssistant",
            "concert": "TicketAssistant",
            "order": "TicketAssistant",
            "car_rental": "TripAssistant",
            "tour_group": "TripAssistant",
            "insurance": "TripAssistant",
            "trip_order": "TripAssistant",
        }

        self.temperature = 0.1

        # 天气数据源配置
        # 默认："database"，手动启动爬虫
        # 可选值："database"（从数据库获取） / "api"（直接从和风API获取）
        self.weather_source = "api"

        # 和风天气 API 配置（X-QW-Api-Key 认证）
        self.weather_api_key = "WEATHER_API_KEY_FROM_ENV"
        self.weather_base_url = "https://n44ewvaq98.re.qweatherapi.com"
        self.weather_api_host = "n44ewvaq98.re.qweatherapi.com"
        self.weather_timezone = "Asia/Shanghai"

        # 天气监控城市列表（城市名 -> 城市代码）
        self.weather_city_codes = {
            "北京": "101010100",
            "成都": "101270101",
            "上海": "101020100",
            "南京": "101190101",
        }

        # 天气定时更新调度时间（北京时间）
        self.weather_schedule_time = "01:00"

        # Milvus 向量数据库配置
        self.milvus_host = "localhost"
        self.milvus_port = 19530
        self.tour_group_collection = "tour_groups"

        # Qwen Embedding API 配置（DashScope，与 DeepSeek LLM 密钥分离）
        # TODO: 需要配置自己的 DashScope API Key
        self.embedding_url = (
            "https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings"
        )
        self.embedding_api_key = os.getenv("DASHSCOPE_API_KEY")
        self.embedding_model = "qwen3.7-text-embedding"
        self.embedding_dim = 1024

        # ===== 旅游智能体 MVP 配置 =====
        # MCP 服务：每个服务一个文件，独立 HTTP 端口
        self.mcp_servers = {
            "weather": {
                "url": "http://127.0.0.1:5001",
                "file": "weather_mcp.py",
                "port": 5001,
            },
            "ticket": {
                "url": "http://127.0.0.1:5002",
                "file": "ticket_mcp.py",
                "port": 5002,
            },
            "travel": {
                "url": "http://127.0.0.1:5003",
                "file": "travel_mcp.py",
                "port": 5003,
            },
        }

        # Web 服务配置
        self.web_host = "127.0.0.1"
        self.web_port = 8000

        # LLM 流式输出与 ReAct 最大迭代次数
        self.llm_streaming = True
        self.llm_max_iterations = 6
        # DeepSeek 思考模式：官方文档 https://api-docs.deepseek.com/zh-cn/guides/thinking_mode
        # {"type": "disabled"} 关闭思考模式（减少延迟）；若需开启可改为 {"type": "enabled"}
        self.llm_extra_body = {"thinking": {"type": "disabled"}}

    # 预留：按环境切换数据库配置（当前默认使用上方单环境配置）
    # def get_mysql_config(self, env):
    #     """
    #     通过不同的环境获取不同的数据库配置
    #     :return:
    #     """
    #     if env == "prod":
    #         self.host = "localhost"
    #         self.user = "root"
    #         self.password = "root"
    #         self.database = "travel_rag"
    #     elif env == "dev":
    #         self.host = "localhost1"
    #         self.user = "root1"
    #         self.password = "root1"
    #         self.database = "travel_rag"
    #     elif env == "test":
    #         self.host = "localhost2"
    #         self.user = "root2"
    #         self.password = "root2"
    #         self.database = "travel_rag"
    #     else:
    #         self.host = "localhost3"
    #         self.user = "root3"
    #         self.password = "root3"
    #         self.database = "travel_rag"
    #     return self.host, self.user, self.password, self.database


if __name__ == "__main__":
    conf = Config()
    print(conf.log_file)
    print(conf.model_name, conf.base_url)
    print(conf.embedding_url, bool(conf.embedding_api_key))
