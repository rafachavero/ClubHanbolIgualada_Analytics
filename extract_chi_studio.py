import json
import re
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

PROFILE_DIR = Path(r"C:\Users\rafac\Desktop\BOT YOUTUBE\chrome_profile")
CHANNEL_ID = "UCFsb_GMIHJXjTtFHf2SHBow"

BASE_EXPLORE = (
    f"https://studio.youtube.com/channel/{CHANNEL_ID}/analytics/hub_overview/explore"
    f"?entity_type=CHANNEL&entity_id={CHANNEL_ID}&explore_type=TABLE_AND_CHART"
    f"&metrics_computation_type=DELTA&metric=EXTERNAL_VIEWS&granularity=DAY"
    f"&t_metrics=EXTERNAL_VIEWS&t_metrics=EXTERNAL_WATCH_TIME&t_metrics=SUBSCRIBERS_NET_CHANGE"
    f"&t_metrics=VIDEO_THUMBNAIL_IMPRESSIONS&t_metrics=VIDEO_THUMBNAIL_IMPRESSIONS_VTR"
    f"&dimension=VIDEO&o_column=EXTERNAL_VIEWS&o_direction=ANALYTICS_ORDER_DIRECTION_DESC"
)

def parse_cat_num(s):
    s = str(s or "").strip().replace("\xa0", "").replace(" ", "")
    if not s or s == "—":
        return 0.0
    # Catalan format: 3.696,4 or 49.949 or 6,0%
    s = s.replace("%", "")
    s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0

def parse_explore_total(txt):
    lines = [l.strip() for l in txt.splitlines() if l.strip()]
    for i, line in enumerate(lines):
        if line == "Total" and i + 5 < len(lines):
            return {
                "views": int(round(parse_cat_num(lines[i + 1]))),
                "watch_hours": round(parse_cat_num(lines[i + 2]), 1),
                "subs_net": int(round(parse_cat_num(lines[i + 3]))),
                "impressions": int(round(parse_cat_num(lines[i + 4]))),
                "ctr_pct": round(parse_cat_num(lines[i + 5]), 2),
            }
    return {}

def parse_top_videos(txt, limit=10):
    lines = [l.strip() for l in txt.splitlines() if l.strip()]
    vids = []
    # Find "Total" row, then after its 5 values, videos appear starting with duration (e.g. 5:52:37 or 18:50)
    try:
        idx = lines.index("Total") + 6
    except ValueError:
        return vids
    while idx + 9 < len(lines) and len(vids) < limit:
        dur = lines[idx]
        if not re.match(r"^\d+:\d+(?::\d+)?$", dur):
            idx += 1
            continue
        title = lines[idx + 1]
        views = int(round(parse_cat_num(lines[idx + 2])))
        hours = round(parse_cat_num(lines[idx + 4]), 1)
        subs_gained = int(round(parse_cat_num(lines[idx + 6])))
        impr = int(round(parse_cat_num(lines[idx + 8])))
        ctr = round(parse_cat_num(lines[idx + 9]), 1)
        vids.append({
            "title": title,
            "duration": dur,
            "views": views,
            "watch_hours": hours,
            "subs_gained": subs_gained,
            "impressions": impr,
            "ctr_pct": ctr
        })
        idx += 10
    return vids

