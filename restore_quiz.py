#!/usr/bin/env python3
"""
长江雨课堂 习题试卷复原脚本

安装依赖:
    python -m pip install requests playwright
    python -m playwright install chromium

使用方法（任选其一）:
  A. 命令行传入习题页面 URL（多个用空格分隔）:
         python restore_quiz.py https://changjiang.yuketang.cn/v2/web/studentQuiz/11111111/1

  B. 修改脚本底部 QUIZ_URLS 列表后直接运行:
         python restore_quiz.py

  C. 兜底：传入 .har 文件（无 Cookie 时也可用）:
         python restore_quiz.py data/changjiang.yuketang.cn.har

Cookie 填写位置: random_projects/yuketang_config.py（与 PPT 下载器共用）
"""

import json
import base64
import sys
import re
import time
import hashlib
from io import BytesIO
import requests
from pathlib import Path

# 优先读取本目录的 yuketang_config.py，找不到则回退到父目录（兼容共享配置）
_here = Path(__file__).parent
for _p in (_here, _here.parent):
    if (_p / "yuketang_config.py").exists():
        sys.path.insert(0, str(_p))
        break
try:
    from yuketang_config import COOKIE_STRING, UNIVERSITY_ID
except ImportError:
    print("[错误] 未找到 yuketang_config.py")
    print("       请复制 yuketang_config.example.py 为 yuketang_config.py 并填入 Cookie")
    sys.exit(1)

OUTPUT_DIR = "./output"
BASE_URL = "https://changjiang.yuketang.cn"

PROBLEM_TYPE_LABEL = {
    "MultipleChoice": "单选题",
    "MultipleChoiceMA": "多选题",
    "FillBlank": "填空题",
    "ShortAnswer": "简答题",
    "Subjective": "主观题",
}

# ============================================================
#   配置区域 — 填写要复原的习题页面 URL
# ============================================================

QUIZ_URLS = [
    # "https://changjiang.yuketang.cn/v2/web/studentQuiz/11111111/1",
    # "https://changjiang.yuketang.cn/v2/web/studentQuiz/22222222/1",
]

# ============================================================
#   以下内容无需修改
# ============================================================


def parse_cookies(cookie_str: str) -> dict:
    cookies = {}
    for item in cookie_str.split(";"):
        item = item.strip()
        if "=" in item:
            key, value = item.split("=", 1)
            cookies[key.strip()] = value.strip()
    return cookies


def build_session() -> requests.Session:
    cookies = parse_cookies(COOKIE_STRING)
    session = requests.Session()
    session.cookies.update(cookies)
    session.headers.update({
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "X-CSRFToken": cookies.get("csrftoken", ""),
    })
    return session


def extract_quizdata_from_html(html: str) -> list[dict]:
    results = []
    for match in re.compile(r'var quizData = "([^"]+)";').finditer(html):
        try:
            results.append(json.loads(base64.b64decode(match.group(1)).decode("utf-8")))
        except Exception as e:
            print(f"  [警告] quizData 解码失败: {e}")
    return results


def to_data_url(url: str) -> str:
    m = re.search(r"/studentQuiz/(\d+)", url)
    return f"{BASE_URL}/v/quiz/quiz_result/{m.group(1)}/" if m else url


def fetch_quiz_from_url(session: requests.Session, url: str) -> list[dict]:
    data_url = to_data_url(url)
    print(f"  请求: {data_url}")
    try:
        resp = session.get(data_url, timeout=30)
        if resp.status_code != 200:
            print(f"  [错误] HTTP {resp.status_code}")
            return []
        return extract_quizdata_from_html(resp.text)
    except Exception as e:
        print(f"  [错误] 请求失败: {e}")
        return []


def extract_quizdata_from_har(har_path: str) -> list[dict]:
    with open(har_path, "r", encoding="utf-8") as f:
        har_data = json.load(f)
    results = []
    for entry in har_data["log"]["entries"]:
        try:
            text = entry["response"]["content"].get("text", "")
        except (KeyError, TypeError):
            continue
        results.extend(extract_quizdata_from_html(text))
    return results


def safe_filename(name: str) -> str:
    invalid = r'\/:*?"<>|'
    return "".join(c if c not in invalid else "_" for c in name).strip()


_img_cache: dict[str, tuple] = {}  # url → (data_uri, content_w_pt, content_h_pt)


