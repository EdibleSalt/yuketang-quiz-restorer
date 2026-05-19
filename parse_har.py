import json
import base64

# Load the HAR file
with open('changjiang.yuketang.cn.har', 'r', encoding='utf-8') as f:
    har_data = json.load(f)

# Find the entry with quizData
for entry in har_data['log']['entries']:
    if 'response' in entry and 'content' in entry['response']:
        content = entry['response']['content']
        if 'text' in content:
            text = content['text']
            if 'var quizData = "' in text:
                # Extract the base64 string
                start = text.find('var quizData = "') + len('var quizData = "')
                end = text.find('";', start)
                b64_data = text[start:end]
                # Decode base64
                decoded = base64.b64decode(b64_data)
                quiz_json = json.loads(decoded.decode('utf-8'))
                print(json.dumps(quiz_json, indent=2, ensure_ascii=False))
                break