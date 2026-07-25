# Перекомпоновка `/live` под второй монитор — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Перекомпоновать `web/live.html` по [спеке](../specs/2026-07-25-live-layout-rework-design.md): приборы демотируются в тонкую полосу, стратегия и инженер получают две равновеликие геройские колонки, добавляются пит-круг и спарклайн тренда, резервируется слот live-дельты.

**Architecture:** Изменения — **только в одном файле** `web/live.html`. Сервер, SSE-контракт и поля кадра не трогаются вовсе. Вёрстка перестраивается из сетки `.grid` (3 карточки) в вертикальный стек `.live` (полоса → слот дельты → `.cols` из двух карточек). Новая клиентская логика — чистые `computed` над уже приходящими полями кадра, никаких запросов и никакого состояния сверх массива времён круга.

**Tech Stack:** Vue 3 без сборки (`/static/vendor/vue.global.prod.js`, шаблон прямо в разметке), CSS вручную, шрифты Rajdhani / Barlow Semi Condensed из `web/fonts.css`. Никакого npm-тулчейна — его в проекте нет и не будет.

## Global Constraints

- **Файл ровно один:** `web/live.html`. Ни `iracing_coach/**`, ни `tests/**` в этой работе не меняются. Если задача тянет за собой правку сервера — это сигнал, что задача понята неверно.
- **Палитра только из существующих переменных:** `--bg #0a0a0a`, `--ink #e8e8e8`, `--ink-dim #8a8a8a`, `--accent #ff2d2d`, `--accent-soft #ff7a7a`, `--ok #8fd89a`, `--ok-soft #a9cfb0`, `--field-border rgba(255,255,255,.14)`. Новых цветовых переменных не заводить.
- **Шрифты:** заголовки/цифры — `var(--display)`, текст — `var(--body)`. Внешних запросов страница не делает ни одного (ни CDN, ни шрифтов, ни картинок).
- **Все числовые показания** — `font-variant-numeric: tabular-nums`, иначе цифры дёргаются на каждом кадре.
- **Язык интерфейса — русский**, тексты копируются из спеки дословно: «Топливо — запас», «Темп — последний круг к лучшему», «Δ к лучшему кругу», «▸ Пит не позже кругу N», «Хватает до конца», «нужен круг без боксов».
- **SSE-контракт неприкосновенен:** `stream()` с ретраем, проверка `r.ok`, парсинг `data:`-строк, счётчик `fps`, баннер ошибки, `checkStatus()` — переносятся без единой правки логики.
- **Отдача страницы** остаётся через `_page()` (no-cache) в `api.py` — не трогаем; `test_pages_are_revalidated_by_browser` обязан остаться зелёным.
- **Порог `fuelTight`** (`lapsOfFuel < lapsRemain + 1`) — существующий computed, он сохраняется и переиспользуется; новый цветовой порог «готовь пит» с ним совпадает по определению.

## Решение по краю спеки (принято при написании плана)

Спека в разделе «Сохраняется без изменений» перечисляет «SSE-поток и `applyFrame`, **все поля `f.*`**». Это про **серверный контракт**: сервер не меняется, формат кадра тот же. Но поля, которые после демотации приборов **некому отрисовать**, остаются в `data()` мёртвым грузом. План их удаляет:

- `throttle`, `brake`, `steering`, `steerRange` — педали и руль удалены спекой (п. «Что удаляется»);
- `rpmShift`, `rpmBlink`, `rpmSeen` — существовали только ради тахо-шкалы `.revs`, которую спека режет как косметику.

Кадр по-прежнему приходит со всеми полями — просто клиент читает из него то, что показывает. `speed`, `gear`, `rpm`, `lap`, `lapDistPct`, `timeRemain` и весь топливный блок сохраняются: они живут в полосе и в стратегии.

## File Structure

| Файл | Что с ним | Ответственность после работы |
|------|-----------|------------------------------|
| `web/live.html` | Modify | Вся страница `/live`: стили, шаблон Vue, клиентская логика |
| `docs/superpowers/specs/2026-07-25-live-layout-rework-design.md` | Read-only | Источник требований |
| `.superpowers/brainstorm/776-1784988692/content/live-B-final.html` | Read-only | Утверждённый макет — эталон для глазной сверки |

Дробить `live.html` на отдельные css/js-файлы **не нужно**: страница отдаётся одним `FileResponse`, а идиома проекта (`analysis.html`, `settings.html`, `login.html`) — один самодостаточный файл на страницу.

## Порядок и почему он такой

