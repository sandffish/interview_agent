import requests
import json

resp = requests.post('http://127.0.0.1:8000/api/chat', json={'message': '你好'}, stream=True)
for line in resp.iter_lines():
    if line:
        line = line.decode('utf-8')
        if line.startswith('data: '):
            data = json.loads(line[6:])
            t = data['type']
            if t == 'session':
                print(f"session: {data['session_id']}")
            elif t == 'chunk':
                print(data['content'], end='', flush=True)
            elif t == 'done':
                print(f"\n\ndone: turn={data.get('turn')}")
                break
            elif t == 'error':
                print(f"error: {data.get('message')}")
                break
