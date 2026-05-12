# core/state.py
from typing import Annotated, TypedDict, List, Dict
from langchain_core.messages import BaseMessage
import operator

class TravelAgentState(TypedDict):
    """
    旅游大管家全局状态定义
    采用强类型约束，确保数据在“意图拆解 -> 地理连线 -> 资源调度 -> 骨架生成”全链路中不丢失。
    """
    
    # --- 1. 基础对话与记忆状态 ---
    # 消息列表，使用 operator.add 实现对话历史的自动累加
    messages: Annotated[List[BaseMessage], operator.add]
    # 从向量数据库检索出的历史背景与用户画像
    memory_context: str
    
    # --- 2. 意图解析结果 (Router 产出) ---
    # 目标城市列表（如果是省份，则由地理连线节点降维后填入）
    target_cities: List[str]
    # 出发城市（若用户未提供则设为"未知"）
    origin_city: str
    # 用户明确要求的出发日期（YYYY-MM-DD），用于天气对齐
    start_date: str
    # 游玩总天数
    travel_days: int
    # 游玩月份（如"五月"），用于季节性建议
    travel_month: str
    # 用户指定的特殊需求或必去景点（如："虎跳峡"）
    anchor_pois: List[str]
    # 需求类型（默认包含 ["高分特色美食", "优质住宿"]）
    poi_types: List[str]
    # 任务判定：是否为行程规划任务
    is_planning: bool
    
    # --- 3. 逻辑调度中间态 (Python 计算产出) ---
    # 每日城市分配表：长度等于总天数。例如 3 天游对应 ["昆明", "昆明", "大理"]
    # 该表由 Python 脚本在调度节点根据算法强行生成
    city_allocations: List[str]
    
    # --- 4. 结构化资源缓存 (消灭幻觉的关键容器) ---
    # 天气缓存池：{ "城市名": { "YYYY-MM-DD": "天气与穿搭描述" } }
    # 严格对应日期，无法对齐时由 Python 拦截并填充兜底文案
    weather_cache: Dict[str, Dict[str, str]]
    
    # 实体数据池：{ "城市名": { "hotels": [...], "restaurants": [...], "attractions": [...] } }
    # 将高德 API 数据按类别物理隔离，防止大模型将餐厅当酒店
    poi_cache: Dict[str, Dict[str, List[str]]]
    
    # --- 5. 最终产出 ---
    # 最终生成的 Markdown 格式完整行程方案
    travel_plan: str