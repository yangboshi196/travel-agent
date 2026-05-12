import streamlit as st
from core.agent import app
from langchain_core.messages import HumanMessage, AIMessage

# --- 1. 全局配置 & 自定义 CSS ---
st.set_page_config(page_title="AI 旅游大管家 | 智能行程规划", page_icon="🧭", layout="wide")

# 注入自定义 CSS 来隐藏默认水印，美化气泡和全局 UI
st.markdown("""
<style>
    /* 隐藏顶部菜单和底部 Streamlit 水印 */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    
    /* 侧边栏整体微调 */
    [data-testid="stSidebar"] {
        background-color: #f8f9fa;
        border-right: 1px solid #e0e0e0;
    }
    
    /* 标题渐变色特效 */
    .gradient-text {
        background: linear-gradient(90deg, #1E90FF, #8A2BE2);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        font-size: 2.8rem;
        font-weight: 800;
        margin-bottom: 0.5rem;
    }
    
    /* 聊天区居中优化 */
    .block-container {
        padding-top: 2rem;
        padding-bottom: 2rem;
        max-width: 900px;
    }
</style>
""", unsafe_allow_html=True)

# --- 2. 页面 Header ---
st.markdown('<div class="gradient-text">🧭 AI 旅游行程大管家</div>', unsafe_allow_html=True)
st.caption("⚡ Powered by Qwen2.5-7B × LangGraph × Amap API | 深度消灭幻觉，15秒硬核规划")
st.markdown("---")

# --- 3. 初始化 Session State ---
if "messages" not in st.session_state:
    st.session_state.messages = []
if "target_cities" not in st.session_state:
    st.session_state.target_cities = []
if "travel_days" not in st.session_state:
    st.session_state.travel_days = 0

# --- 4. 侧边栏：Agent 状态控制台 ---
with st.sidebar:
    st.image("https://img.alicdn.com/tfs/TB1WEcLc4D1gK0jSZFsXXbldVXa-400-400.png", width=60) # 放一个小 Logo 增加质感
    st.title("控制台监控")
    
    st.markdown("### 📊 当前解析状态")
    # 使用 metric 组件展示，更有仪表盘的感觉
    col1, col2 = st.columns(2)
    with col1:
        city_count = len(st.session_state.target_cities)
        st.metric(label="目的地数量", value=f"{city_count} 城" if city_count else "--")
    with col2:
        days = st.session_state.travel_days
        st.metric(label="规划天数", value=f"{days} 天" if days else "--")
        
    if st.session_state.target_cities:
        st.info(f"📍 **当前目标**：{', '.join(st.session_state.target_cities)}", icon="🗺️")
    else:
        st.info("📍 **当前目标**：等待输入...", icon="💤")
        
    st.markdown("---")
    
    st.markdown("### ⚙️ 底层架构")
    with st.expander("查看技术栈详情", expanded=False):
        st.markdown("""
        - **大语言模型**: Qwen2.5-7B-Instruct
        - **推理引擎**: SGLang (高吞吐)
        - **工作流引擎**: LangGraph
        - **外部工具**: 高德地图 (天气/交通/门店)
        - **记忆脱水**: ChromaDB 双轨记忆
        """)
        
    st.markdown("---")
    
    # 清空按钮稍微美化一下
    if st.button("🗑️ 抹除全部记忆并重启", use_container_width=True, type="primary"):
        st.session_state.messages = []
        st.session_state.target_cities = []
        st.session_state.travel_days = 0
        st.rerun()

# --- 5. 欢迎页 (空状态) 设计 ---
if not st.session_state.messages:
    st.write("### 欢迎使用！你可以这样试探我的能力：")
    st.write("")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.info("🏔️ **长线连游挑战**\n\n“我5月想去东北玩7天，帮我盘一下行程。”")
    with col2:
        st.success("🍜 **特种兵寻味**\n\n“周末两天去成都，只要本地人去的高分老店！”")
    with col3:
        st.warning("⛱️ **模糊意图解析**\n\n“我下周想去云南玩，主要是吃美食和住好酒店。”")
    st.write("")

# --- 6. 渲染历史对话 ---
for message in st.session_state.messages:
    role = "user" if isinstance(message, HumanMessage) else "assistant"
    avatar = "🧑‍💻" if role == "user" else "🤖"
    with st.chat_message(role, avatar=avatar):
        st.markdown(message.content)

# --- 7. 用户输入交互 ---
if prompt := st.chat_input("输入你的需求（例如：我 明天想去南京玩三天，从长沙出发...）"):
    st.session_state.messages.append(HumanMessage(content=prompt))
    with st.chat_message("user", avatar="🧑‍💻"):
        st.markdown(prompt)

    with st.chat_message("assistant", avatar="🤖"):
        # 使用 status 容器提升用户体验，展示大管家内部流转过程
        with st.status("🚀 引擎点火，大管家正在拆解需求...", expanded=True) as status_box:
            try:
                inputs = {"messages": st.session_state.messages}
                final_response = "抱歉，规划生成失败，请重试。"
                
                # 运行 LangGraph Agent 并捕获中间状态
                for output in app.stream(inputs):
                    for node_name, node_output in output.items():
                        
                        if node_name == "memory_manager":
                            status_box.write("✅ **[Memory]** 提取长期记忆与画像...")
                        
                        elif node_name == "router":
                            cities = node_output.get("target_cities", [])
                            poi = node_output.get("poi_types", [])
                            days = node_output.get("travel_days", 0)
                            
                            # 更新到 session_state 供侧边栏展示
                            st.session_state.target_cities = cities
                            st.session_state.travel_days = days
                            
                            city_show = ", ".join(cities) if cities else "未知"
                            poi_show = ", ".join(poi) if poi else "无"
                            status_box.write(f"✅ **[Router]** 降维解析 | 目标: **{city_show}** ({days}天) | 需求: {poi_show}")
                        
                        elif node_name == "master_planner":
                            status_box.write("✅ **[Skill]** 动态并发拉取多地天气、大交通与高德门店数据...")
                            status_box.write("✅ **[Planner]** 渲染动态骨架，执行物理级幻觉拦截与排版约束...")
                            final_response = node_output.get("travel_plan", final_response)
                        
                        elif node_name == "ask":
                            status_box.write("⚠️ **[Router]** 目的地缺失，触发主动反问机制...")
                            final_response = node_output.get("travel_plan", final_response)
                            
                        elif node_name == "save_memory":
                            status_box.write("✅ **[Memory]** 对抗记忆污染，执行偏好脱水与长效存储...")

                status_box.update(label="✨ 行程演算完成！已为你呈上旅游攻略。", state="complete", expanded=False)
                st.markdown(final_response)
                st.session_state.messages.append(AIMessage(content=final_response))
                
            except Exception as e:
                status_box.update(label="⚠️ 系统异常", state="error")
                st.error(f"发生致命错误：{str(e)}")

# 重新运行刷新侧边栏的数据展示
st.rerun() if 'rerun_needed' in st.session_state else None