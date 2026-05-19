import re

def generate_quiz_paper():
    # 读取quiz_images.txt文件
    with open('quiz_images.txt', 'r', encoding='utf-8') as f:
        content = f.read()

    # 提取标题
    title_match = re.search(r'(.+?) - 原始试卷图片URL列表', content)
    title = title_match.group(1) if title_match else "试卷"

    # 解析每个Slide的URL
    slides = []
    slide_pattern = r'Slide (\d+):\n((?:https://[^\n]+\n)+)'
    for match in re.finditer(slide_pattern, content):
        slide_num = int(match.group(1))
        urls_text = match.group(2).strip()
        urls = urls_text.split('\n')
        slides.append((slide_num, urls))

    # 生成Markdown内容
    md_content = f"# {title}\n\n"
    md_content += "以下是试卷的原始内容，每个问题包含题目图片和选项图片。\n\n"

    for slide_num, urls in slides:
        md_content += f"## 问题 {slide_num}\n\n"
        if urls:
            # 第一个URL是题目
            md_content += f"![题目]({urls[0]})\n\n"
            # 后面的URL是选项，按照A, B, C...顺序
            options = ['## A', '## B', '## C', '## D', '## E', '## F', '## G', '## H', '## I', '## J']
            for i, url in enumerate(urls[1:], 1):
                if i-1 < len(options):
                    md_content += f"{options[i-1]}. ![{options[i-1]}]({url})\n\n"
                else:
                    md_content += f"选项{i}. ![{i}]({url})\n\n"
        md_content += "---\n\n"

    # 保存为Markdown文件
    with open('quiz_paper.md', 'w', encoding='utf-8') as f:
        f.write(md_content)

    print("试卷已生成：quiz_paper.md")
    print(f"共 {len(slides)} 个问题")

if __name__ == "__main__":
    generate_quiz_paper()