Задачи 1→6 идут сверху вниз по экрану. После **каждой** задачи страница целиком рабочая: поток идёт, ошибок в консоли нет, ничего не «сломано до следующего коммита». Это важно, потому что автотестов у фронта нет — единственная защита — то, что каждый коммит можно открыть и посмотреть.

---

### Task 1: Приборная полоса и снос демотированных приборов

Самая крупная задача: меняется каркас страницы и удаляется всё, что спека объявила косметикой. После неё на экране — полоса сверху и две старые карточки (Стратегия, Инженер) в две колонки; их внутренности перестраиваются позже.

**Files:**
- Modify: `web/live.html` (стили `:root`…`@media`, шаблон `#app`, `data()`/`computed`/`methods`)

**Interfaces:**
- Consumes: поля кадра `f.speed`, `f.gear`, `f.rpm`, `f.lap`, `f.lap_dist_pct`, `f.session_time_remain`, `f.laps_remain`, `f.phase` (через `status`-кадр)
- Produces: контейнер `.live` и сетка `.cols` (используются задачами 2–5); computed `remainLabel`; CSS-классы `.strip`, `.strip b`, `.strip .sep`, `.pill.flat`, `.fled`

- [ ] **Step 1: Удалить CSS демотированных приборов**

В блоке `<style>` удалить целиком секцию `/* ── приборы ── */` — правила `.revs`, `.revs i`, `.revs i.lit`, `.revs i.lit.shift`, `.revs.blink i.lit`, `@media (prefers-reduced-motion…) { .revs.blink }`, `@keyframes redline`, `.dash`, `.speed`, `.speed .v`, `.speed .u`, `.gear`, `.gear.shift`, `.readouts`, `.readout`, `.readout .k`, `.readout .v`, `.inputs`, `.pedal`, `.pedal .k`, `.pedal .bar`, `.pedal .fill`, `.pedal.gas .fill`, `.pedal.brk .fill`, `.pedal .pct`, `.steer`, `.steer::before`, `.steer .knob`, `.map-slot`, `.map-slot .t`, `.map-slot .s` — вместе с их комментариями.

Также удалить правило `.grid` и `.card.span` (заменяются на `.live`/`.cols` шагом 2).

- [ ] **Step 2: Добавить CSS каркаса и приборной полосы**

Вместо удалённого блока вставить (сразу после правила `.banner`):

```css
  /* ── каркас: полоса → слот дельты → две геройские колонки ────────── */

  .live {
    max-width: 1100px; width: 100%; margin: 0 auto;
    display: flex; flex-direction: column; gap: 14px;
  }
  .cols { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; align-items: start; }

  /* ── приборная полоса ────────────────────────────────────────────── */

  /* Демотированные приборы: пилот их видит в самом симе, здесь они только
     доказывают, что поток живой. Поэтому одна переносимая строка мелким
     кеглем, а не карточка. */
  .strip {
    display: flex; align-items: center; flex-wrap: wrap; gap: 8px 16px;
    padding: 9px 14px; border-radius: 10px;
    font-size: 13px; color: #9c9c9c;
    background: rgba(255, 255, 255, .03);
    border: 1px solid rgba(255, 255, 255, .08);
  }
  .strip b { color: var(--ink); font-weight: 700; font-variant-numeric: tabular-nums; }
  .strip .sep { color: #3a3a3a; }

  /* Пилюля статуса переезжает из топбара в полосу: «поток жив» — такой же
     прибор, как обороты, и жить должно рядом с ними. .flat снимает с неё
     коробку, цвет текста и светодиод остаются от .pill.ok/.bad/.neutral. */
  .pill.flat { padding: 0; background: none; border: none; }

  /* Флаг — точка цвета фазы: подпись читается, но цвет схватывается быстрее. */
  .fled {
    width: 8px; height: 8px; border-radius: 50%;
    display: inline-block; margin-right: 6px; vertical-align: middle;
    background: #7a7a7a;
  }
  .fled.green { background: var(--ok); box-shadow: 0 0 8px rgba(143, 216, 154, .5); }
  .fled.yellow { background: #e8d27a; box-shadow: 0 0 8px rgba(232, 210, 122, .5); }
  .fled.red { background: var(--accent); box-shadow: 0 0 8px rgba(255, 45, 45, .5); }
  .fled.white { background: #e8e8e8; }
  .fled.checkered {
    background: linear-gradient(45deg, #e8e8e8 25%, #2a2a2a 25% 50%, #e8e8e8 50% 75%, #2a2a2a 75%);
    background-size: 4px 4px;
  }
```

- [ ] **Step 3: Заменить каркас шаблона и приборную карточку полосой**

В `<body>` заменить топбар (убрать из него пилюлю), обёртку `.grid` на `.live` и всю карточку «ПРИБОРЫ» на `.strip`. Итог — от `<div class="topbar">` до открывающего тега карточки «СТРАТЕГИЯ»:

