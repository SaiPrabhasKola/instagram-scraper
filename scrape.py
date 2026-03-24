import asyncio
import json
import re
import sys
from playwright.async_api import async_playwright

POST_URL = "https://www.instagram.com/reel/DQAeCosCL97/?igsh=MXI4czd5NnFlcG5qOA=="
STATE_FILE = "state.json"
OUTPUT_FILE = "theoutput.json"

master_comments = {}

def parse_ig_json(data):
    """Recursively hunts for comments and grabs parent IDs to track replies."""
    if isinstance(data, dict):
        text = data.get("text")
        user_obj = data.get("user") or data.get("owner") or {}
        username = user_obj.get("username")

        if text and username:
            c_id = data.get("pk") or data.get("id") or f"{username}-{text[:10]}"
            likes = data.get("comment_like_count") or data.get("like_count") or 0
            parent_id = data.get("parent_comment_id")

            if str(c_id) not in master_comments:
                master_comments[str(c_id)] = {
                    "id": str(c_id),
                    "parent_id": str(parent_id) if parent_id else None,
                    "user": username,
                    "likes": likes,
                    "text": text,
                    "replies": [] 
                }

        for value in data.values():
            parse_ig_json(value)
            
    elif isinstance(data, list):
        for item in data:
            parse_ig_json(item)


async def handle_response(response):
    if response.request.resource_type in ["xhr", "fetch"]:
        try:
            url = response.url
            if "graphql" in url or "api" in url or "comments" in url:
                body = await response.text()
                if '"text"' in body and '"username"' in body:
                    json_data = json.loads(body)
                    parse_ig_json(json_data)
        except Exception:
            pass


async def get_post_stats(page):
    try:
        await page.wait_for_timeout(3000) 
        meta_desc = await page.evaluate("""
            () => {
                const tag = document.querySelector('meta[name="description"]') || document.querySelector('meta[property="og:description"]');
                return tag ? tag.content : '';
            }
        """)
        
        likes_match = re.search(r"([\d.,KMBkmb]+)\s*[Ll]ikes?", meta_desc)
        comments_match = re.search(r"([\d.,KMBkmb]+)\s*[Cc]omments?", meta_desc)
        
        total_likes = likes_match.group(1) if likes_match else "Unknown"
        total_comments = comments_match.group(1) if comments_match else "Unknown"
        
        return total_likes, total_comments
    except Exception:
        return "Unknown", "Unknown"


async def ensure_comments_open(page):
    try:
        comment_btn = page.locator("svg[aria-label='Comment']").first
        if await comment_btn.is_visible(timeout=3000):
            await comment_btn.click()
            await page.wait_for_timeout(2000)
    except Exception:
        pass


async def surgical_scroll_and_expand(page):
    """Safely clicks replies using Regex, then falls back to our proven scroll."""
    return await page.evaluate("""
    () => {
        let action = "stagnant";

        // 1. Safe Reply Clicker (Looks for "View X replies" or "View 1 reply")
        const spans = Array.from(document.querySelectorAll('span'));
        const replyBtns = spans.filter(s => s.innerText && s.innerText.match(/View.*repl/i));

        let clicked = false;
        // Only click up to 2 at a time to prevent React crashes
        for (let i = 0; i < Math.min(replyBtns.length, 2); i++) {
            try {
                replyBtns[i].click();
                clicked = true;
            } catch(e) {}
        }

        if (clicked) {
            return "clicked_replies";
        }

        // 2. Proven Surgical Scroll
        const textBlocks = Array.from(document.querySelectorAll('[dir="auto"]'));
        if (textBlocks.length > 0) {
            const lastComment = textBlocks[textBlocks.length - 1];
            lastComment.scrollIntoView({ behavior: 'smooth', block: 'end' });
            
            let parent = lastComment.parentElement;
            while (parent && parent !== document.body && parent !== document.documentElement) {
                const style = window.getComputedStyle(parent);
                if (style.overflowY === 'auto' || style.overflowY === 'scroll') {
                    parent.scrollBy(0, 1500);
                    action = "scrolled_down";
                    break;
                }
                parent = parent.parentElement;
            }
        }
        return action;
    }
    """)


async def main():
    total_likes, total_comments = "Unknown", "Unknown"
    
    async with async_playwright() as p:
        print("Launching browser...")
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context(
            storage_state=STATE_FILE,
            viewport={'width': 1280, 'height': 800} 
        )
        page = await context.new_page()

        page.on("response", handle_response)

        print("Navigating to Instagram...")
        await page.goto("https://www.instagram.com/")
        await page.wait_for_timeout(3000)

        print(f"Opening Reel: {POST_URL}")
        await page.goto(POST_URL, timeout=60000)
        
        total_likes, total_comments = await get_post_stats(page)
        print(f"\n📊 POST STATS: {total_likes} Likes | {total_comments} Comments\n")

        await ensure_comments_open(page)

        print("🚀 Starting Surgical Scroll & Reply Expansion Engine...")
        print("⚠️  PRESS 'CTRL + C' IN THIS TERMINAL AT ANY TIME TO STOP AND SAVE DATA ⚠️\n")
        
        MAX_SCROLLS = 150 
        last_count = 0
        stagnant_loops = 0

        # === THE FOOLPROOF GUARANTEED EXECUTION BLOCK ===
        try:
            for i in range(MAX_SCROLLS):
                action = await surgical_scroll_and_expand(page)
                
                # Dynamic Wait Times
                if action == "clicked_replies":
                    print(f"Loop {i+1}: 🔽 Expanding replies...")
                    await page.wait_for_timeout(2000)
                elif action == "scrolled_down":
                    print(f"Loop {i+1}: 📜 Scrolling down...")
                    await page.wait_for_timeout(3000)
                else:
                    await page.wait_for_timeout(1000)
                
                current_count = len(master_comments)
                print(f"   -> Intercepted {current_count - last_count} new packets. Total Data Points: {current_count}")
                
                # Only increment stagnation if we actually scrolled and got nothing
                if action == "scrolled_down" or action == "stagnant":
                    if current_count == last_count:
                        stagnant_loops += 1
                        if stagnant_loops >= 4: 
                            print("Hit the bottom of the API! Stopping.")
                            break
                    else:
                        stagnant_loops = 0
                        
                last_count = current_count
                
        except (KeyboardInterrupt, asyncio.CancelledError):
            print("\n\n🛑 KEYBOARD INTERRUPT DETECTED! Stopping browser immediately...")
        finally:
            # THIS BLOCK WILL ALWAYS RUN, EVEN IF YOU PRESS CTRL+C
            print("\n💾 EMERGENCY SAVE INITIATED. Building comment tree...")
            
            final_tree = []
            for c_id, c_data in master_comments.items():
                parent_id = c_data["parent_id"]
                
                clean_data = {
                    "user": c_data["user"],
                    "likes": c_data["likes"],
                    "text": c_data["text"],
                    "replies": c_data["replies"]
                }

                if parent_id and parent_id in master_comments:
                    master_comments[parent_id]["replies"].append(clean_data)
                elif not parent_id:
                    final_tree.append(clean_data)
                else:
                    final_tree.append(clean_data)

            final_payload = {
                "post_url": POST_URL,
                "total_post_likes": total_likes,
                "total_post_comments": total_comments,
                "scraped_count": len(master_comments),
                "comments": final_tree
            }
            
            # Synchronous file write guarantees it saves before the script completely dies
            with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
                json.dump(final_payload, f, indent=2, ensure_ascii=False)

            print(f"✅ Data successfully rescued and saved to {OUTPUT_FILE}!")
            await browser.close()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nProcess fully exited.")
        sys.exit(0)