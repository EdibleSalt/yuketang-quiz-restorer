import json
import base64

with open('changjiang.yuketang.cn.har', 'r', encoding='utf-8') as f:
    har_data = json.load(f)

for entry in har_data['log']['entries']:
    if 'response' in entry and 'content' in entry['response']:
        content = entry['response']['content']
        if 'text' in content:
            text = content['text']
            if 'var quizData = ' in text:
                start = text.find('var quizData = "') + len('var quizData = "')
                end = text.find('";', start)
                b64_data = text[start:end]
                decoded = base64.b64decode(b64_data)
                quiz_json = json.loads(decoded.decode('utf-8'))
                print('Title:', quiz_json['Title'])
                print('Number of slides:', len(quiz_json['Slides']))
                problem_count = sum(1 for slide in quiz_json['Slides'] if 'Problem' in slide)
                print('Number of problems:', problem_count)
                print('\nAll image URLs:')
                for i, slide in enumerate(quiz_json['Slides']):
                    print(f'Slide {i+1}:')
                    for shape in slide.get('Shapes', []):
                        if 'URL' in shape:
                            print(f'  {shape["URL"]}')
                break