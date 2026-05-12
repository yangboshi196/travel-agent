# core/agent.py
import json
import datetime
import math
import re
import concurrent.futures
from typing import Literal
from langgraph.graph import StateGraph, END
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage

from core.state import TravelAgentState
from core.memory import MemoryManager
from core.skills import fetch_weather_skill, fetch_traffic_skill, fetch_category_pois

# --- 初始化 ---
llm = ChatOpenAI(
    model="Qwen2.5-7B-Instruct",
    openai_api_key="sk-travel-agent-2024", 
    openai_api_base="http://localhost:8000/v1",
    temperature=0.7
)
memory_manager = MemoryManager()

# ==========================================
# 1. 节点定义
# ==========================================

def memory_management_node(state: TravelAgentState):
    """提取长期记忆"""
    print(" [Memory] 检索历史背景与用户画像...")
    last_query = state["messages"][-1].content if state["messages"] else ""
    context = memory_manager.retrieve(last_query)
    return {"memory_context": context}

def router_node(state: TravelAgentState):
    """
    【精密的意图拆解中心 - 引入锚点与泛地域标记】
    """
    print(" [Router] 正在进行用户意图拆解...")
    user_query = state['messages'][-1].content
    current_date = datetime.datetime.now().strftime("%Y-%m-%d")
    
    prompt = f"""你是一个顶级的需求拆解专家。请仔细分析用户输入，提取信息并严格输出 JSON。
    今天是：{current_date}。用户输入: "{user_query}"
    
    【核心拆解铁律】：
    1. 泛地域标记：如果用户想去的是一个【省份】或【大区】（如：云南、东北、川西），请在 target_cities 中输出 ["@REGION:省份名"]。若是具体城市，则正常输出 ["昆明", "大理"]。
    
    【输出字段要求】：
    1. origin_city: 提到的出发城市。若未提及，输出 "未知"。
    2. target_cities: 字符串列表。严格执行上述标记算法。若无输出 []。
    3. start_date: 字符串。推算出的出发绝对日期(YYYY-MM-DD)。若未提及，默认输出今天的日期 "{current_date}"。
    4. travel_days: 整数。提取游玩天数。若未提及，默认输出 3。
    5. travel_month: 字符串。出行月份。若未提及，输出 "当季"。
    6. anchor_pois: 字符串列表。提取用户【明确指名道姓】一定要去的景点或要求（如"虎跳峡", "玉龙雪山"）。若无输出 []。
    7. is_planning: 布尔值 (true/false)。
    8. poi_types: 字符串列表。提取食宿需求，默认必须包含 ["特色美食", "优质住宿"]。
    """
    
    response = llm.invoke(prompt)
    try:
        clean_content = response.content.replace("```json", "").replace("```", "").strip()
        data = json.loads(clean_content)
        origin_city = data.get("origin_city", "未知")
        target_cities = data.get("target_cities", [])
        start_date = data.get("start_date", current_date)
        travel_days = data.get("travel_days", 3)
        travel_month = data.get("travel_month", "当季")
        anchor_pois = data.get("anchor_pois", [])
        is_planning = data.get("is_planning", True)
        poi_types = data.get("poi_types", ["特色美食", "优质住宿"])
            
    except Exception as e:
        print(f"解析异常: {e}")
        origin_city, target_cities, start_date, travel_days, travel_month, anchor_pois, is_planning, poi_types = "未知", [], current_date, 3, "当季", [], True, ["特色美食", "优质住宿"]

    if target_cities and not target_cities[0].startswith("@REGION:"):
        memory_manager.update_entities({"last_mentioned_city": target_cities[0], "anchor_pois": anchor_pois})

    print(f"   => [拆解结果] 出发:{origin_city} | 目的:{target_cities} | 锚点:{anchor_pois} | 启程:{start_date}")
    return {
        "origin_city": origin_city,
        "target_cities": target_cities,
        "start_date": start_date,
        "travel_days": travel_days,
        "travel_month": travel_month,
        "anchor_pois": anchor_pois,
        "is_planning": is_planning,
        "poi_types": poi_types
    }