```html
  <div class="topbar">
    <div class="topbar-left">
      <a class="back" href="/main">&larr; iRacing Coach</a>
      <span class="crumb">Live</span>
    </div>
  </div>

  <div class="banner" v-if="error">{{ error }}</div>

  <div class="live">

    <!-- ПРИБОРНАЯ ПОЛОСА -->
    <div class="strip">
      <span class="pill flat" :class="pillClass">
        <span class="led"></span>
        <span>{{ statusText }}</span>
        <span class="rate" v-if="streaming">· {{ fps }} к/с</span>
      </span>
      <span class="sep">|</span>
      <template v-if="phaseLabel">
        <span><span class="fled" :class="phase"></span>{{ phaseLabel }}</span>
        <span class="sep">|</span>
      </template>
      <span><b>{{ speedKmh }}</b> км/ч</span>
      <span class="sep">|</span>
      <span>G<b>{{ gearLabel }}</b></span>
      <span class="sep">|</span>
      <span><b>{{ rpmLabel }}</b> об</span>
      <span class="sep">|</span>
      <span>Круг <b>{{ lap ?? '—' }}</b> · {{ lapPctLabel }}</span>
      <span class="sep">|</span>
      <span>Осталось <b>{{ remainLabel }}</b></span>
    </div>

    <div class="cols">
```

Карточки «СТРАТЕГИЯ» и «ИНЖЕНЕР» остаются как есть — они теперь дети `.cols`. Закрывающие теги в конце привести к:

```html
    </div>
  </div>
</div>
```

(`</div>` для `.cols`, `</div>` для `.live`, `</div>` для `#app`).

- [ ] **Step 4: Вычистить мёртвое состояние в `data()`**

Заменить блок `// приборы` в `data()`:

```js
        // приборы — демотированы в полосу
        speed: 0, gear: 0, rpm: 0,
        lap: null, lapDistPct: 0, timeRemain: null,
```

(удалены `rpmShift`, `rpmBlink`, `rpmSeen`, `throttle`, `brake`, `steering`, `steerRange` — их больше некому рисовать, см. «Решение по краю спеки»).

- [ ] **Step 5: Удалить computed тахо-шкалы и руля, добавить `remainLabel`**

Удалить из `computed`: `revScale`, `revSegments`, `revShiftFrom`, `atRedline`, `steerLeft`, `steerLabel` вместе с их комментариями. Удалить из `methods`: `pct`, `pctLabel`.

Добавить в `computed` сразу после `timeRemainLabel`:

```js
      // «Осталось» — кругами, когда лимит кругов известен, иначе временем:
      // в гонке по времени счётчик кругов приходит как признак «лимита нет».
      remainLabel() {
        if (this.lapsRemain !== null) return `${Math.round(this.lapsRemain)} кр.`;
        return this.timeRemainLabel;
      },
```

- [ ] **Step 6: Убрать присвоения удалённых полей в `applyFrame`**

В ветке `f.type === 'telemetry'` заменить блок приборов на:

```js
          this.speed = f.speed ?? 0;
          this.gear = f.gear ?? 0;
          this.rpm = f.rpm ?? 0;
          this.lap = f.lap ?? null;
          this.lapDistPct = f.lap_dist_pct ?? 0;
          this.timeRemain = f.session_time_remain ?? null;
```

Топливный блок выше и ветки `advice`/`status` не трогать.

- [ ] **Step 7: Проверить в браузере**

Поднять демо-стенд (см. «Стенд для проверки» в конце плана), открыть `http://127.0.0.1:8713/live`.

Ожидается: полоса сверху идёт цифрами (скорость/передача/обороты меняются), пилюля «Приём · N к/с» слева, «Круг N · NN%» и «Осталось …» справа; ниже — две старые карточки в две колонки. В консоли браузера — **ни одной** ошибки Vue (`Property "…" was accessed during render but is not defined` означает, что удалено лишнее).

- [ ] **Step 8: Commit**

```bash
git add web/live.html && git commit -m "feat(live): приборы демотированы в тонкую полосу над колонками"
```

---

### Task 2: Слот live-дельты (резерв под Spec 2)

**Files:**
- Modify: `web/live.html`

**Interfaces:**
- Consumes: контейнер `.live` из Task 1
- Produces: `.delta-slot` — место, которое Spec 2 заполнит живым значением

- [ ] **Step 1: Добавить CSS слота**

После секции приборной полосы вставить:

```css
  /* ── слот live-дельты (резерв под Spec 2) ────────────────────────── */

  /* Пунктир — та же идиома, что у прежнего слота карты: честно говорит
     «здесь пока пусто», вместо того чтобы притворяться прибором. */
  .delta-slot {
    display: flex; align-items: center; flex-wrap: wrap; gap: 14px;
    padding: 12px 14px; border-radius: 12px;
    border: 1px dashed rgba(255, 255, 255, .18);
    background: linear-gradient(135deg, rgba(255, 255, 255, .025), rgba(255, 255, 255, .008));
  }
  .delta-slot .lbl {
    font-family: var(--display); font-weight: 600; font-size: 12px;
    letter-spacing: 3px; color: #8a8a8a; text-transform: uppercase;
  }
  .delta-slot .bar {
    flex: 1; min-width: 140px; position: relative;
    height: 12px; border-radius: 6px; background: rgba(255, 255, 255, .05);
  }
  .delta-slot .bar::before {
    content: ''; position: absolute; left: 50%; top: -3px;
    width: 1px; height: 18px; background: rgba(255, 255, 255, .2);
  }
  .delta-slot .soon { font-size: 12px; color: #6f6f6f; }
```

- [ ] **Step 2: Добавить разметку слота**

В шаблоне между закрывающим `</div>` полосы `.strip` и открывающим `<div class="cols">`:

```html
    <!-- СЛОТ LIVE-ДЕЛЬТЫ — резерв под Spec 2 -->
    <div class="delta-slot">
      <span class="lbl">Δ к лучшему кругу</span>
      <span class="bar"></span>
      <span class="soon">появится отдельным этапом</span>
    </div>
```

- [ ] **Step 3: Проверить в браузере**

Перезагрузить `/live`. Ожидается: между полосой и колонками — пунктирная полоса во всю ширину с подписью «Δ К ЛУЧШЕМУ КРУГУ», серой шкалой с засечкой посередине и пометкой справа. Ничего не мигает и не претендует на живое значение.

- [ ] **Step 4: Commit**

```bash
git add web/live.html && git commit -m "feat(live): зарезервирован слот live-дельты под Spec 2"
```

---

### Task 3: Стратегия — герой запаса топлива, пит-круг, мелкая сетка

**Files:**
- Modify: `web/live.html`

**Interfaces:**
- Consumes: `.cols` из Task 1; поля `fuel`, `fuelPerLap`, `lapsOfFuel`, `lapsRemain`, `fuelToFinish`, `lastLap`, `lap`
- Produces: CSS `.k`, `.sub`, `.hero`, `.hero.ok/.warn/.bad/.dim`, `.pit`, `.mini`; методы `signed(v, d)`, `litres(v)`; computed `fuelMargin`, `fuelHeroValue`, `fuelHeroUnit`, `fuelHeroClass`, `pitText`, `pitCalm`, `fuelSub` (задача 4 переиспользует `.hero` и `signed`)

- [ ] **Step 1: Заменить CSS секции стратегии**

Удалить блок `/* ── стратегия ── */` целиком (правила `.nums`, `.num .k`, `.num .v`, `.num .v.dim`, `.num .v.warn`, `.num .hint`) и вставить на его место:

```css
  /* ── геройские числа стратегии ───────────────────────────────────── */

  .k { font-size: 11px; letter-spacing: 2px; color: var(--ink-dim); text-transform: uppercase; }
  .sub { font-size: 12px; color: #6f6f6f; margin-top: 6px; line-height: 1.4; }

  .hero {
    font-family: var(--display); font-weight: 700; font-size: 44px; line-height: .9;
    letter-spacing: -1.5px; margin-top: 5px; font-variant-numeric: tabular-nums;
  }
  .hero small { font-size: 15px; font-weight: 600; letter-spacing: 0; color: var(--ink-dim); }
  .hero.ok { color: var(--ok); }
  .hero.warn { color: var(--accent-soft); }
  .hero.bad { color: var(--accent); }
  .hero.dim { color: #5a5a5a; }

  /* Пит-круг — единственная строка на странице, которая говорит «сделай»,
     поэтому она акцентная, а «хватает до конца» — наоборот, спокойная. */
  .pit { font-size: 14px; font-weight: 600; color: #e8a0a0; margin-top: 8px; }
  .pit.calm { color: var(--ok-soft); }

  .mini {
    display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px 14px;
    padding-top: 14px; border-top: 1px solid rgba(255, 255, 255, .07);
  }
  .mini .v {
    font-family: var(--display); font-weight: 700; font-size: 18px; margin-top: 3px;
    font-variant-numeric: tabular-nums;
  }
  .mini .v.dim { color: #5a5a5a; }
```

- [ ] **Step 2: Заменить внутренности карточки «СТРАТЕГИЯ»**

