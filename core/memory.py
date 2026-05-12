# core/memory.py
import json
import os
import hashlib
from datetime import datetime
from typing import Dict, List, Any
from chromadb import PersistentClient
from chromadb.utils import embedding_functions

os.environ['HF_ENDPOINT'] = 'https://hf-mirror.com'

class MemoryManager:
    def __init__(self, user_id: str = "default_user"):
        self.user_id = user_id
        self.db_path = "./memory_data"
        if not os.path.exists(self.db_path):
            os.makedirs(self.db_path)
            
        # 锁定本地 BGE 模型，开启 GPU 加速
        bge_local_path = "/root/rivermind-data/models/bge-small-zh-v1.5"
        self.emb_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=bge_local_path,
            device="cuda" 
        )
        
        self.client = PersistentClient(path=self.db_path)
        self.collection = self.client.get_or_create_collection(
            name="travel_history",
            embedding_function=self.emb_fn
        )

        self.entity_file = os.path.join(self.db_path, "entities.json")
        if not os.path.exists(self.entity_file):
            with open(self.entity_file, 'w') as f: 
                json.dump({}, f)

    def retrieve(self, query: str) -> str:
        """检索记忆：携带时间戳返回"""
        try:
            # 增加阈值或数量限制，拿最近/最相关的 3 条
            results = self.collection.query(query_texts=[query], n_results=3)
            docs = results.get('documents', [[]])[0]
            metas = results.get('metadatas', [[]])[0]
            
            if docs:
                # 将记忆和时间戳组装起来
                history_list = []
                for doc, meta in zip(docs, metas):
                    time_str = meta.get('timestamp', '未知时间')
                    history_list.append(f"[{time_str}] {doc}")
                history_str = "\n".join(history_list)
            else:
                history_str = "无相关历史记录"
        except Exception as e:
            print(f"⚠️ 向量检索异常: {e}")
            history_str = "检索失败"
        
        try:
            with open(self.entity_file, 'r') as f:
                all_entities = json.load(f)
            # 将 JSON 格式化输出，便于大模型阅读
            user_pref_dict = all_entities.get(self.user_id, {})
            user_pref = json.dumps(user_pref_dict, ensure_ascii=False) if user_pref_dict else "暂无偏好记录"
        except:
            user_pref = "暂无偏好记录"
        
        return f"【近期相似历史片段】:\n{history_str}\n\n【长期确定性用户画像】:\n{user_pref}"

    def update_entities(self, new_entities: Dict[str, Any]):
        """
        【核心强化】更新长期实体记忆：强类型约束下的智能追加合并
        确保类似 anchor_pois（必去锚点）这种关键变量始终保持严格的 List 结构并去重
        """
        with open(self.entity_file, 'r') as f:
            data = json.load(f)
            
        user_data = data.setdefault(self.user_id, {})
        
        for key, value in new_entities.items():
            # 过滤掉空值，防止空数据覆盖有效记忆
            if not value:
                continue
                
            if key in user_data:
                existing_val = user_data[key]
                
                # 强类型校验：如果双方都是列表，执行绝对去重合并 (专门服务于 anchor_pois 和 poi_types)
                if isinstance(existing_val, list) and isinstance(value, list):
                    user_data[key] = list(set(existing_val + value))
                
                # 如果新值是列表，但旧值是字符串，将旧值升级为列表后合并
                elif isinstance(value, list) and isinstance(existing_val, str):
                    user_data[key] = list(set([existing_val] + value))
                    
                # 如果双方都是字符串且不相等，用逗号平滑拼接
                elif isinstance(existing_val, str) and isinstance(value, str) and existing_val != value:
                    user_data[key] = f"{existing_val}, {value}"
            else:
                # 首次存入直接赋值
                user_data[key] = value
                
        with open(self.entity_file, 'w') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def add_to_vector_store(self, content: str):
        """存入向量库：使用 MD5 哈希防御重启污染，注入 Timestamp 构建时序感知"""
        if not content or content.strip() == "":
            return
            
        # 使用 MD5 生成稳定的唯一 ID，避免服务重启后产生重复垃圾数据
        doc_id = hashlib.md5(content.encode('utf-8')).hexdigest()
        
        # 获取当前时间
        current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        self.collection.add(
            documents=[content],
            metadatas=[{"timestamp": current_time}], # 注入时间维度
            ids=[doc_id]
        )