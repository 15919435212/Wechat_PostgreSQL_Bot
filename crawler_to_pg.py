import os
import re
import time
import random
import psycopg2
from datetime import datetime, timedelta
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException
from apscheduler.schedulers.blocking import BlockingScheduler
import config

SEARCH_URL = "https://weixin.sogou.com/weixin"

# ================= PostgreSQL 连接 =================
def get_conn():
    return psycopg2.connect(
        host="localhost",
        port=5432,
        dbname="postgres",
        user="postgres",
        password="admin123"
    )

def save_article_pg(article):
    """插入文章到 PostgreSQL"""
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS wechat_articles (
            id SERIAL PRIMARY KEY,
            title TEXT,
            cpname TEXT,
            biz TEXT,
            publish DATE,
            content TEXT,
            url TEXT UNIQUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()

    try:
        cur.execute("""
            INSERT INTO wechat_articles (title, cpname, biz, publish, content, url)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (url) DO UPDATE
            SET title = EXCLUDED.title,
                cpname = EXCLUDED.cpname,
                biz = EXCLUDED.biz,
                publish = EXCLUDED.publish,
                content = EXCLUDED.content
        """, (
            article["title"], article["cpname"], article["biz"],
            article["publish"], article["content"], article["url"]
        ))
        conn.commit()
        print(f"✅ 写入数据库成功: {article['title']}")
        return True
    except Exception as e:
        print(f"⚠️ 写入数据库失败: {e}")
        conn.rollback()
        return False
    finally:
        cur.close()
        conn.close()

# ================= WebDriver 初始化 =================
def make_driver():
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1920,1080")
    options.add_argument("--remote-debugging-port=9222")
    options.add_argument(
        "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/116.0.0.0 Safari/537.36"
    )
    prefs = {"profile.managed_default_content_settings.images": 1}
    options.add_experimental_option("prefs", prefs)
    driver = webdriver.Chrome(options=options)
    driver.set_page_load_timeout(20)
    return driver

# ================= 时间解析 =================
def parse_publish_time(raw_time: str):
    if not raw_time:
        return None
    raw_time = raw_time.strip()
    if raw_time.startswith("昨天"):
        return (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    if raw_time.startswith("今天"):
        return datetime.now().strftime("%Y-%m-%d")
    m = re.match(r'^\d{1,2}-\d{1,2}$', raw_time)
    if m:
        return f"{datetime.now().year}-{raw_time}"
    m2 = re.match(r'^\d{1,2}月\d{1,2}日$', raw_time)
    if m2:
        mm = raw_time.replace("月", "-").replace("日", "")
        return f"{datetime.now().year}-{mm}"
    return raw_time

# ================= 文章解析 =================
def parse_article(driver, url, title=None, max_retry=3):
    for attempt in range(max_retry):
        try:
            driver.get(url)
            WebDriverWait(driver, 12).until(
                EC.presence_of_element_located((By.ID, "js_content"))
            )
            time.sleep(random.uniform(0.5, 1.5))
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight * 0.5);")
            time.sleep(random.uniform(0.5, 1.5))

            if "wappoc_appmsgcaptcha" in driver.current_url:
                print(f"⚠️ 遇到验证码页面，跳过文章 {title}")
                return None

            soup = BeautifulSoup(driver.page_source, "lxml")
            content_div = soup.select_one("div#js_content")
            if not content_div:
                continue
            content_text = content_div.get_text(separator="\n", strip=True)

            cpname = soup.select_one("#js_name").get_text(strip=True) if soup.select_one("#js_name") else ""
            publish = soup.select_one("#publish_time").get_text(strip=True) if soup.select_one("#publish_time") else ""
            publish = parse_publish_time(publish)

            match_biz = re.search(r'var\s+biz\s*=\s*"([^"]+)"', driver.page_source)
            biz = match_biz.group(1) if match_biz else None

            canonical = soup.select_one("link[rel='canonical']")
            real_url = canonical["href"] if canonical and canonical.get("href") else url

            return {
                "title": title,
                "cpname": cpname,
                "biz": biz,
                "publish": publish,
                "content": content_text,
                "url": real_url
            }

        except TimeoutException:
            print(f"超时错误：解析文章 {url} 重试 {attempt+1}/{max_retry}")
            time.sleep(random.uniform(1.0, 2.0))
        except Exception as e:
            print(f"解析文章错误 {url}: {e}")
            time.sleep(random.uniform(1.5, 3.0))
    return None

# ================= 爬取流程 =================
def run_once(keyword="卫星", max_pages=10):
    driver = make_driver()
    results = []

    try:
        base_url = f"https://weixin.sogou.com/weixin?type=2&query={keyword}"

        for page in range(1, max_pages + 1):
            url = f"{base_url}&page={page}"
            print(f"\n🔍 抓取关键词 '{keyword}' 第 {page} 页 -> {url}")

            driver.get(url)
            try:
                WebDriverWait(driver, 8).until(
                    EC.presence_of_all_elements_located((By.CSS_SELECTOR, "a[uigs^='article_title']"))
                )
            except TimeoutException:
                print(f"第 {page} 页加载失败，停止该关键词抓取")
                break

            elements = driver.find_elements(By.CSS_SELECTOR, "a[uigs^='article_title']")
            links = [(el.get_attribute("href"), el.text.strip()) for el in elements if el.get_attribute("href")]

            if not links:
                print("未找到文章链接，停止抓取")
                break

            for href, title in links:
                article = parse_article(driver, urljoin("https://weixin.sogou.com", href), title)
                if article and article.get("content"):
                    if save_article_pg(article):
                        results.append(article)
                else:
                    print(f"抓取失败：{title}")

            time.sleep(random.uniform(2, 4))

    finally:
        driver.quit()
    return results

# ================= 定时任务 =================
def scheduled_task():
    print("⏰ 定时任务启动")
    for kw in config.CRAWL_KEYWORDS:
        run_once(keyword=kw, max_pages=config.CRAWL_PAGES)

# ================= 主程序 =================
if __name__ == "__main__":
    scheduled_task()

    scheduler = BlockingScheduler()
    scheduler.add_job(
        scheduled_task,
        'interval',
        hours=config.CRAWL_INTERVAL_HOURS,
        id="crawl_job",
        coalesce=True,
        max_instances=1
    )
    print(f"✅ 定时任务已启动，每 {config.CRAWL_INTERVAL_HOURS} 小时执行一次")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print("爬虫停止")