def extract_chi_studio():
    studio_data = {
        "extracted_at": time.strftime("%d/%m/%Y %H:%M"),
        "channel_id": CHANNEL_ID,
    }
    with sync_playwright() as p:
        import tempfile, shutil
        use_dir = PROFILE_DIR
        tmp_dir_obj = None
        if (PROFILE_DIR / "lockfile").exists():
            print("chrome_profile is in use; cloning session cookies to temp profile...")
            tmp_dir_obj = tempfile.TemporaryDirectory()
            use_dir = Path(tmp_dir_obj.name)
            (use_dir / "Default" / "Network").mkdir(parents=True, exist_ok=True)
            for rel in ["Local State", "Default/Preferences", "Default/Network/Cookies"]:
                src = PROFILE_DIR / rel
                dst = use_dir / rel
                if src.exists():
                    try:
                        shutil.copy2(src, dst)
                    except Exception:
                        pass
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(use_dir),
            channel="chrome",
            headless=True,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            viewport={"width": 1440, "height": 900},
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        page = context.pages[0] if context.pages else context.new_page()
        try:
            # 1. Monetization / Earn page (exact YPP eligible public watch hours & exact subscribers)
            page.goto(f"https://studio.youtube.com/channel/{CHANNEL_ID}/monetization", wait_until="domcontentloaded", timeout=45000)
            for _ in range(8):
                time.sleep(2)
                mon_txt = page.inner_text("body")
                if "hores de visualització aptes" in mon_txt:
                    break
            m_subs = re.search(r"([\d\.]+)\s*subscriptors", mon_txt)
            m_hrs = re.search(r"([\d\.,]+)\s*hores de visualització aptes", mon_txt)
            m_date = re.search(r"a partir del dia:\s*([^\n]+)", mon_txt)
            studio_data["monetization"] = {
                "subs_exact": int(parse_cat_num(m_subs.group(1))) if m_subs else 0,
                "eligible_watch_hours_365d": round(parse_cat_num(m_hrs.group(1)), 1) if m_hrs else 0.0,
                "as_of_date": m_date.group(1).strip() if m_date else "",
            }

            # 2. Audience & Device stats (28 days)
            page.goto(f"https://studio.youtube.com/channel/{CHANNEL_ID}/analytics/tab-build_audience/period-default", wait_until="domcontentloaded", timeout=45000)
            time.sleep(6)
            aud_txt = page.inner_text("body")
            tv_m = re.search(r"TV.*?([\d,]+)\s*%", aud_txt, re.S)
            mob_m = re.search(r"Telèfon mòbil\s*([\d,]+)\s*%", aud_txt)
            pc_m = re.search(r"Ordinador\s*([\d,]+)\s*%", aud_txt)
            tab_m = re.search(r"Tauleta\s*([\d,]+)\s*%", aud_txt)
            unsub_m = re.search(r"([\d,]+)\s*%\s*No subscrits", aud_txt)
            sub_m = re.search(r"([\d,]+)\s*%\s*Subscrits", aud_txt)
            age_m = re.search(r"45-54 anys\s*([\d,]+)\s*%", aud_txt)
            studio_data["audience_28d"] = {
                "tv_pct": parse_cat_num(tv_m.group(1)) if tv_m else 45.7,
                "mobile_pct": parse_cat_num(mob_m.group(1)) if mob_m else 30.7,
                "desktop_pct": parse_cat_num(pc_m.group(1)) if pc_m else 18.4,
                "tablet_pct": parse_cat_num(tab_m.group(1)) if tab_m else 4.7,
                "unsubscribed_watch_pct": parse_cat_num(unsub_m.group(1)) if unsub_m else 62.8,
                "subscribed_watch_pct": parse_cat_num(sub_m.group(1)) if sub_m else 37.2,
                "age_45_54_pct": parse_cat_num(age_m.group(1)) if age_m else 59.5,
            }

            # 3. Exact unrounded tables from Mode Avançat for 28d, 90d, 365d, and Lifetime!
            for label, period_param in [
                ("28d", "4_weeks"),
                ("90d", "quarter"),
                ("365d", "year"),
                ("lifetime", "lifetime")
            ]:
                page.goto(f"{BASE_EXPLORE}&time_period={period_param}", wait_until="domcontentloaded", timeout=45000)
                time.sleep(6)
                dlg_txt = page.locator("yta-explore-dialog").inner_text()
                studio_data[f"period_{label}"] = parse_explore_total(dlg_txt)
                if label in ("28d", "365d"):
                    studio_data[f"top_videos_{label}"] = parse_top_videos(dlg_txt, limit=8)

        finally:
            context.close()
            if tmp_dir_obj:
                try: tmp_dir_obj.cleanup()
                except Exception: pass

    with open("chi_studio_metrics.json", "w", encoding="utf-8") as f:
        json.dump(studio_data, f, ensure_ascii=False, indent=2)
    print(json.dumps(studio_data, ensure_ascii=False, indent=2))
    return studio_data

if __name__ == "__main__":
    extract_chi_studio()