Заменить блок `<div class="nums">…</div>` внутри карточки (заголовок `card-head` со `<span class="card-dot" :class="fuelTight ? 'accent' : ''">` оставить как есть) на:

```html
      <div>
        <div class="k">Топливо — запас</div>
        <div class="hero" :class="fuelHeroClass">
          {{ fuelHeroValue }}<small v-if="fuelHeroUnit"> {{ fuelHeroUnit }}</small>
        </div>
        <div class="pit" :class="{ calm: pitCalm }" v-if="pitText">{{ pitText }}</div>
        <div class="sub">{{ fuelSub }}</div>
      </div>

      <div class="mini">
        <div><div class="k">Бак</div><div class="v">{{ litres(fuel) }}</div></div>
        <div>
          <div class="k">Долить</div>
          <div class="v" :class="{ dim: fuelToFinish === null }">{{ litres(fuelToFinish) }}</div>
        </div>
        <div>
          <div class="k">Последний</div>
          <div class="v" :class="{ dim: !lastLap }">{{ lapTime(lastLap) }}</div>
        </div>
      </div>
```

Блок темпа и спарклайн встанут между ними в Task 4.

- [ ] **Step 3: Добавить методы `signed` и `litres`**

В `methods`, сразу после `fmt`:

```js
      // Знак пишем явно и типографским минусом: «−2.3» и «+0.4» читаются
      // краем глаза, «-2.3»/«2.3» — нет.
      signed(v, d) {
        if (v === null || v === undefined) return '—';
        const s = Number(v).toFixed(d);
        return v > 0 ? `+${s}` : s.replace('-', '\u2212');
      },
      litres(v) { return (v === null || v === undefined) ? '—' : `${Number(v).toFixed(2)} л`; },
```

- [ ] **Step 4: Добавить computed запаса топлива и пит-круга**

В `computed`, после существующего `fuelTight`:

```js
      // Маржа: сколько кругов топлива сверх того, что осталось ехать.
      // null — когда одна из половин неизвестна (нет чистого круга либо
      // сессия без лимита кругов); это «не знаю», а не «ноль».
      fuelMargin() {
        if (this.lapsOfFuel === null || this.lapsRemain === null) return null;
        return this.lapsOfFuel - this.lapsRemain;
      },
      fuelHeroValue() {
        if (this.lapsOfFuel === null) return '—';
        if (this.lapsRemain === null) return this.lapsOfFuel.toFixed(1);
        return this.signed(this.fuelMargin, 1);
      },
      fuelHeroUnit() {
        if (this.lapsOfFuel === null) return '';
        // Без лимита кругов маржи нет — показываем сам запас, и подпись обязана
        // сказать, что это запас, а не дефицит.
        return this.lapsRemain === null ? 'круга запаса' : 'круга';
      },
      fuelHeroClass() {
        if (this.lapsOfFuel === null) return 'dim';
        const m = this.fuelMargin;
        if (m === null) return '';
        if (m < 0) return 'bad';
        return m < 1 ? 'warn' : 'ok';
      },
      // Пит-круг переводит запас в действие. Работает и без лимита кругов:
      // топливо всё равно кончится, оценка по floor(lapsOfFuel) валидна.
      pitCalm() {
        return this.lapsOfFuel !== null && this.lapsRemain !== null
          && this.lapsOfFuel >= this.lapsRemain;
      },
      pitText() {
        if (this.lapsOfFuel === null || this.lap === null) return '';
        if (this.pitCalm) return 'Хватает до конца';
        return `▸ Пит не позже кругу ${this.lap + Math.floor(this.lapsOfFuel)}`;
      },
      fuelSub() {
        if (this.lapsOfFuel === null) return 'нужен круг без боксов';
        const parts = [`${this.lapsOfFuel.toFixed(1)} хватит`];
        if (this.lapsRemain !== null) parts.push(`${Math.round(this.lapsRemain)} до конца`);
        if (this.fuelPerLap !== null) parts.push(`${this.fuelPerLap.toFixed(2)} л/круг`);
        return parts.join(' · ');
      },
```

- [ ] **Step 5: Проверить все ветки запаса топлива в консоли браузера**

На открытой `/live` в консоли DevTools прогнать состояния вручную (`app` — корневой инстанс; если он не выставлен глобально, взять `document.querySelector('#app').__vue_app__._instance.proxy`):