def fetch_and_trim_png(url: str, json_w: float, session: requests.Session = None) -> tuple[str, float, float] | None:
    """下载 PNG，裁掉透明 padding，返回 (data URI, 内容真实宽度 in pt, 内容真实高度 in pt)。

    用横向 DPI = PNG_W / JSON_W 把内容的像素尺寸换算回 pt，得到真实物理尺寸。
    这样小符号保持小、大符号保持大，不会被强制拉伸到 JSON 框宽。
    """
    if url in _img_cache:
        return _img_cache[url]

    try:
        from PIL import Image
    except ImportError:
        print("  [错误] 未安装 Pillow，请运行: python -m pip install Pillow")
        return None

    try:
        s = session or requests.Session()
        s.headers.setdefault("User-Agent", "Mozilla/5.0")
        for attempt in range(3):
            try:
                r = s.get(url, timeout=60)
                break
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(1)

        img = Image.open(BytesIO(r.content))
        if img.mode != "RGBA":
            img = img.convert("RGBA")
        png_w, png_h = img.size
        bbox = img.getbbox()
        if not bbox:
            return None
        cropped = img.crop(bbox)
        cw, ch = cropped.size

        # 横向 DPI = PNG 像素宽 / JSON 框 pt 宽（通常约 1.33，即 96/72）
        # 用横向 DPI 反推内容的真实 pt 尺寸（横纵采用同一 DPI 保持比例）
        dpi = png_w / json_w if json_w > 0 else 1.333
        content_w_pt = cw / dpi
        content_h_pt = ch / dpi

        buf = BytesIO()
        cropped.save(buf, format="PNG", optimize=True)
        data_uri = f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"
        result = (data_uri, content_w_pt, content_h_pt)
        _img_cache[url] = result
        return result
    except Exception as e:
        print(f"  [警告] 图片处理失败 {url[-40:]}: {e}")
        return None


def quiz_to_html(quiz: dict, session: requests.Session = None) -> str:
    """每道题一个独立的绝对定位画布，画布内按 JSON 坐标渲染，
    用 ZOrderPosition 控制叠加顺序（公式叠在题干上等情况）；
    题与题之间用流式 margin 分隔，互不影响。
    """
    title = quiz.get("Title", "未命名试卷")
    slides = quiz.get("Slides", [])
    canvas_w = quiz.get("Width", 450.0)
    canvas_h = quiz.get("Height", 720.0)

    target_px = 520.0  # 画布在 PDF 上的显示宽度
    scale = target_px / canvas_w

    slides_html = ""
    question_num = 0

    for slide in slides:
        shapes = [s for s in slide.get("Shapes", []) if "URL" in s]
        if not shapes:
            continue

        problem = slide.get("Problem", {})
        bullets = problem.get("Bullets", [])
        ptype = problem.get("Type", "")
        score = problem.get("Score")
        question_num += 1

        # 画布高度：以本题最下边界为准。msoTextBox 自然高度可能超出 JSON Height，
        # 直接用画布整高 canvas_h 兜底，避免内容被截断。
        content_bottom = max(s["Top"] + s["Height"] for s in shapes)
        if bullets:
            content_bottom = max(content_bottom, max(b["Top"] + b["Height"] for b in bullets))
        slide_h_px = min(content_bottom + 80, canvas_h) * scale

        # ZOrderPosition 升序渲染（值越大越在上层，CSS z-index 同理）
        sorted_shapes = sorted(shapes, key=lambda s: s.get("ZOrderPosition", 0))

        def shape_html(s):
            jl, jt = s["Left"], s["Top"]
            jw, jh = s["Width"], s["Height"]
            z = s.get("ZOrderPosition", 0)
            url = s["URL"]

            # 下载 PNG、裁掉 padding、用横向 DPI 反推内容真实尺寸
            result = fetch_and_trim_png(url, jw, session)
            if result:
                data_uri, cw_pt, ch_pt = result
                # 雨课堂渲染规则：水平左对齐、垂直居中
                left_pt = jl
                top_pt = jt + max(0, (jh - ch_pt) / 2)
                return (f'<img src="{data_uri}" style="position:absolute;'
                        f'left:{left_pt*scale:.1f}px;top:{top_pt*scale:.1f}px;'
                        f'width:{cw_pt*scale:.1f}px;z-index:{z};">')

            # 下载失败兜底：原 URL + JSON 尺寸（可能会有压扁）
            return (f'<img src="{url}" style="position:absolute;'
                    f'left:{jl*scale:.1f}px;top:{jt*scale:.1f}px;'
                    f'width:{jw*scale:.1f}px;height:{jh*scale:.1f}px;'
                    f'z-index:{z};">')

        imgs = "".join(shape_html(s) for s in sorted_shapes)
        # Bullet A/B/C/D 标签，z-index 给一个较大值确保在最上层
        labels = "".join(
            f'<div style="position:absolute;'
            f'left:{b["Left"]*scale:.1f}px;top:{b["Top"]*scale:.1f}px;'
            f'width:{b["Width"]*scale:.1f}px;height:{b["Height"]*scale:.1f}px;'
            f'display:flex;align-items:center;justify-content:center;'
            f'font-weight:bold;font-size:{b["Height"]*scale*0.55:.1f}px;'
            f'color:#111;z-index:9999;">{b["Label"]}</div>'
            for b in bullets
        )

        # 题号 + 题型 + 分值
        meta_parts = [f"第 {question_num} 题"]
        if ptype:
            meta_parts.append(PROBLEM_TYPE_LABEL.get(ptype, ptype))
        if score:
            meta_parts.append(f"{score:g} 分")
        qn_text = "　·　".join(meta_parts)

        slides_html += (
            f'<div class="q"><div class="qn">{qn_text}</div>'
            f'<div class="canvas" style="width:{target_px:.0f}px;height:{slide_h_px:.1f}px;">'
            f'{imgs}{labels}</div></div>\n'
        )

    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
