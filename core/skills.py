# core/skills.py
import requests
import time
from typing import Dict, List, Optional, Any

AMAP_KEY = os.getenv("AMAP_KEY", "在此输入你的Key")

def get_adcode_and_location(city_name: str):
    """辅助函数：通过城市名获取 adcode 和 经纬度"""
    try:
        url = "https://restapi.amap.com/v3/geocode/geo"
        res = requests.get(url, params={"address": city_name, "key": AMAP_KEY}, timeout=3).json()
        if res.get('status') == '1' and res.get('geocodes'):
            geo = res['geocodes'][0]
            return geo['adcode'], geo['location']
    except:
        return None, None

def fetch_weather_skill(city_name: str) -> Dict[str, str]:
    """
    返回严格的时间戳字典，支持外层的时间轴交叉校验
    返回示例: {"2026-05-01": "晴 (12~24℃)", "2026-05-02": "多云 (15~28℃)"}
    """
    weather_dict = {}
    max_retries = 2
    for attempt in range(max_retries):
        try:
            adcode, _ = get_adcode_and_location(city_name)
            if not adcode: break
            
            url = "https://restapi.amap.com/v3/weather/weatherInfo"
            params = {"city": adcode, "key": AMAP_KEY, "extensions": "all"}
            w_res = requests.get(url, params=params, timeout=3).json()
            
            if w_res.get('status') == '1' and w_res.get('forecasts'):
                forecasts = w_res['forecasts'][0]['casts']
                for day in forecasts:
                    # 将日期作为 Key，天气描述作为 Value
                    weather_dict[day['date']] = f"{day['dayweather']} ({day['nighttemp']}~{day['daytemp']}℃)"
                return weather_dict
        except Exception:
            time.sleep(1)
            
    return weather_dict

def fetch_traffic_skill(origin: str, dest: str) -> Dict[str, Any]:
    """
    确保返回文案包含取整后的距离数字
    """
    fallback_res = {"distance_km": 9999, "desc": f"已记录从{origin}到{dest}的行程。长假期间建议提前预订车票/机票。"}
    
    try:
        _, origin_loc = get_adcode_and_location(origin)
        _, dest_loc = get_adcode_and_location(dest)
        
        if not origin_loc or not dest_loc:
            return fallback_res

        url = "https://restapi.amap.com/v3/direction/driving"
        params = {
            "origin": origin_loc,
            "destination": dest_loc,
            "key": AMAP_KEY,
        }
        res = requests.get(url, params=params, timeout=3).json()
        
        if res.get('status') == '1' and res.get('route'):
            #  距离取整
            dist_km = int(int(res['route']['paths'][0]['distance']) / 1000)
            time_hours = int(res['route']['paths'][0]['duration']) / 3600
            
            # 显式在描述中加入距离数字
            return {
                "distance_km": dist_km,
                "desc": f"两地距离约 {dist_km} 公里。建议乘坐高铁或飞机，预计交通耗时约 {time_hours:.1f} 小时。"
            }
    except:
        pass
        
    return fallback_res
    
def fetch_category_pois(city: str, category_type: str, limit: int = 5) -> List[str]:
    """
    扩大抓取量 + 严格黑名单 + 品牌去重（防止连锁店霸榜）
    """
    type_mapping = {
        "hotels": "住宿服务",
        "restaurants": "餐饮服务",
        "attractions": "风景名胜"
    }
    amap_types = type_mapping.get(category_type, "风景名胜|餐饮服务|住宿服务")
    
    # 餐饮黑名单：排除非正餐类
    restaurant_blacklist = [
        "咖啡", "茶", "甜", "烘焙", "冷饮", "酒吧", "糕", "KTV", "网咖", "星巴克", "瑞幸", "奶茶", 
        "酒店", "宾馆", "大厦", "国际", "会展", "饭店", "山庄", "度假", "香格里拉", "希尔顿", "万豪", "洲际",
        "宜家", "IKEA", "食堂", "快餐", "麦当劳", "肯德基"
    ]
    
    try:
        url = "https://restapi.amap.com/v3/place/text"
        params = {
            "city": city,
            "types": amap_types,
            "key": AMAP_KEY,
            "offset": 30,  # 抓取30个作为原始池，保证去重后依然够用
            "page": 1,
            "sortrule": "weight"
        }
        res = requests.get(url, params=params, timeout=3).json()
        
        if res.get('status') == '1' and res.get('pois'):
            pois = res['pois']
            clean_pois = []
            seen_brands = set()  # 用于存储已提取的品牌基因
            
            for p in pois:
                name = p['name']
                # 1. 过滤装修/关闭等脏数据
                if "(装修中)" in name or "(已关闭)" in name or "(停业)" in name:
                    continue
                
                # 2. 餐饮类的专属过滤：黑名单 + 品牌去重
                if category_type == "restaurants":
                    # 黑名单过滤
                    if any(bad_word in name for bad_word in restaurant_blacklist):
                        continue
                    
                    # 品牌去重逻辑：提取前3个字作为基因
                    # 先去掉括号里的分店名，再去掉“总店”字样
                    base_name = name.split('(')[0].replace("总店", "").strip()
                    brand_gene = base_name[:3] 
                    
                    if brand_gene in seen_brands:
                        continue # 如果品牌已存在，直接跳过分店
                    
                    seen_brands.add(brand_gene) # 记录新品牌
                        
                clean_pois.append(f"📍{name} ({p.get('address','具体地址详见地图')})")
                
                # 收集够了就提前退出
                if len(clean_pois) >= limit:
                    break
                    
            if clean_pois:
                return clean_pois
            
        return [f"在{city}未能检索到优质的{category_type}推荐。"]
    except:
        return [f"检索{city}的{category_type}数据时发生异常。"]