def geo_planner_node(state: TravelAgentState):
    """
    【GIS 地理节点 - 解决无脑大环线】
    """
    print("🌍 [Geo Planner] 触发泛地域路由，计算最优地理拓扑连线...")
    region = state["target_cities"][0].replace("@REGION:", "")
    days = state.get("travel_days", 3)
    anchor = state.get("anchor_pois", [])
    
    # 核心算法：体力阈值管控 (平均 1.5 天一个城市，封顶 4-5 个)
    max_cities_allowed = 4
    city_count = min(math.ceil(days / 1.5), max_cities_allowed)
    
    anchor_str = f"行程必须包含 {', '.join(anchor)} 所在的城市。" if anchor else ""
    
    prompt = f"""你是一个顶尖的中国地理与测绘专家。
    任务：用户要去【{region}】游玩 {days} 天。基于体力阈值，你只能挑选 {city_count} 个地级市。
    约束：
    1. {anchor_str}
    2. 这 {city_count} 个城市在真实地图上必须连成一条顺畅的高铁/自驾单向线，绝对禁止路线折返！
    3. 必须以该省最大交通枢纽（如省会）为起点。
    
    请只输出一个 JSON 格式的字符串数组，不要任何废话。
    示例：["昆明", "大理", "丽江"]
    """
    
    try:
        res = llm.invoke(prompt).content
        clean_res = re.search(r'\[.*\]', res, re.DOTALL).group()
        computed_cities = json.loads(clean_res)
    except:
        
        computed_cities = [f"{region}核心区"]
        
    print(f"   => [GIS 解码] {region} {days}天 -> 降维城市群: {computed_cities}")
    return {"target_cities": computed_cities}

