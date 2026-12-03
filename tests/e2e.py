#!/usr/bin/env python3
"""Firebase 에뮬레이터(firestore 8181, auth 9199)가 떠 있을 때 실행: python3 tests/e2e.py
실행 방법은 DONE.md 참고. 실제 Firebase 프로젝트에는 접속하지 않는다(?emu=1)."""
import json, secrets, subprocess, sys, time, urllib.request, urllib.error
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PORT = 8765
PROJ = 'daily-english-jmh'
FS = f'http://127.0.0.1:8181/v1/projects/{PROJ}/databases/(default)/documents'
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'tests' / 'out'
OUT.mkdir(parents=True, exist_ok=True)
CARDS = json.loads((ROOT / 'src' / 'cards.json').read_text(encoding='utf-8'))
N = len(CARDS['cards'])
results = []


def check(name, ok, detail=''):
    results.append((name, bool(ok)))
    print(('PASS ' if ok else 'FAIL ') + name + (f' — {detail}' if detail else ''))


def http(method, url, body=None, token=None):
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Content-Type': 'application/json', **({'Authorization': 'Bearer ' + token} if token else {})})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:200]


def anon_token():
    _, j = http('POST', 'http://127.0.0.1:9199/identitytoolkit.googleapis.com/v1/accounts:signUp?key=fake', {'returnSecureToken': True})
    return j['idToken']


def cloud(doc):
    s, j = http('GET', f'{FS}/opTarot/{doc}', token='owner')
    if s != 200:
        return None
    f = j.get('fields', {})
    m = lambda n: f.get(n, {}).get('mapValue', {}).get('fields', {})
    return {'owned': m('owned'), 'memo': {k: v.get('stringValue') for k, v in m('memo').items()}}


def wait(fn, timeout=8):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if fn():
                return True
        except Exception:
            pass
        time.sleep(0.2)
    return False


