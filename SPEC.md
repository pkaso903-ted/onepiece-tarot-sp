# 원피스 카드 「타로 시리즈」 SP 컬렉션 체크리스트 — 깃허브 페이지 + 체크 동기화

## 목표
기존 단일 HTML 체크리스트(`src/old_template_reference.html`, 데이터는 `__DATA__` 자리에 들어가던 구조)를
깃허브 페이지(공개 저장소 `pkaso903-ted/onepiece-tarot-sp`)에 올릴 수 있는 정적 사이트로 다시 만든다.
집·회사 등 **어느 PC·휴대폰에서 열어도 같은 보유 체크와 메모가 보이도록** Firestore로 동기화한다.

## 입력
- `src/cards.json` : `{updated, rate, cards:[...]}` 45장. 카드 필드는 기존 템플릿의 DATA와 같다
  (key, kind[tarot|wa], set, setKr, code, jp, kr, img, snk, kream, daangn, cafe, links, rate).
  `img`는 이제 base64가 아니라 `img/<파일명>.jpg` 상대경로다. 원본 이미지는 `src/img/`.
- `kream`은 다음 형태가 섞여 있다: `{url, ask, trades|null, asks|null, bids|null}` / `{url:null, ask:null, none:true}`(크림 상품 없음) .
  none이면 「크림 상품 없음」 + 검색 링크를 보여 준다.
- Firebase 설정은 `/Users/ted/orca/banquet-planner/src/template.html`의 `FB_CFG`(프로젝트 daily-english-jmh)를 그대로 쓴다.
  익명 인증 + Firestore 모듈 동적 import 방식도 그 파일(727~800행 부근)을 참고한다.

## 출력 (저장소 루트)
- `build.py` : `src/template.html` + `src/cards.json` → 루트 `index.html` 생성, `src/img/*` → 루트 `img/` 복사.
- `src/template.html` : 기존 화면을 그대로 옮긴 새 템플릿(디자인·문구·기능 유지).
- `index.html`, `img/` : 빌드 결과(커밋 대상).
- `firestore.rules.snippet` : 추가할 규칙 블록만 적은 파일.
- `DONE.md` : 한 일, 테스트 결과, 남은 제약.
- git init + 첫 커밋까지만. **원격 저장소 생성·push·규칙 배포는 하지 마라**(사용자 승인 뒤 Aside가 한다).

## 유지할 기능 (기존과 동일)
타로 무늬/화(和) 무늬 필터, 보유/미보유 필터, 수록팩순·가격순 정렬, 검색, 이미지 클릭 확대, 카드별 보유 체크·메모,
보유 수/진행 막대, 보유분 가치·미보유분 구매 예상(스니덩 미등급 최저가 × 환율), 백업 복사·복원 버튼,
스니덩/크림/당근/카페 4줄 시세 표, 하단 주석. 밝은 테마, 한국어. `<meta name="robots" content="noindex">` 추가.

## 새 기능: 클라우드 동기화
- 문서 경로 `opTarot/<20자 이상 무작위 id>` 하나(빌드 상수). 필드: `owned: {<안전키>: timestamp}`, `memo: {<안전키>: text}`, `updatedAt`.
- 카드 key(예 `ST18-005|OP-11`)는 Firestore 필드 경로에 못 쓰는 문자가 있으니 안전키로 변환(예 `ST18-005__OP-11`, 영숫자·`_`·`-`만).
  `constructor`/`__proto__` 같은 값이 와도 화면이 죽지 않게 할 것(알 수 없는 키는 무시).
- 체크/해제/메모 입력 시 해당 필드만 갱신(해제는 deleteField). 메모는 입력 멈춘 뒤 0.8초 디바운스.
- `onSnapshot`으로 다른 기기 변경을 실시간 반영. localStorage에도 캐시해 오프라인·로딩 중에도 보이게.
- 첫 연결 때 클라우드 문서가 비어 있고 이 브라우저 localStorage(키 `op-tarot-sp-owned-v1`, `op-tarot-sp-memo-v1`)에 값이 있으면 그 값을 올린다.
- 헤더에 상태 배지: 「☁ 동기화됨」/「연결 중…」/「오프라인(이 기기에만 저장)」.
- 백업 복원(붙여넣기) 시 클라우드에도 반영.

## Firestore 규칙 (추가분만, 기존 profiles·shanghai2027·banquet10 규칙은 건드리지 않음)
```
match /opTarot/{docId} {
  allow read, create, update: if request.auth != null && docId.size() >= 16;
  allow delete: if false;
}
```

## 검증 (DONE.md에 결과 적기)
1. `python3 build.py` 후 `index.html`이 45장, 이미지 45개 모두 로드.
2. Firebase 에뮬레이터(가능하면)로: 두 브라우저 컨텍스트에서 A가 체크 → B에 반영, 메모 동기화, 해제 반영, 이상한 키 주입 시 오류 없음, 규칙상 docId 16자 미만·delete 거부.
   에뮬레이터를 못 쓰면 그 사실을 적고 로컬 로직 단위 검증만.
3. 360px·1400px 폭에서 레이아웃 깨짐 없음.
