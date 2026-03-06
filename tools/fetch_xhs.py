import asyncio
from playwright.async_api import async_playwright
import time
import os
import random
import re

# 候选关键词
CANDIDATES = [
    "小说热门梗", "虐文推荐", "追妻火葬场", "破镜重圆", "双强小说", 
    "真假千金", "娱乐圈文", "无限流小说", "高干文", "种田文"
]

async def get_keywords():
    print("\n--- 关键词选择 ---")
    for i, kw in enumerate(CANDIDATES):
        print(f"{i+1}. {kw}")
    print("------------------")
    print("💡 您可以输入序号（如 1,3），也可以直接输入自定义关键词（如 双女主,生子）")
    
    user_input = input("请输入：")
    
    keywords = []
    if user_input.strip():
        # DEBUG: 打印原始输入的内部表示，查看是否有特殊字符
        print(f"🔍 DEBUG: 接收到的原始输入: {repr(user_input)}")

        # 使用正则分割：匹配 逗号(中英)、顿号、斜杠、竖线、空白字符
        parts = re.split(r'[,\s，、/|]+', user_input.strip())
        # 去除空字符串
        parts = [p for p in parts if p]
        
        print(f"🔍 解析后的片段列表：{parts}")

        final_keywords = []
        
        # 判断逻辑：如果全部是数字，且数字都在有效范围内，才当做序号
        # 否则，全部当做普通关键词处理（哪怕包含数字）
        is_all_valid_indices = True
        temp_indices = []
        
        for p in parts:
            if not p.isdigit():
                is_all_valid_indices = False
                break
            idx = int(p) - 1
            if idx < 0 or idx >= len(CANDIDATES):
                is_all_valid_indices = False
                break
            temp_indices.append(idx)
            
        if is_all_valid_indices and temp_indices:
            print("💡 识别为纯序号模式")
            final_keywords = [CANDIDATES[i] for i in temp_indices]
        else:
            print("💡 识别为自定义关键词模式")
            final_keywords = parts

        # 保持顺序去重
        seen = set()
        keywords = []
        for k in final_keywords:
            if k not in seen:
                seen.add(k)
                keywords.append(k)
    
    # 如果最终为空，回退默认
    if not keywords:
        print("⚠️ 未识别到有效内容，使用默认前5个。")
        keywords = CANDIDATES[:5]
    
    print(f"✅ 最终确认关键词：{', '.join(keywords)}\n")
    return keywords