srv = subprocess.Popen([sys.executable, '-m', 'http.server', str(PORT), '--bind', '127.0.0.1'], cwd=ROOT,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(0.8)
try:
    with sync_playwright() as p:
        br = p.chromium.launch()
        doc = 'e2e' + secrets.token_hex(10)
        url = f'http://127.0.0.1:{PORT}/index.html?emu=1&fsport=8181&authport=9199&doc={doc}'
        errors = []

        def open_page(width=1400, local=None):
            ctx = br.new_context(viewport={'width': width, 'height': 900})
            if local:
                ctx.add_init_script(f'for (const [k,v] of Object.entries({json.dumps(local)})) localStorage.setItem(k,v)')
            pg = ctx.new_page()
            pg.on('pageerror', lambda e: errors.append(str(e)))
            pg.on('dialog', lambda d: d.accept(pg._restore) if d.type == 'prompt' and getattr(pg, '_restore', None) else d.accept())
            pg.goto(url)
            pg.wait_for_function("document.getElementById('sync').textContent.includes('동기화됨')", timeout=15000)
            return pg

        # 1. 전체 카드 + 이미지 로드
        A = open_page()
        n = A.locator('.item').count()
        # 로컬 http.server가 165개 동시 요청 중 일부를 끊는 일이 있어 실패분만 한 번 더 시도 (진짜 깨진 이미지는 두 번 다 실패)
        loaded = A.evaluate("""(()=>{const one=s=>new Promise(r=>{const x=new Image();x.onload=()=>r(x.naturalWidth>0);x.onerror=()=>r(false);x.src=s});
          return Promise.all([...document.querySelectorAll('.top img')].map(async i=>await one(i.src)||await one(i.src+'?retry')))})()""")
        check(f'카드 {N}장 렌더', n == N, f'{n}장')
        check(f'이미지 {N}개 로드', len(loaded) == N and all(loaded), f'{sum(loaded)}/{len(loaded)}')

        B = open_page()
        key = 'ST18-005|OP-11'
        sel = f'.item[data-key="{key}"]'

        # 2. A 체크 → B 반영
        A.locator(f'{sel} .own input').check()
        check('A 체크 → B 반영', wait(lambda: B.locator(f'{sel} .own input').is_checked()))
        check('클라우드 필드는 안전키', wait(lambda: 'ST18-005__OP-11' in cloud(doc)['owned']))

        # 3. 메모 동기화 (한글, 디바운스)
        A.locator(f'{sel} .memo').fill('PSA10 구매 38만')
        check('메모 0.8초 디바운스 전에는 미전송', not (cloud(doc)['memo'].get('ST18-005__OP-11')))
        check('A 메모 → B 반영', wait(lambda: B.locator(f'{sel} .memo').input_value() == 'PSA10 구매 38만'))

        # B에서 메모 입력 중에 A가 다른 카드를 체크해도 B 입력이 날아가지 않음
        key2 = 'OP06-119|OP-11'
        B.locator(f'{sel} .memo').click()
        B.keyboard.type('추가', delay=30)
        A.locator(f'.item[data-key="{key2}"] .own input').check()
        time.sleep(1.5)
        check('입력 중 원격 변경이 와도 입력 유지', B.locator(f'{sel} .memo').input_value() == 'PSA10 구매 38만추가')
        B.locator('#q').click()
        check('포커스 빠진 뒤 원격 체크 반영', wait(lambda: B.locator(f'.item[data-key="{key2}"] .own input').is_checked()))
        check('B 메모 → A 반영', wait(lambda: A.locator(f'{sel} .memo').input_value() == 'PSA10 구매 38만추가'))

        # 4. 해제 반영 (deleteField)
        A.locator(f'{sel} .own input').uncheck()
        check('A 해제 → B 반영', wait(lambda: not B.locator(f'{sel} .own input').is_checked()))
        check('해제 시 클라우드 필드 삭제', wait(lambda: 'ST18-005__OP-11' not in cloud(doc)['owned']))

        # 5. 이상한 키 주입
        # __proto__ 처럼 __x__ 모양은 Firestore가 필드 이름으로 거부하므로 복원·localStorage 쪽에서 검사
        weird = {'constructor': 1, 'toString': 3, 'hasOwnProperty': 4, 'ZZ99-999__XX': 5}
        fields = {'owned': {'mapValue': {'fields': {**{k: {'integerValue': str(v)} for k, v in weird.items()},
                                                    'OP06-119__OP-11': {'stringValue': 'garbage'}}}},
                  'memo': {'mapValue': {'fields': {'constructor': {'stringValue': '<img src=x onerror=alert(1)>'},
                                                   'ST18-005__OP-11': {'integerValue': '42'}}}}}
        s, _ = http('PATCH', f'{FS}/opTarot/{doc}?updateMask.fieldPaths=owned&updateMask.fieldPaths=memo', {'fields': fields}, token='owner')
        time.sleep(1.5)
        cnt = B.locator('#ownCnt').text_content()
        check('이상한 키 주입 후 페이지 오류 없음', s == 200 and not errors, f'status {s}, errors {errors}')
        check('알 수 없는 키·문자열 값 무시(보유 0)', cnt == '0' and B.locator('.item').count() == N, f'ownCnt={cnt}')
        check('숫자 메모 무시', B.locator(f'{sel} .memo').input_value() == '')

        # 6. 백업 복원 → 클라우드 교체
        A._restore = '{"owned":{"EB03-003|EB-03":1,"constructor":1,"__proto__":{"x":1}},"memo":{"EB03-003|EB-03":"복원","__proto__":"y"}}'
        A.click('#imp')
        check('복원 → B 반영', wait(lambda: B.locator('#ownCnt').text_content() == '1' and B.locator('.item[data-key="EB03-003|EB-03"] .own input').is_checked()))
        c = cloud(doc)
        check('복원은 통째 교체(주입 키 사라짐)', set(c['owned']) == {'EB03-003__EB-03'} and c['memo'] == {'EB03-003__EB-03': '복원'}, str(c))

        # 6b. 잘못된 복원 입력은 거부(목록을 지우지 않음)
        before = cloud(doc)
        for bad in ('[]', '{}', '{"owned":[1,2]}', '{"__proto__":{"owned":{}}}', 'null', '123'):
            A._restore = bad
            A.click('#imp')
        time.sleep(1)
        check('잘못된 복원 입력 거부', cloud(doc) == before and A.locator('#ownCnt').text_content() == '1')

        # 6c. 오프라인에서 고치고 창을 닫았다가 온라인으로 다시 열기 → 클라우드에 올라감
        ctx = A.context
        ctx.set_offline(True)
        A.evaluate("window.dispatchEvent(new Event('offline'))")
        key3 = 'OP05-100|OP-05'
        A.locator(f'.item[data-key="{key3}"] .own input').check()
        A.locator(f'.item[data-key="{key3}"] .memo').fill('오프라인 메모')
        A.locator('#q').click()
        time.sleep(1.2)
        check('오프라인 배지', '오프라인' in A.locator('#sync').text_content(), A.locator('#sync').text_content())
        A.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        A.close()
        ctx.set_offline(False)
        A = ctx.new_page()
        A.on('pageerror', lambda e: errors.append(str(e)))
        A.on('dialog', lambda d: d.accept())
        A.goto(url)
        check('오프라인 변경이 재접속 후 클라우드에 반영', wait(lambda: 'OP05-100__OP-05' in cloud(doc)['owned'] and cloud(doc)['memo'].get('OP05-100__OP-05') == '오프라인 메모', 15))
        check('오프라인 변경이 다른 기기에도 반영', wait(lambda: B.locator(f'.item[data-key="{key3}"] .own input').is_checked()))
        check('재접속 화면에도 유지', A.locator(f'.item[data-key="{key3}"] .own input').is_checked())

        # 7. 첫 연결: 클라우드 비어 있고 로컬에 값 → 업로드
        doc2 = 'e2e' + secrets.token_hex(10)
        url, url0 = url.replace(doc, doc2), url
        C = open_page(local={'op-tarot-sp-owned-v1': '{"OP01-016|OP-05":123,"__proto__":{"a":1},"constructor":5}', 'op-tarot-sp-memo-v1': json.dumps({'OP01-016|OP-05': '로컬'})})
        check('기존 45장 key로 저장된 체크가 그대로 보임', C.locator('.item[data-key="OP01-016|OP-05"] .own input').is_checked() and C.locator('.item[data-key="OP01-016|OP-05"] .memo').input_value() == '로컬')
        check('빈 클라우드에 로컬 값 업로드', wait(lambda: (cloud(doc2) or {}).get('memo') == {'OP01-016__OP-05': '로컬'}))
        url = url0

        # 7b. SPEC2: 섹션·금은 키·필터 통계·접기·속도
        secs = A.evaluate("[...document.querySelectorAll('section.sec')].map(s=>s.id)")
        check('큰 섹션 5개 순서', secs == ['sec-tarot', 'sec-wa', 'sec-sp', 'sec-ann2', 'sec-ann3'], str(secs))
        spg = A.evaluate("[...document.querySelectorAll('#sec-sp .set-h')].map(e=>e.firstChild.textContent.split(' ')[0])")
        check('SP 전 시즌 팩 순서 OP-03→OP-18→EB-04→EB-05→PRB-02', spg[0] == 'OP-03' and spg[-3:] == ['EB-04', 'EB-05', 'PRB-02'] and spg == sorted(spg[:-3], key=lambda s: int(s[3:])) + spg[-3:], str(spg))
        a3 = A.evaluate("[...document.querySelectorAll('#sec-ann3 .set-h')].map(e=>e.firstChild.textContent.trim()+'|'+e.nextElementSibling.children.length)")
        check('3주년 소제목 2개(10+8)', a3 == ['3rd ANNIVERSARY SET|10', '부스터 3주년 스페셜 (금·은 배경)|8'], str(a3))
        check('SP 카드에 디자인 배지', A.locator('#sec-sp .item .dz').count() == 93)
        code = lambda k: A.locator(f'.item[data-key="{k}"] .code').text_content()
        jp = lambda k: A.locator(f'.item[data-key="{k}"] .jp').text_content()
        check('주년 세트 카드 번호에 SP 없음', code('OP01-030|ANN2') == 'OP01-030' and code('ST15-005|ANN3') == 'ST15-005', code('ST15-005|ANN3'))
        check('금·은·일반 SP는 SP 유지', code('OP05-119|OP-11|gold') == 'OP05-119 SP' and code('ST18-005|OP-11') == 'ST18-005 SP')
        check('주년 세트는 setKr만', jp('ST15-005|ANN3').endswith('· 3rd ANNIVERSARY SET') and '3rd ANNIV 3rd' not in jp('ST15-005|ANN3')
              and jp('OP01-030|ANN2').endswith('· 2nd ANNIVERSARY SET') and jp('ST18-005|OP-11').endswith('· OP-11 신속의 권'), jp('ST15-005|ANN3'))
        gs = [c['key'] for c in CARDS['cards'] if c['key'].count('|') == 2]
        golds = [k for k in gs if k.endswith('|gold')]
        for k in golds:
            A.locator(f'.item[data-key="{k}"] .own input').check()
        ok = wait(lambda: all(B.locator(f'.item[data-key="{k}"] .own input').is_checked() == k.endswith('|gold') for k in gs))
        cf = cloud(doc)['owned']
        check('금·은 키가 서로 섞이지 않음(B 화면)', ok and len(gs) == 8)
        check('금·은 안전키(__gold/__silver) 분리', all(k.replace('|', '__') in cf for k in golds) and not any(k.replace('|', '__') in cf for k in gs if k.endswith('|silver')))
        # 보유 필터 + 메모 입력 중 원격 변경 (검증 에이전트가 찾은 버그 회귀 테스트)
        B.click('#fOwn button[data-v="own"]')
        T, G, X = 'EB03-003|EB-03', golds[0], 'OP09-096|PRB-02'
        it = lambda pg, k: pg.locator(f'.item[data-key="{k}"]')
        it(B, T).locator('.memo').click(); B.keyboard.press('End'); B.keyboard.type('abc')
        A.locator(f'.item[data-key="{G}"] .own input').uncheck()
        A.locator(f'.item[data-key="{X}"] .own input').check()
        check('입력 중 원격 해제가 보이는 카드에 즉시 반영', wait(lambda: not it(B, G).locator('.own input').is_checked()))
        A.locator(f'.item[data-key="{T}"] .own input').uncheck()
        time.sleep(1.5); B.keyboard.type('def')
        check('입력 중인 카드는 숨겨지지 않고 입력 유지', it(B, T).locator('.memo').input_value().endswith('abcdef') and B.evaluate("document.activeElement.classList.contains('memo')"))
        B.locator('#q').click()
        check('포커스가 빠지면 해제 카드·빈 소제목 정리, 새 보유 카드 표시', wait(lambda: it(B, T).count() == 0 and it(B, G).count() == 0 and it(B, X).count() == 1
              and B.evaluate("[...document.querySelectorAll('.set-h')].every(h=>h.nextElementSibling.querySelector('.item:not([hidden])'))")))
        B.click('#fOwn button[data-v="all"]')
        A.locator(f'.item[data-key="{G}"] .own input').check()
        A.locator(f'.item[data-key="{X}"] .own input').uncheck()
        wait(lambda: it(B, G).locator('.own input').is_checked() and not it(B, X).locator('.own input').is_checked())
        # 필터 통계
        B.click('#fKind button[data-v="ann3"]')
        exp_own = [c for c in CARDS['cards'] if c['kind'] == 'ann3' and c['key'] in golds]
        def won(c):  # template.html의 rawPrice()·won()과 같은 계산
            r = [x for x in ((c.get('snk') or {}).get('A'), (c.get('snk') or {}).get('B')) if x]
            return int(min(r) * CARDS['rate'] / 100 + 0.5) * 100 if r else 0
        exp_val = sum(won(c) for c in exp_own)
        fc, fv = B.locator('#fCnt').text_content(), B.locator('#fOwnVal').text_content()
        check('필터 통계(3주년) 보유 n/m', fc == f'· 이 필터 {len(exp_own)}/18', fc)
        check('필터 통계(3주년) 보유분 가치', fv == f'· 이 필터 {exp_val:,}원', f'{fv} vs {exp_val:,}')
        check('필터 중 카드 수 18', B.locator('.item').count() == 18)
        B.fill('#q', '수배서')
        check('디자인 검색', B.locator('.item').count() == 0 and '0/0' in B.locator('#fCnt').text_content())
        B.click('#fKind button[data-v="all"]')
        n_wanted = sum('수배서' in c['design'] for c in CARDS['cards'])
        check('디자인 검색(전체)', B.locator('.item').count() == n_wanted and n_wanted > 0, f'{B.locator(".item").count()}/{n_wanted}')
        B.fill('#q', '')
        check('필터 해제 시 필터 통계 숨김', B.locator('#fCnt').text_content() == '')
        # 체크 반응 속도 (클릭 → 다음 프레임)
        ms = A.evaluate('''async()=>{const r=[];for(let i=0;i<6;i++){const cb=document.querySelector('.item[data-key="OP03-112|OP-08"] .own input');
          const t=performance.now();cb.click();await new Promise(requestAnimationFrame);r.push(performance.now()-t);}return r}''')
        check('체크 반응 < 100ms', max(ms) < 100, f'최대 {max(ms):.1f}ms, 평균 {sum(ms)/len(ms):.1f}ms')
        # 접기
        A.click('[data-fold="sp"]')
        check('SP 섹션 접기', A.locator('#sec-sp .item').count() == 0 and A.locator('.item').count() == N - 93)
        for s in ('tarot', 'wa', 'ann2', 'ann3'):
            A.click(f'[data-fold="{s}"]')
        check('전부 접어도 머리말·목차·오류 없음', A.locator('.item').count() == 0 and A.locator('.sec-h').count() == 5 and A.locator('.toc a').count() == 5 and not errors)
        A.reload(); A.wait_for_function("document.getElementById('sync').textContent.includes('동기화됨')", timeout=15000)
        check('접기 상태 유지(새로고침)', A.locator('.item').count() == 0)
        for s in ('tarot', 'wa', 'sp', 'ann2', 'ann3'):
            A.click(f'[data-fold="{s}"]')
        check('다시 펼치기', A.locator('.item').count() == N)
        for k in golds:
            A.locator(f'.item[data-key="{k}"] .own input').uncheck()

        # 8. 규칙
        tok = anon_token()
        body = {'fields': {'owned': {'mapValue': {}}}}
        check('규칙: 로그인 + id 16자 이상 생성 허용', http('PATCH', f'{FS}/opTarot/abcdefghijklmnop', body, tok)[0] == 200)
        check('규칙: id 16자 미만 거부', http('PATCH', f'{FS}/opTarot/short', body, tok)[0] == 403)
        check('규칙: 비로그인 읽기 거부', http('GET', f'{FS}/opTarot/{doc}')[0] == 403)
        check('규칙: 삭제 거부', http('DELETE', f'{FS}/opTarot/{doc}', None, tok)[0] == 403)
        check('규칙: 다른 컬렉션 거부', http('PATCH', f'{FS}/other/abcdefghijklmnop', body, tok)[0] == 403)

        # 9. 레이아웃 360 / 1400
        for w in (360, 1400):
            pg = open_page(width=w)
            sw = pg.evaluate('document.documentElement.scrollWidth')
            pg.screenshot(path=str(OUT / f'w{w}.png'))
            check(f'{w}px 가로 넘침 없음', sw <= w, f'scrollWidth {sw}')
        check('전체 페이지 오류 없음', not errors, str(errors))
        br.close()
finally:
    srv.terminate()

bad = [n for n, ok in results if not ok]
print(f'\n{len(results) - len(bad)}/{len(results)} 통과')
sys.exit(1 if bad else 0)
