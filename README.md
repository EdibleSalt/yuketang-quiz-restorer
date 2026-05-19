# yuketang-quiz-restorer

> 长江雨课堂 习题试卷复原器

从习题页面 URL 还原 PDF 试卷。解码页面内嵌的 base64 quizData，按每张图片的 `Top`/`Left`/`Width`/`Height`/`ZOrderPosition` 等元数据精确还原排版（包括公式叠加图层），用 Playwright 无头浏览器渲染为 PDF。处理了图片 padding 裁剪、DPI 换算、垂直居中等多个逆向细节。

## 实现思路

雨课堂的习题页面在另一个渲染接口中内嵌了完整的题目数据：

```
/v2/web/studentQuiz/{id}/1      ← 浏览器地址栏看到的（SPA 壳，无数据）
/v/quiz/quiz_result/{id}/       ← 脚本实际请求的（服务端渲染，含数据）
```

页面 HTML 里嵌有：
```js
var quizData = "<base64字符串>";
```

Base64 解码后是完整 JSON，每道题的每个元素（题干图片、选项图片、ABCD 标签）都带有精确的 `Top`/`Left`/`Width`/`Height` 坐标。脚本用这些坐标生成绝对定位 HTML，再由 Playwright 渲染为 PDF，还原原始排版。

```
URL → requests 带 Cookie 请求 → Base64 解码 → JSON
  └─ Shape.Top/Left/Width/Height  → 绝对定位 HTML
  └─ Bullet.Top/Left + Label      → A/B/C/D 标签定位
        └─ Playwright 渲染 → PDF
```

## 安装依赖

```bash
python -m pip install requests playwright
python -m playwright install chromium
```

## 配置 Cookie

1. 复制 `yuketang_config.example.py` 为 `yuketang_config.py`（同目录下）
2. 浏览器登录 [changjiang.yuketang.cn](https://changjiang.yuketang.cn)
3. `F12` → Network → 任意请求 → Request Headers → `Cookie` 字段 → 右键 **Copy value**
4. 粘贴到 `yuketang_config.py` 的 `COOKIE_STRING`
5. 输入学校id

> `yuketang_config.py` 已加入 `.gitignore`，不会被提交。Cookie 中的 `sessionid` 有时效，失效后重新复制即可。

## 使用方法

```bash
# 方式 A：命令行传入习题页面 URL（推荐）
python restore_quiz.py https://changjiang.yuketang.cn/v2/web/studentQuiz/11111111/1

# 传多个 URL
python restore_quiz.py https://.../studentQuiz/11111111/1 https://.../studentQuiz/22222222/1

# 方式 B：修改脚本里的 QUIZ_URLS 列表后直接运行
python restore_quiz.py

# 方式 C：兜底，传 .har 文件（Cookie 失效或不方便获取 URL 时）
python restore_quiz.py data/changjiang.yuketang.cn.har
```

## 输出

每套题在 `output/` 下生成一个 PDF，文件名格式：`{题目标题}_{quiz_id}.pdf`，不同来源同名习题不会互相覆盖。

```
output/
├── 第一次作业_11111111.pdf
└── 第一次作业_33333333.pdf   ← 同名不同来源
```

## 旧脚本说明

| 文件 | 说明 |
|------|------|
| `parse_har.py` | 打印第一套题的完整 JSON，用于调试数据结构 |
| `summarize_quiz.py` | 打印第一套题的图片 URL 摘要 |
| `generate_quiz_paper.py` | 旧版：从手动整理的 `data/quiz_images.txt` 生成 Markdown |