async def main():
    keywords = await get_keywords()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        page = await context.new_page()

        print("正在打开小红书首页...")
        await page.goto("https://www.xiaohongshu.com/")
        print("🔔 请在浏览器窗口中手动扫码登录...")
        input("✅ 登录成功后，请按回车键开始抓取...")

        all_results = []
        
        for keyword in keywords:
            print(f"\n🔍 正在搜索关键词：{keyword}")
            search_url = f"https://www.xiaohongshu.com/search_result?keyword={keyword}&source=web_search_result_notes"
            await page.goto(search_url)
            
            try:
                await page.wait_for_selector("section.note-item, .note-item", timeout=8000)
            except:
                print(f"⚠️ 页面加载超时，跳过关键词：{keyword}")
                continue

            await page.evaluate("window.scrollBy(0, 500)")
            await page.wait_for_timeout(2000)

            cards = page.locator("section.note-item")
            if await cards.count() == 0: cards = page.locator(".note-item")
            
            count = await cards.count()
            print(f"找到 {count} 条结果，准备抓取前 25 条...")
            target_count = min(count, 25)
            
            for i in range(target_count):
                try:
                    # 重新定位
                    cards = page.locator("section.note-item")
                    if await cards.count() == 0: cards = page.locator(".note-item")
                    card = cards.nth(i)
                    await card.scroll_into_view_if_needed()
                    
                    try:
                        title_el = card.locator(".title span, .title")
                        list_title = await title_el.inner_text() if await title_el.count() else "无标题"
                    except:
                        list_title = "获取标题失败"
                    
                    print(f"   [{i+1}/{target_count}] {list_title[:10]}...", end="", flush=True)

                    # 点击
                    try:
                        await card.click(timeout=3000)
                    except:
                        await card.dispatch_event("click")
                    
                    try:
                        await page.wait_for_selector(".note-content, .note-detail-container", timeout=5000)
                    except:
                        print(" -> ❌ 详情页未加载")
                        await page.keyboard.press("Escape")
                        continue

                    # --- 抓取开始 ---
                    # 1. 标题
                    detail_title = await page.locator(".note-content .title, #detail-title").inner_text() if await page.locator(".note-content .title, #detail-title").count() else list_title
                    
                    # 2. 正文文字
                    desc = "无正文"
                    desc_selectors = [".note-content .desc", "#detail-desc", ".note-text"]
                    for sel in desc_selectors:
                        if await page.locator(sel).count():
                            desc = await page.locator(sel).inner_text()
                            break
                    
                    # 3. 图片文字（尝试获取 alt 属性）
                    # 注意：这是模拟 OCR，效果取决于小红书是否在 alt 中填充了文字
                    img_texts = []
                    images = page.locator(".note-content img, .note-slider img")
                    img_count = await images.count()
                    for img_i in range(img_count):
                        alt_text = await images.nth(img_i).get_attribute("alt")
                        if alt_text and "笔记图片" not in alt_text and len(alt_text) > 5: # 过滤无效alt
                            img_texts.append(alt_text)
                    img_text_content = "\n".join(img_texts) if img_texts else "（未提取到有效图片文字）"

                    # 4. 互动数据
                    interact = "无互动数据"
                    if await page.locator(".interact-container").count():
                        interact = await page.locator(".interact-container").inner_text()

                    # 5. 热评摘录（过滤用户名）
                    comments = []
                    # 先滚动到评论区加载更多评论
                    try:
                        comment_section = page.locator(".comment-list, .comments, #comments")
                        if await comment_section.count():
                            await comment_section.first.scroll_into_view_if_needed()
                            await page.wait_for_timeout(1500)
                            # 尝试继续滚动加载更多
                            for _ in range(3):
                                await page.mouse.wheel(0, 300)
                                await page.wait_for_timeout(800)
                    except:
                        pass
                    
                    # 定位评论内容，排除用户名
                    comment_els = page.locator(".comment-item .content, .comment-item .comment-text") 
                    c_count = await comment_els.count()
                    for c_i in range(min(c_count, 10)): # 抓前10条
                        raw_comment = await comment_els.nth(c_i).inner_text()
                        # 简单清洗，去除可能的用户名冒号前缀（视具体结构而定，这里直接取内容）
                        comments.append(raw_comment)

                    # --- 组装结构化数据 ---
                    entry = f"### {detail_title}\n"
                    entry += f"- **关键词**: {keyword}\n"
                    entry += f"- **互动**: {interact.replace(chr(10), ' ')}\n"
                    
                    entry += f"\n#### 1. 图片文字（模拟提取）\n"
                    entry += f"> {img_text_content}\n"
                    
                    entry += f"\n#### 2. 正文文字\n"
                    entry += f"> {desc.replace(chr(10), '\n> ')}\n"
                    
                    entry += f"\n#### 3. 热评摘录\n"
                    if comments:
                        entry += "\n".join([f"- {c}" for c in comments])
                    else:
                        entry += "（无热评）"
                    
                    entry += "\n\n---\n"
                    
                    all_results.append(entry)
                    print(" -> ✅")

                    await page.keyboard.press("Escape")
                    # 防风控：随机等待 12-18 秒
                    print("   (休息 15s 防封号...)")
                    await page.wait_for_timeout(random.randint(12000, 18000))
                    
                except Exception as e:
                    print(f" -> ❌: {str(e)[:50]}")
                    await page.keyboard.press("Escape")
                    await page.wait_for_timeout(1000)

            print(f"关键词 {keyword} 结束。\n")
            await page.wait_for_timeout(2000)

        # 保存
        output_file = f"hotspot_data_{time.strftime('%Y%m%d_%H%M%S')}.md"
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(f"# 小红书热点 (生成时间: {time.strftime('%Y-%m-%d %H:%M:%S')})\n\n")
            for item in all_results:
                f.write(item)
        
        print(f"\n🎉 抓取完成！文件已保存: {output_file}")
        print("按回车关闭浏览器...")
        input()
        await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