body{{font-family:"Microsoft YaHei","PingFang SC",Arial,sans-serif;
     padding:20px 30px;color:#111;margin:0 auto;}}
h1{{font-size:15px;border-bottom:2px solid #333;padding-bottom:6px;margin-bottom:20px;}}
.q{{margin-bottom:32px;page-break-inside:avoid;}}
.qn{{font-size:33px;font-weight:bold;color:#333;margin-bottom:12px;}}
.canvas{{position:relative;}}
.canvas img{{display:block;}}
p.foot{{color:#bbb;font-size:11px;margin-top:20px;}}
</style></head>
<body>
<h1>{title}</h1>
{slides_html}
<p class="foot">共 {question_num} 道题</p>
</body></html>"""


def quiz_to_pdf(quiz: dict, pdf_path: Path, session: requests.Session = None) -> bool:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("  [错误] 请运行: python -m pip install playwright && python -m playwright install chromium")
        return False

    html = quiz_to_html(quiz, session)
    if not html:
        return False

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(html, wait_until="networkidle", timeout=60000)
        page.pdf(
            path=str(pdf_path),
            format="A4",
            margin={"top": "15mm", "bottom": "15mm", "left": "15mm", "right": "15mm"},
        )
        browser.close()
    return True


def source_id_from_url(url: str) -> str:
    m = re.search(r"/studentQuiz/(\d+)", url)
    return m.group(1) if m else re.sub(r"[^\w]", "_", url)[-20:]


def save_quizzes(quizzes: list[dict], output_dir: Path, source_id: str = "", session: requests.Session = None) -> int:
    count = 0
    suffix = f"_{source_id}" if source_id else ""
    for quiz in quizzes:
        title = quiz.get("Title", "未命名试卷")
        fname = safe_filename(title) + suffix + ".pdf"
        pdf_path = output_dir / fname
        action = "覆盖生成" if pdf_path.exists() else "生成"
        print(f"  {action} PDF：{fname} …")
        if quiz_to_pdf(quiz, pdf_path, session):
            questions = sum(1 for s in quiz.get("Slides", []) if any("URL" in sh for sh in s.get("Shapes", [])))
            print(f"  → {fname}（{questions} 题）")
            count += 1
    return count


def main():
    if "在此粘贴" in COOKIE_STRING:
        print("[错误] 请先在 random_projects/yuketang_config.py 中填写 COOKIE_STRING！")
        sys.exit(1)

    output_dir = Path(OUTPUT_DIR)
    output_dir.mkdir(parents=True, exist_ok=True)
    total = 0

    args = sys.argv[1:]
    har_args = [a for a in args if a.endswith(".har")]
    url_args = [a for a in args if not a.endswith(".har")]

    urls = url_args or QUIZ_URLS
    if not urls and not har_args:
        raw = input("请输入习题页面 URL（多个用空格分隔）: ").strip()
        urls = raw.split() if raw else []

    if urls:
        session = build_session()
        for url in urls:
            print(f"\n处理 URL: {url}")
            quizzes = fetch_quiz_from_url(session, url)
            if not quizzes:
                print("  未找到习题数据")
                continue
            print(f"  找到 {len(quizzes)} 套题")
            total += save_quizzes(quizzes, output_dir, source_id_from_url(url), session)
            time.sleep(0.5)

    for har in har_args:
        print(f"\n处理 HAR: {har}")
        quizzes = extract_quizdata_from_har(har)
        if not quizzes:
            print("  未找到习题数据")
            continue
        print(f"  找到 {len(quizzes)} 套题")
        har_id = Path(har).stem.replace(".", "_")
        total += save_quizzes(quizzes, output_dir, har_id)

    print(f"\n完成！共生成 {total} 份试卷，保存在: {output_dir.resolve()}")


if __name__ == "__main__":
    main()