```js
const p = document.querySelector('#app').__vue_app__._instance.proxy;
p.lapsOfFuel = null; p.lapsRemain = 9; p.lap = 12;   // «—», dim, «нужен круг без боксов», пит-строки нет
p.lapsOfFuel = 6.7;  p.lapsRemain = null;            // «6.7 круга запаса», нейтраль, «▸ Пит не позже кругу 18»
p.lapsOfFuel = 6.7;  p.lapsRemain = 9;               // «−2.3 круга», красный, «▸ Пит не позже кругу 18»
p.lapsOfFuel = 9.5;  p.lapsRemain = 9;               // «+0.5 круга», тёплый (--accent-soft), «Хватает до конца» спокойным
p.lapsOfFuel = 12;   p.lapsRemain = 9;               // «+3.0 круга», зелёный, «Хватает до конца»
```

Каждая строка проверяется глазом до следующей. Поток перетрёт значения на следующем же кадре — это нормально: важно, что вёрстка отработала каждое состояние.

- [ ] **Step 6: Commit**

```bash
git add web/live.html && git commit -m "feat(live): запас топлива героем, пит-круг, мелкая сетка деталей"
```

---

### Task 4: Темп — герой дельты и спарклайн тренда

**Files:**
- Modify: `web/live.html`

**Interfaces:**
- Consumes: `.hero`, `.k`, `.sub` и метод `signed` из Task 3; поля `paceDelta`, `lastLap`
- Produces: состояние `lapTimes: []`, computed `paceHeroValue`, `paceHeroClass`, `lapBars`; CSS `.trend`, `.spark`

- [ ] **Step 1: Добавить CSS спарклайна**

После секции геройских чисел:

```css
  /* ── тренд времён круга ──────────────────────────────────────────── */

  .trend { margin-top: 12px; }
  .trend .k { display: block; margin-bottom: 6px; }
  /* Выше столбик — медленнее круг: угасание темпа читается как подъём. */
  .spark { display: flex; align-items: flex-end; gap: 3px; height: 34px; }
  .spark i { flex: 1; border-radius: 2px 2px 0 0; background: rgba(143, 216, 154, .5); }
  .spark i.slow { background: rgba(255, 122, 122, .7); }
```

- [ ] **Step 2: Добавить блок темпа в карточку «СТРАТЕГИЯ»**

Между блоком запаса топлива и `<div class="mini">`:

```html
      <div>
        <div class="k">Темп — последний круг к лучшему</div>
        <div class="hero" :class="paceHeroClass">{{ paceHeroValue }}</div>

        <div class="trend">
          <template v-if="lapBars.length">
            <span class="k">Темп по кругам (посл. {{ lapBars.length }})</span>
            <div class="spark">
              <i v-for="b in lapBars" :key="b.key" :class="{ slow: b.slow }" :style="{ height: b.height }"></i>
            </div>
          </template>
          <template v-else>
            <span class="k">Темп по кругам</span>
            <div class="sub">копим круги — нужно хотя бы два закрытых</div>
          </template>
        </div>
      </div>
```

- [ ] **Step 3: Добавить накопитель времён круга**

В `data()`, в блок стратегии, добавить поле:

```js
        // окно последних времён круга для спарклайна — единственное состояние,
        // которого нет в кадре: сервер шлёт только последний круг
        lapTimes: [],
```

В `applyFrame`, в ветке `telemetry`, сразу после `this.lastLap = f.last_lap_time;`:

```js
          // Новый круг — это НОВОЕ значение last_lap_time, а не новый кадр:
          // одно и то же время приходит десятки раз подряд весь следующий круг.
          const lt = f.last_lap_time;
          if (lt && lt > 0 && lt !== this.lapTimes[this.lapTimes.length - 1]) {
            this.lapTimes = [...this.lapTimes, lt].slice(-8);
          }
```

- [ ] **Step 4: Добавить computed темпа и столбиков**

В `computed`, после `fuelSub`:

```js
      paceHeroValue() { return this.paceDelta === null ? '—' : this.signed(this.paceDelta, 3); },
      paceHeroClass() {
        if (this.paceDelta === null) return 'dim';
        return this.paceDelta < 0 ? 'ok' : 'warn';
      },
      // Нормируем по окну, а не по абсолютной шкале: разброс кругов — доли
      // секунды при времени за минуту, иначе все столбики одной высоты.
      // Пол в 25% оставляет самый быстрый круг видимым, а не нулевым.
      lapBars() {
        const xs = this.lapTimes;
        if (xs.length < 2) return [];
        const min = Math.min(...xs);
        const max = Math.max(...xs);
        const span = (max - min) || 1;
        return xs.map((t, i) => ({
          key: i,
          height: `${25 + Math.round(((t - min) / span) * 75)}%`,
          slow: t > min * 1.005,
        }));
      },
```

- [ ] **Step 5: Проверить тренд и дельту в консоли браузера**

