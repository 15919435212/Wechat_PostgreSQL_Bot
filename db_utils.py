import psycopg2
from psycopg2.extras import RealDictCursor
from config import PG_CONFIG

def get_conn():
    return psycopg2.connect(**PG_CONFIG)

def init_table():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS wechat_articles (
            id SERIAL PRIMARY KEY,
            title TEXT,
            cpname TEXT,
            biz TEXT,
            publish TEXT,
            content TEXT,
            url TEXT UNIQUE,
            dify_document_id TEXT,
            last_synced TIMESTAMP DEFAULT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    conn.commit()
    cur.close()
    conn.close()

def insert_or_update(article):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO wechat_articles (title, cpname, biz, publish, content, url)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (url)
        DO UPDATE SET
            title = EXCLUDED.title,
            cpname = EXCLUDED.cpname,
            biz = EXCLUDED.biz,
            publish = EXCLUDED.publish,
            content = EXCLUDED.content,
            updated_at = CURRENT_TIMESTAMP;
    """, (
        article["title"], article["cpname"], article["biz"],
        article["publish"], article["content"], article["url"]
    ))
    conn.commit()
    cur.close()
    conn.close()

def fetch_unsynced_articles():
    conn = get_conn()
    cur = conn.cursor(cursor_factory=RealDictCursor)
    cur.execute("""
        SELECT * FROM wechat_articles
        WHERE dify_document_id IS NULL
        ORDER BY updated_at DESC;
    """)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows

def update_dify_info(url, document_id):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        UPDATE wechat_articles
        SET dify_document_id = %s, last_synced = NOW()
        WHERE url = %s;
    """, (document_id, url))
    conn.commit()
    cur.close()
    conn.close()
