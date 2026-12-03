#!/usr/bin/env python3
"""src/template.html + src/cards.json -> index.html, src/img/* -> img/"""
import html, json, re, shutil
from pathlib import Path

root = Path(__file__).parent
src = root / 'src'
t = (src / 'template.html').read_text(encoding='utf-8')
j = json.loads((src / 'cards.json').read_text(encoding='utf-8'))
cards = j['cards']

# 동기화 문서의 필드 이름이 되므로 카드 key와 안전키가 모두 겹치면 안 된다 (template.html의 safe()와 같은 규칙)
safe = lambda k: re.sub(r'[^A-Za-z0-9_-]', '_', k.replace('|', '__'))
keys = [c['key'] for c in cards]
assert len(set(keys)) == len(keys), '중복 key'
assert len({safe(k) for k in keys}) == len(keys), '안전키 충돌'
assert isinstance(j.get('rate'), (int, float)) and j['rate'] > 0, 'rate는 양수여야 함'
# 링크는 남이 쓴 매물 데이터에서 오므로 http(s)만 허용 (javascript: 등 차단)
def urls(x):
    if isinstance(x, dict):
        for k, v in x.items():
            if isinstance(v, str) and (k == 'url' or k in ('kream', 'daangn', 'cafe')):
                yield v
            yield from urls(v)
    elif isinstance(x, list):
        for v in x:
            yield from urls(v)
bad = [u for u in urls(cards) if not u.startswith(('https://', 'http://'))]
assert not bad, f'http(s)가 아닌 링크: {bad[:3]}'
missing = [c['img'] for c in cards if not (src / c['img']).is_file()]
assert not missing, f'이미지 없음: {missing}'

data = json.dumps(j, ensure_ascii=False).replace('<', '\\u003c')  # </script>·<!-- 로 스크립트가 끊기지 않게
for k, v in (('__DATE__', html.escape(str(j['updated']))), ('__RATE__', str(j['rate'])), ('__DATA__', data)):
    assert t.count(k) == 1, f'자리표시자 {k} 가 정확히 1번 있어야 함'
    t = t.replace(k, v)
(root / 'index.html').write_text(t, encoding='utf-8')

shutil.rmtree(root / 'img', ignore_errors=True)
shutil.copytree(src / 'img', root / 'img')
print(f'index.html {len(t.encode())} bytes, cards {len(cards)}, img {len(list((root / "img").iterdir()))}')