def master_planner_node(state: TravelAgentState):
    """
    【大管家节点 - 物理隔离 + 绝对时间轴 + 并发加载】
    """
    target_cities = state.get("target_cities", [])
    origin_city = state.get("origin_city", "未知")
    start_date_str = state.get("start_date", datetime.datetime.now().strftime("%Y-%m-%d"))
    travel_days = state.get("travel_days", 3)
    
    city_count = len(target_cities) if target_cities else 1
    
    # ==========================================
    #  Python 天数均摊算法 (divmod)
    # 解决 15天游分配 4 个城市时的平滑度问题
    # ==========================================
    city_allocations = []
    if target_cities:
        base_days = travel_days // city_count
        remainder = travel_days % city_count
        for i in range(city_count):
            alloc = base_days + (1 if i < remainder else 0)
            city_allocations.extend([target_cities[i]] * alloc)
    else:
        city_allocations = ["未知"] * travel_days
        
    print(f"🗺️ [Planner] 算力排期完成: {city_allocations}")

    # ==========================================
    # 🌟并发分类抓取构建全局缓存
    # ==========================================
    weather_cache = {}
    poi_cache = {}
    
    # 动态预估每个城市需要的资源量 (天数越多，抓得越多)
    def fetch_all_data(city):
        city_days = city_allocations.count(city)
        w = fetch_weather_skill(city)
        h = fetch_category_pois(city, "hotels", limit=max(2, city_days))
        r = fetch_category_pois(city, "restaurants", limit=city_days * 2 + 1)
        a = fetch_category_pois(city, "attractions", limit=city_days * 2)
        return city, w, {"hotels": h, "restaurants": r, "attractions": a}

    print("🌐 [Skill] 正在高并发拉取时空数据与物理实体...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        for city, w, p in executor.map(fetch_all_data, list(set(target_cities))):
            weather_cache[city] = w
            poi_cache[city] = p

    # 大交通拦截校验
    first_city = target_cities[0] if target_cities else "未知"
    traffic_info = fetch_traffic_skill(origin_city, first_city) if origin_city != "未知" else {"distance_km": 9999, "desc": "暂缺大交通数据"}

    # ==========================================
    # 绝对时间轴对齐 & 骨架渲染
    # ==========================================
    start_date_obj = datetime.datetime.strptime(start_date_str, "%Y-%m-%d")
    dynamic_skeleton = ""
    
    for i in range(travel_days):
        assigned_city = city_allocations[i]
        curr_date = (start_date_obj + datetime.timedelta(days=i)).strftime("%Y-%m-%d")
        
        # --- 1. 城际跃迁检测 ---
        transit_str = ""
        if i > 0 and city_allocations[i] != city_allocations[i-1]:
            prev_city = city_allocations[i-1]
            t_info = fetch_traffic_skill(prev_city, assigned_city)
            transit_str = f"\n> 🚄 **【城际转移】**：由 {prev_city} 前往 {assigned_city} ({t_info['desc']})\n"

        # --- 2. 天气时序对齐拦截 ---
        daily_weather = weather_cache.get(assigned_city, {}).get(curr_date)
        if not daily_weather:
            daily_weather = "【暂无预报】该日期已超出气象台准确预测范围，建议参考往年同期气候穿搭。"

# --- 3. POI 物理级发牌 (消耗式提取，绝不重复) ---
        def safe_pop_poi(c_name, cat):
            pool = poi_cache.get(c_name, {}).get(cat, [])
            return pool.pop(0) if pool else f"【暂无独立{cat}推荐，请自主探索周边】"
            
        hotel = safe_pop_poi(assigned_city, "hotels")
        lunch = safe_pop_poi(assigned_city, "restaurants")
        dinner = safe_pop_poi(assigned_city, "restaurants")
        
      
      # --- 智能后置约束 ---
        # 如果没有抓到餐厅，就不要生成“必点什么”的坑位，防止大模型隔空捏造
        lunch_suffix = " - 💡本地人推荐：[结合餐厅名字推测一道必点菜，如餐厅名无明显特征则推荐当地名菜]" if "暂无" not in lunch else ""
        dinner_suffix = " - 💡老炮儿推荐：[结合餐厅名字给出一个值得去的理由，绝不能生搬硬套]" if "暂无" not in dinner else ""
        hotel_suffix = "" if "暂无" not in hotel else "（无具体推荐，请结合行程就近选择）"
        
        # 判断是否是行程最后一天
        is_last_day = (i == travel_days - 1)
        
        # --- 拼装绝对不可篡改的骨架 ---
        # 1. 这是每一天都共有的前半段（标题、天气、上午、午餐）
        dynamic_skeleton += f"### Day {i+1}：{assigned_city} ({curr_date}){transit_str}\n"
        dynamic_skeleton += f"- **☁️ 今日天气**：{daily_weather}\n"
        dynamic_skeleton += f"- **上午**：[景点名称] - 📸看点：[结合真实特征的绝美描述]\n"
        dynamic_skeleton += f"- **午餐**：{lunch}{lunch_suffix}\n"

        # 2. 这是产生分歧的后半段
        if is_last_day:
            # 最后一天，只安排下午的收尾和返程（直接砍掉晚餐和住宿）
            dynamic_skeleton += f"- **下午**：[景点/伴手礼采购] - 📈 准备返程，结束愉快的旅途。\n\n"
        else:
            # 非最后一天，安排完整的下半场
            dynamic_skeleton += f"- **下午**：[景点名称] - 📸看点：[结合真实特征的绝美描述]\n"
            dynamic_skeleton += f"- **晚餐**：{dinner}{dinner_suffix}\n"
            dynamic_skeleton += f"- **住宿**：{hotel}{hotel_suffix}\n\n"
    # 大交通护栏
    traffic_rule = ""
    if traffic_info["distance_km"] < 300:
        traffic_rule = f"【大交通常识】：从{origin_city}到{first_city}距离仅{traffic_info['distance_km']}km，绝对禁止推荐飞机！首选高铁或自驾。"
    elif traffic_info["distance_km"] > 800:
        traffic_rule = f"【大交通常识】：距离极远({traffic_info['distance_km']}km)，必须首推飞机直达！"

    # 兜底开场
    greeting_placeholder = "(在这里写下老炮儿风格的热情开场白)" if origin_city != "未知" else "(在这里热情追问用户的出发城市，以便补全交通方案)"

    final_prompt = f"""你是一个极其硬核的高级旅游管家。以下是一份由后台系统深度演算生成的【物理级锁死骨架】。
    
    【核心任务】
    你只能作为一个“文字润色员”，在骨架中的 `[...]` 括号处填入生动、专业的描述。
    
    【强制工作铁律（绝不可违背）】：
    1. 【绝对忠诚】：骨架中已标明的日期、天气、餐厅、住宿和城际转移，**连一个标点符号都不准改**！严禁替换后台分配给你的 POI 数据！
    2. {traffic_rule}
    3. 【排版纯净】：最后输出时，请原样呈现填充后的 Markdown，不要输出任何如“遵命、已严格填充”等后台废话。
    
    【后台锁死的行程骨架】：
    {greeting_placeholder}
    # 🗺️ 专属 {travel_days} 日深度游规划
    
    ## 🎒 行前准备 
    - **大交通**：[结合测算规则，推荐高铁/飞机最优解]
    - **季节限定**：[结合月份给出当季限定美景]
    
    ## 🗓️ 详细深度行程
    
{dynamic_skeleton}
    
    > 💡 老炮儿防坑指南
    [列出 3 条真实的避雷建议]
    """
    
    response = llm.invoke([SystemMessage(content=final_prompt), state["messages"][-1]], max_tokens=4096)
    
    # 状态更新并返回
    return {"travel_plan": response.content, "city_allocations": city_allocations, "weather_cache": weather_cache, "poi_cache": poi_cache}

def ask_node(state: TravelAgentState):
    """主动问询节点（兜底）"""
    print("❓ [Inquiry] 关键信息缺失，正在生成追问...")
    prompt = "用户想要咨询旅游，但完全没有说明具体去哪个省份或城市。请礼貌、简短地询问用户想去哪里游玩。"
    response = llm.invoke(prompt)
    return {"travel_plan": response.content}

def save_memory_node(state: TravelAgentState):
    """持久化记忆（防污染升级版）"""
    user_msg = state["messages"][-1].content
    ai_res = state.get("travel_plan", "")
    
    summary_prompt = f"""你是一个冷静客观的记忆提炼员。
    【用户原始输入】："{user_msg}"
    【AI生成的攻略摘要】："{ai_res[:800]}"
    
    【强制工作铁律】：
    你【只能】从“用户原始输入”中提取偏好信息。绝对禁止把“AI生成的攻略摘要”里的系统推荐当作用户的意图存入记忆！
    请输出100字以内的客观事实陈述："""
    
    summary_res = llm.invoke(summary_prompt).content
    print(f"💾 [Memory] 提炼记忆：{summary_res}")
    memory_manager.add_to_vector_store(summary_res)
    return state

# ==========================================
# 2. 极简条件路由
# ==========================================

def route_to_next(state: TravelAgentState) -> Literal["geo_planner", "master_planner", "ask", "__end__"]:
    target_cities = state.get("target_cities", [])
    
    if not target_cities:
        return "ask"
    
    # 拦截标记，触发 GIS 降维
    if target_cities[0].startswith("@REGION:"):
        return "geo_planner"
        
    return "master_planner"

# ==========================================
# 3. 编排工作流
# ==========================================

workflow = StateGraph(TravelAgentState)

workflow.add_node("memory_manager", memory_management_node)
workflow.add_node("router", router_node)
workflow.add_node("geo_planner", geo_planner_node)
workflow.add_node("master_planner", master_planner_node)
workflow.add_node("ask", ask_node)
workflow.add_node("save_memory", save_memory_node)

workflow.set_entry_point("memory_manager")
workflow.add_edge("memory_manager", "router")

workflow.add_conditional_edges(
    "router", 
    route_to_next,
    {
        "geo_planner": "geo_planner",
        "master_planner": "master_planner",
        "ask": "ask",
        "__end__": END
    }
)

# 确保 GIS 降维后交还给大管家调度资源
workflow.add_edge("geo_planner", "master_planner")
workflow.add_edge("ask", "save_memory")
workflow.add_edge("master_planner", "save_memory")
workflow.add_edge("save_memory", END)

app = workflow.compile()