```js
const p = document.querySelector('#app').__vue_app__._instance.proxy;
p.paceDelta = -0.123;                                    // зелёный «−0.123»
p.paceDelta = 0.412;                                     // тёплый «+0.412»
p.paceDelta = null;                                      // серый «—»
p.lapTimes = [];                                         // «копим круги — нужно хотя бы два закрытых»
p.lapTimes = [74.9];                                     // то же (одного круга мало)
p.lapTimes = [74.9, 74.8, 75.1, 75.0, 75.4, 75.6, 76.2, 76.8];
// восемь столбиков, растут слева направо, последние — тёплым (.slow)
```

Отдельно на живом потоке: дождаться двух закрытых кругов и убедиться, что столбики появляются сами, а не только руками.

- [ ] **Step 6: Commit**

```bash
git add web/live.html && git commit -m "feat(live): темп героем и спарклайн последних восьми кругов"
```

---

### Task 5: Инженер — текущая реплика отдельно от ленты

**Files:**
- Modify: `web/live.html`

**Interfaces:**
- Consumes: массив `advice` и `eventLabel` (без изменений), `.card` из Task 1
- Produces: CSS `.call`; структура карточки инженера — финальная

- [ ] **Step 1: Обновить CSS секции инженера**

Заменить блок `/* ── инженер ── */` на:

```css
  /* ── инженер ─────────────────────────────────────────────────────── */

  /* Последняя реплика вынесена из ленты: краем глаза читается одна строка,
     а не список, в котором надо ещё найти свежую. */
  .call { border-left: 2px solid rgba(255, 45, 45, .6); padding: 2px 0 2px 13px; }
  .call .text { font-size: 16px; line-height: 1.4; color: #ececec; margin-top: 5px; }

  .feed { display: flex; flex-direction: column; gap: 10px; max-height: 300px; overflow-y: auto; }
  .msg { border-left: 2px solid rgba(255, 45, 45, .32); padding: 6px 0 6px 13px; }
  .msg .text { font-size: 13px; line-height: 1.45; margin-top: 4px; color: #c9c9c9; }
  .call .meta, .msg .meta {
    display: flex; gap: 10px; align-items: baseline;
    font-size: 10px; letter-spacing: 2px; color: #6f6f6f; text-transform: uppercase;
  }
  .empty { font-size: 13px; color: #6f6f6f; line-height: 1.5; }
```

- [ ] **Step 2: Разделить текущую реплику и ленту в шаблоне**

Заменить содержимое карточки «ИНЖЕНЕР» ниже `card-head` на:

```html
      <div v-if="!advice.length" class="empty">
        Инженер выходит на связь по событиям: закрытый круг, смена флага, вылет,
        топливо впритык. Пока таких не было.
      </div>

      <template v-else>
        <div class="call">
          <div class="meta">
            <span>{{ eventLabel(advice[0].event) }}</span><span>{{ advice[0].at }}</span>
          </div>
          <div class="text">{{ advice[0].text }}</div>
        </div>

        <div class="feed" v-if="advice.length > 1">
          <div v-for="a in advice.slice(1)" :key="a.id" class="msg">
            <div class="meta"><span>{{ eventLabel(a.event) }}</span><span>{{ a.at }}</span></div>
            <div class="text">{{ a.text }}</div>
          </div>
        </div>
      </template>
```

`card-head` (точка, заголовок, счётчик `advice.length`) не трогать — он уже такой, каким его хочет спека.

- [ ] **Step 3: Проверить пустое состояние, одну реплику и ленту**

```js
const p = document.querySelector('#app').__vue_app__._instance.proxy;
p.advice = [];                                                          // текст пустого состояния
p.advice = [{ id: 1, event: 'fuel_marginal', text: 'Топлива на 6.7 круга, до конца 9 — впритык, готовь пит.', at: '14:32' }];
// одна крупная реплика с красной чертой, ленты нет
p.advice = [
  { id: 3, event: 'lap_completed', text: 'Круг 1:14.9, дельта −0.12.', at: '14:32' },
  { id: 2, event: 'flag_change', text: 'Флаг: зелёный.', at: '14:29' },
  { id: 1, event: 'off_track', text: 'Сход с трассы — аккуратно возвращайся.', at: '14:27' },
];
// сверху крупная «Круг 1:14.9…», ниже две мелкие в ленте
```

- [ ] **Step 4: Commit**

```bash
git add web/live.html && git commit -m "feat(live): текущая реплика инженера отделена от ленты"
```

---

### Task 6: Адаптив и приёмка

**Files:**
- Modify: `web/live.html`

**Interfaces:**
- Consumes: всё, что собрано задачами 1–5
- Produces: финальная страница

