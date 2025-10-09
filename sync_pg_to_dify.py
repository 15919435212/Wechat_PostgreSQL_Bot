import requests
from db_utils import fetch_unsynced_articles, update_dify_info
from config import DIFY_API_KEY, DATASET_ID

def push_to_dify(article):
    headers = {
        "Authorization": f"Bearer {DIFY_API_KEY}",
        "Content-Type": "application/json"
    }
    data = {
        "name": article["title"],
        "text": (
            f"标题: {article['title']}\n"
            f"公众号: {article['cpname']}\n"
            f"Biz: {article['biz']}\n"
            f"发布日期: {article['publish']}\n"
            f"URL: {article['url']}\n\n"
            f"{article['content']}"
        ),
        "indexing_technique": "high_quality",
        "process_rule": {"mode": "automatic"}
    }

    resp = requests.post(
        f"https://api.dify.ai/v1/datasets/{DATASET_ID}/document/create-by-text",
        headers=headers, json=data
    )

    if resp.status_code == 200:
        doc_id = resp.json().get("document", {}).get("id")
        update_dify_info(article["url"], doc_id)
        print(f" 同步成功: {article['title']} ({doc_id})")
    else:
        print(f" 同步失败: {article['title']} | {resp.text}")

def sync_to_dify():
    unsynced = fetch_unsynced_articles()
    print(f" 待同步文章数量: {len(unsynced)}")
    for article in unsynced:
        push_to_dify(article)