- [ ] **Step 1: Заменить медиазапросы**

Существующий блок

```css
  @media (max-width: 860px) {
    .grid { grid-template-columns: 1fr; }
    .dash { grid-template-columns: 1fr auto; gap: 18px; }
    .readouts { grid-column: 1 / -1; }
    .speed .v { font-size: 64px; }
  }
  @media (max-width: 520px) {
    .topbar { flex-direction: column; align-items: flex-start; }
  }
```

заменить на

```css
  /* Основной сценарий — широкий второй монитор. Уже 900px колонки становятся
     теснее пользы: складываем в стек, стратегия выше инженера. */
  @media (max-width: 900px) {
    .cols { grid-template-columns: 1fr; }
  }
  @media (max-width: 520px) {
    .topbar { flex-direction: column; align-items: flex-start; }
    .strip { font-size: 12px; gap: 6px 12px; }
    .strip .sep { display: none; }
    .hero { font-size: 36px; }
    .mini { grid-template-columns: 1fr 1fr; }
  }
```

- [ ] **Step 2: Проверить три ширины**

На демо-стенде посмотреть `/live` в 1280×800 (две колонки), 880 (стек: стратегия над инженером, полоса переносится, слот дельты во всю ширину), 380 (телефонный фолбэк: разделители полосы скрыты, герои мельче, мелкая сетка в две колонки). Горизонтальной прокрутки страницы не должно быть ни на одной ширине.

- [ ] **Step 3: Сверить с макетом**

Открыть рядом `.superpowers/brainstorm/776-1784988692/content/live-B-final.html` и проверить по пунктам: порядок элементов полосы; пунктирный слот дельты; слева «Топливо — запас» героем, под ним пит-строка и подстрока «X хватит · Y до конца · Z л/круг»; ниже «Темп — последний круг к лучшему» героем и спарклайн; внизу три мелких показания; справа — крупная реплика и лента под ней.

- [ ] **Step 4: Убедиться, что мёртвых классов не осталось**

```bash
grep -nE '\.(revs|dash|speed|gear|readouts?|inputs|pedal|steer|map-slot|nums|num|grid)\b' web/live.html
```

Ожидается: ни одного совпадения от удалённых блоков. Найденное — недоделанная чистка Task 1/3, а не «и так сойдёт».

- [ ] **Step 5: Прогнать серверные тесты**

```bash
uv run pytest -q
```

Ожидается: столько же зелёных, сколько до работы (изменён только `web/live.html`); `test_live_page_served` и `test_pages_are_revalidated_by_browser` зелёные.

- [ ] **Step 6: Commit**

```bash
git add web/live.html && git commit -m "feat(live): адаптив перекомпонованной страницы под узкие экраны"
```

---

## Стенд для проверки

Живого сима под рукой может не быть, а `api.py` жёстко поднимает `IrsdkSource`. Для глазной проверки — подменить движок процесса на `ReplaySource` поверх реальной записи. Файл создаётся **вне репозитория**, в скретчпаде сессии:

```python
# live_demo.py — демо-стенд /live на записанной телеметрии, в репозиторий не входит
from pathlib import Path

import iracing_coach.api as api
from iracing_coach.realtime.engine import Engine
from iracing_coach.realtime.source import ReplaySource

IBT = sorted(Path.home().joinpath("Documents/iRacing/telemetry").glob("*.ibt"))[-1]
# interval_s=0.05 — темп, близкий к симу; telemetry_hz=20 — как в api.py
api._live = Engine(ReplaySource(IBT, interval_s=0.05), telemetry_hz=20.0)

app = api.app
```

Запуск (порт 8713, чтобы не спорить с рабочим 8712 из `.claude/launch.json`):

```bash
uv run uvicorn live_demo:app --port 8713 --app-dir "C:/Users/B-ZONE/AppData/Local/Temp/claude/C--Users-B-ZONE-PycharmProjects-IRacingProject/24619729-7af9-4412-af30-9fb61414a878/scratchpad"
```

Движок поднимается по первой подписке, то есть при открытии `/live`. Топливные поля появятся после первого закрытого круга записи — до этого «—» и «нужен круг без боксов» и есть правильная картинка. Реплики инженера идут шаблонные (адвайзер не подключён) — этого хватает, чтобы проверить и текущую реплику, и ленту.

## Границы работы

- **Live-дельта** (значение в зарезервированном слоте) — Spec 2, серверная фича. В этой работе слот пустой и честно об этом говорит.
- **Карта трассы**, шинные температуры, счётчик инцидентов — вне области, отдельные проекты.
- **Другие страницы** (`analysis`, `settings`, `login`, `main`) не трогаются: перекомпоновка касается только `/live`.
