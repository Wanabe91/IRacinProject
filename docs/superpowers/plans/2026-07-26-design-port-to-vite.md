# Перенос дизайна в Vite+Vue — план реализации

> **Для агентов:** ОБЯЗАТЕЛЬНАЯ СУБ-СКИЛЛ: `superpowers:subagent-driven-development`
> (рекомендуется) или `superpowers:executing-plans` — выполнять задача за задачей.
> Шаги помечены чекбоксами (`- [ ]`) для отслеживания.

**Цель:** перенести визуальный язык страниц `web/*.html` в SPA `frontend/`
так, чтобы общий вид не потерялся ни на одной из шести страниц, а структура
стала компонентной.

**Архитектура:** `web/*.html` — эталон дизайна, `frontend/src` — цель. Три слоя:
(1) `shared/styles` — токены, база, вся анимация; (2) `shared/ui` — знак,
фоновая сцена, верхняя панель, то есть то, что дублировалось между страницами;
(3) `pages/*` — CSS страницы переносится дословно в `<style scoped>`
соответствующего компонента. Улучшения допускаются только там, где они не
меняют отрисовку: единые имена токенов, снятие дублей, компонентные состояния.

**Стек:** Vite 8, Vue 3.5 (SFC, `<script setup lang="ts">`), vue-router 4,
Pinia 4, TypeScript. Бэкенд — FastAPI, уже отдаёт `web/dist/index.html` на все
маршруты страниц.

## Глобальные ограничения

- **Дизайн — эталон.** Каждое значение цвета, размера, тени, тайминга берётся
  из `web/*.html` дословно. Улучшать можно структуру и имена, не отрисовку.
- **Канонический набор токенов** (единственный `:root`, файл
  `src/shared/styles/tokens.css`). Одноимённые токены в исходниках расходятся,
  поэтому каноникализация именованная, а не «взять первое попавшееся»:

  | токен | значение | откуда |
  |---|---|---|
  | `--bg` | `#0a0a0a` | все страницы |
  | `--ink` | `#f2f2f2` | analysis, login, main, profile |
  | `--ink-2` | `#e8e8e8` | live и settings используют его как основной текст (там он назывался `--ink`) |
  | `--ink-3` | `#b8b8b8` | analysis |
  | `--ink-dim` | `#9c9c9c` | login, main |
  | `--muted` | `#8a8a8a` | analysis (`--muted`) + live/profile/settings (`--ink-dim`) — одно значение, одно имя |
  | `--good` | `#8fd89a` | analysis (`--good`) + live/profile/settings (`--ok`) |
  | `--good-soft` | `#a9cfb0` | live, settings (`--ok-soft`) |
  | `--bad` | `#ff6b6b` | analysis |
  | `--accent` | `#ff2d2d` | все, где есть |
  | `--accent-soft` | `#ff7a7a` | live, profile, settings |
  | `--display` | `'Rajdhani', 'Segoe UI Semibold', sans-serif` | все |
  | `--body` | `'Barlow Semi Condensed', 'Segoe UI', sans-serif` | все |
  | `--panel` | `linear-gradient(135deg, rgba(255,255,255,.04), rgba(255,255,255,.015))` | analysis |
  | `--panel-strong` | `linear-gradient(135deg, rgba(255,255,255,.055), rgba(255,255,255,.02))` | analysis |
  | `--edge` | `rgba(255,255,255,.09)` | analysis |
  | `--field-bg` | `rgba(255, 255, 255, .03)` | settings |
  | `--field-border` | `rgba(255, 255, 255, .14)` | settings |

  **Правило подстановки при переносе:** на live и settings каждое `var(--ink)`
  из исходника становится `var(--ink-2)`; на live, profile, settings каждое
  `var(--ink-dim)` становится `var(--muted)`; `var(--ok)` → `var(--good)`,
  `var(--ok-soft)` → `var(--good-soft)`. Без этой замены страницы посветлеют.
- **`--accent` — редкий акцент, не заливка.** Красный в макете встречается
  только точкой апекса в знаке, live-индикатором и негативными значениями.
  Основные кнопки светлые (`#f0f0f0` на `#111`). Ни одной новой красной
  кнопки не добавлять.
- **Ничего внешнего.** Ни одного запроса за пределы origin: шрифты и видео
  лежат в `frontend/public/`.
- **Доступность как в исходниках:** каждый перенесённый блок
  `@media (prefers-reduced-motion: reduce)` и `@media (max-width: …)` едет
  вместе со своей страницей. Ни один не теряется.
- **Один знак на весь сайт.** После Задачи 2 SVG-марка существует ровно в
  одном файле. `CLAUDE.md` требовал синхронизации двух копий — требование
  снимается тем, что копий больше нет.
- **Язык:** комментарии и документация — русские, интерфейсные подписи — как в
  исходной странице (там английские), сообщения об ошибках — как в исходной.
- **Сборку в коммиты задач не включать.** `web/dist/**` отслеживается git с
  Задачи 0.5, и `npm run build` каждый раз перезаписывает минифицированный
  бандл. Если такой файл попадёт в коммит задачи, её диф утонет в
  сгенерированном шуме и ревью не увидит настоящую правку. Поэтому: собирать
  для проверки можно и нужно, но `web/dist` не индексировать — коммить только
  свои файлы, поимённо (`git add <путь>`, никогда `git add -A`). Пересоберёт и
  закоммитит сборку один раз Задача 11. Проверка перед коммитом:
  `git status --short web/dist` должен быть пуст или содержать только
  неиндексированные изменения.

---

## Структура файлов

Создаётся:

| файл | ответственность |
|---|---|
| `frontend/src/shared/styles/tokens.css` | единственный `:root` с канониклом из таблицы выше |
| `frontend/src/shared/styles/base.css` | reset, `body`, `a`, `button`, скроллбары |
| `frontend/src/shared/styles/motion.css` | все `@keyframes` + глобальный `prefers-reduced-motion` |
| `frontend/src/shared/styles/chrome.css` | общая обвязка страниц: `.wrap`, `.topbar`, `.back`, `.crumb`, `.banner`, статусные `.ok`/`.bad`/`.accent`/`.muted` |
| `frontend/src/shared/ui/BrandMark.vue` | SVG-знак с прорисовкой дуг и точкой апекса, проп `size` |
| `frontend/src/shared/ui/AmbientBackdrop.vue` | фоновая сцена: видео, заливки, sweeps, виньетка; проп `variant: 'panel' \| 'stage'` |
| `frontend/src/shared/ui/TopBar.vue` | верхняя панель с «назад» и хлебной крошкой |
| `frontend/scripts/reference-server.mjs` | статический сервер эталонных `web/*.html` для визуального сравнения |

Правится: `frontend/index.html`, `frontend/src/App.vue`, `frontend/src/main.ts`,
`frontend/src/app/router/index.ts`, все шесть `src/pages/*/*.vue`, все четыре
`src/widgets/*/*.vue`, `frontend/package.json`, `CLAUDE.md`, `README.md`.

Удаляется (мусор шаблона Vite): `frontend/src/components/HelloWorld.vue`,
`frontend/src/style.css`, `frontend/src/assets/{vite.svg,vue.svg,hero.png}`,
`frontend/public/icons.svg`, `frontend/src/shared/styles/main.css` (разъезжается
на четыре файла выше).

Удаляется в последнюю очередь (Задача 12, только после приёмки всех страниц):
`web/*.html`.

---

## Задача 0: стенд визуального сравнения

Без этого стенда «не потерять общий вид» проверить нечем: эталонные страницы
сейчас не отдаются вовсе — `_page()` в `iracing_coach/api.py:1133` при наличии
`web/dist/index.html` игнорирует имя файла, а `web/vendor/vue.global.prod.js`
удалён из рабочей копии.

**Файлы:**
- Создать: `frontend/scripts/reference-server.mjs`
- Изменить: `frontend/package.json` (скрипт `reference`)
- Восстановить: `web/vendor/vue.global.prod.js` (из HEAD)

**Интерфейсы:**
- Отдаёт: эталон на `http://127.0.0.1:8799/<page>.html`, новое приложение на
  `http://127.0.0.1:5173/<route>`. Все последующие задачи сравнивают эту пару.

- [x] **Шаг 1: вернуть vendor-Vue, без него эталонные страницы пустые**

```bash
git checkout HEAD -- web/vendor/vue.global.prod.js
```

- [x] **Шаг 2: написать сервер эталона**

Страницы ссылаются на ассеты абсолютно (`/static/fonts.css`,
`/static/track_loop.webm`, `/static/vendor/vue.global.prod.js`), поэтому
`web/` монтируется и в корень, и в `/static`. Запросы `/api/*`
проксируются на живой бэкенд — иначе Vue-страницы эталона покажут баннер
ошибки вместо данных, и сравнивать будет нечего.

Создать `frontend/scripts/reference-server.mjs`:

```js
// Сервер эталонных страниц (web/*.html) для визуального сравнения с портом.
// Страницы ссылаются на ассеты абсолютно (/static/...), поэтому web/ виден и
// в корне, и под /static. /api/* уходит на живой FastAPI: без данных Vue-
// страницы эталона рисуют баннер ошибки, и сравнивать нечего.
import { createServer } from 'node:http'
import { readFile } from 'node:fs/promises'
import { extname, join, normalize } from 'node:path'

const WEB = new URL('../../web/', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')
const PORT = 8799
const API = 'http://127.0.0.1:8712'

const TYPES = {
  '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8', '.svg': 'image/svg+xml',
  '.woff2': 'font/woff2', '.webm': 'video/webm', '.png': 'image/png',
}

createServer(async (req, res) => {
  const url = new URL(req.url, `http://127.0.0.1:${PORT}`)

  if (url.pathname.startsWith('/api/')) {
    const upstream = await fetch(API + url.pathname + url.search, {
      method: req.method,
      headers: { ...req.headers, host: '127.0.0.1:8712' },
      body: ['GET', 'HEAD'].includes(req.method) ? undefined : req,
      duplex: 'half',
    }).catch(() => null)
    if (!upstream) { res.writeHead(502).end('backend down'); return }
    res.writeHead(upstream.status, {
      'content-type': upstream.headers.get('content-type') ?? 'application/json',
    })
    res.end(Buffer.from(await upstream.arrayBuffer()))
    return
  }

  // /static/x и /x — одна и та же папка web/
  let rel = url.pathname.replace(/^\/static\//, '/').replace(/^\//, '')
  if (rel === '') rel = 'login.html'
  const file = join(WEB, normalize(rel))
  if (!file.startsWith(WEB)) { res.writeHead(403).end('nope'); return }

  try {
    const body = await readFile(file)
    res.writeHead(200, {
      'content-type': TYPES[extname(file)] ?? 'application/octet-stream',
      'cache-control': 'no-store',
    })
    res.end(body)
  } catch {
    res.writeHead(404).end('not found')
  }
}).listen(PORT, '127.0.0.1', () => {
  console.log(`эталон: http://127.0.0.1:${PORT}/login.html`)
})
```

- [x] **Шаг 3: прописать скрипт запуска**

В `frontend/package.json` в `scripts` добавить:

```json
"reference": "node scripts/reference-server.mjs"
```

- [x] **Шаг 4: проверить, что эталон отдаётся**

```bash
cd frontend && npm run reference
```

Ожидается: в браузере на `http://127.0.0.1:8799/login.html` — панель 960×600
в две половины, видео с трассы на фоне, знак прорисовывается дугами, красная
точка едет по средней дуге, форма справа со стеклянным размытием.
Если знак не рисуется — Шаг 1 не выполнен.

- [x] **Шаг 5: снять эталонные скриншоты всех шести страниц**

Для каждой из `login.html`, `main.html`, `analysis.html`, `live.html`,
`profile.html`, `settings.html` снять по два скриншота — `1280×800` и
`375×812` — и сложить в `frontend/.reference/<page>-<width>.png`.
Это приёмочный эталон для Задач 3–9.

Добавить `.reference/` в `frontend/.gitignore` — скриншоты в репозиторий не
едут.

- [x] **Шаг 6: записать базовый прогон тестов**

```bash
uv run pytest -q
```

Ожидается: зафиксировать число падений **до** правок. Задачи 1–12 не должны
его увеличить.

- [x] **Шаг 7: коммит**

```bash
git add frontend/scripts/reference-server.mjs frontend/package.json frontend/.gitignore web/vendor/vue.global.prod.js
git commit -m "chore(frontend): стенд сравнения с эталонными страницами"
```

---

## Задача 0.5: пережать фоновый ролик

`track_loop.webm` весит 147 МБ и лежит в трёх копиях (`web/`,
`frontend/public/`, `web/dist/`) — 441 МБ на диске. В репозиторий он не
влезает вовсе: GitHub отклоняет файлы больше 100 МБ, поэтому `web/*.webm`
и оказался в `.gitignore`. А раз сборка копирует ролик в `web/dist`, вместе с
ним из репозитория выпадает и сборка — и `npm run build` становится
обязательным шагом установки, ровно тем, от которого уходили.

Ролик виден только под фильтрами: на главной `blur(14px) grayscale(.3)
brightness(.55) opacity:.8`, на входе `grayscale(.4) brightness(.5)
opacity:.7`. Под таким размытием разница между исходником и версией на пару
МБ не читается, поэтому пережатие ничего из «общего вида» не отнимает.

**Файлы:**
- Заменить: `frontend/public/track_loop.webm`, `web/track_loop.webm`
- Изменить: `.gitignore`

**Интерфейсы:**
- Отдаёт: `frontend/public/track_loop.webm` не больше 4 МБ. Задачи 2, 3, 4
  ссылаются на него как `/track_loop.webm`.

**Что уже известно об исходнике** (замерено контроллером, повторять не нужно):
1280×720, 30 fps, **246.7 с**, 153 МБ, ~5 Мбит/с, кодек **H.264 в
webm-контейнере** — сочетание нестандартное (webm рассчитан на VP8/VP9), так
что перекодирование в настоящий VP9 попутно приводит файл в соответствие
контейнеру.

Отсюда два следствия для параметров:

- `scale=1280:-2` — пустая операция, ролик уже 1280 шириной. Масштабировать
  вниз можно, но осторожно: **на входе ролик идёт без размытия** (там только
  `grayscale(.4) brightness(.5)`, размытие `blur(14px)` есть лишь на главной),
  и падение резкости там будет заметно. Ниже 960 по ширине не опускаться.
- Уложить 247 секунд 720p в «пару МБ» — это ~80 кбит/с, чего честно не
  бывает. Поэтому основная экономия не в битрейте, а в **длине петли**:
  четыре минуты для фонового цикла под затемнением — запас, которым никто не
  пользуется. 30–45 секунд неотличимы на глаз и дают восьмикратную экономию.

- [x] **Шаг 1: выбрать отрезок для петли**

Посмотреть ролик и выбрать 30–45 секунд с ровным, представительным движением:
без резкой смены освещения, без въезда в бокс, без момента, где машина стоит.
Записать в отчёт время начала и длительность и **почему выбран этот отрезок**.

Стык петли: `loop` склеивает последний кадр с первым, поэтому отрезок стоит
брать так, чтобы кадры на его границах были похожи по composition (похожая
часть трассы, то же освещение). Идеального совпадения не требуется — ролик
идёт под `opacity: .7–.8` и затемнением, и мягкий стык там не читается.

- [x] **Шаг 2: пережать**

VP9 с постоянным качеством, без звука — он всё равно отключён атрибутом
`muted`. Подставить свои `-ss` (начало) и `-t` (длительность) из Шага 1.
Рабочая папка для промежуточных файлов —
`C:\Users\B-ZONE\AppData\Local\Temp\claude\C--Users-B-ZONE-PycharmProjects-IRacingProject\f04fcb94-7099-48f7-94a0-9300f030d81e\scratchpad`.

```bash
ffmpeg -y -ss <НАЧАЛО> -t <ДЛИТЕЛЬНОСТЬ> -i web/track_loop.webm \
  -c:v libvpx-vp9 -crf 40 -b:v 0 -row-mt 1 -deadline good -cpu-used 2 -an \
  "$SCRATCH/track_loop.webm"
```

VP9 небыстрый: даже на 40-секундном отрезке кодирование идёт минутами.
Если команда не укладывается в таймаут инструмента — запускай её фоном, а не
дроби на части.

Если результат больше 4 МБ — поднять `-crf` до 45; если на градиентах неба
видна блочность — опустить до 36. Ориентир: 2–3 МБ.

Проверить, что получилось:

```bash
ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,width,height \
  -show_entries format=duration,size -of default=noprint_wrappers=1 "$SCRATCH/track_loop.webm"
```

Ожидается: `codec_name=vp9`, ширина не меньше 960, длительность равна
выбранной в Шаге 1.

- [x] **Шаг 3: сверить под фильтрами, а не в плеере**

В плеере пережатый ролик и должен выглядеть хуже — смотреть надо там, где он
реально показывается. Положить файл рядом (`web/track_loop_new.webm`) и
поднять стенд из Задачи 0 (`cd frontend && npm run reference`).

Сначала **вход** — это требовательный случай, там размытия нет:

```js
// http://127.0.0.1:8799/login.html
document.querySelector('.bg-video').src = '/static/track_loop_new.webm'
```

Затем главная, где ролик идёт под `blur(14px)`:

```js
// http://127.0.0.1:8799/main.html
document.querySelector('.track-video').src = '/static/track_loop_new.webm'
```

Ожидается: на главной разницы нет вовсе; на входе допустима лёгкая потеря
мелких деталей, но не блочность на асфальте и не полосы на градиентах. Видна
блочность — вернуться к Шагу 2 и снизить `-crf`. Только после этого заменять
рабочие файлы.

Приложить к отчёту скриншот входа с пережатым роликом — контроллер сверит его
с `frontend/.reference/login-1280.png`.

- [x] **Шаг 4: заменить обе копии**

```bash
cp "$TMPDIR/track_loop.webm" web/track_loop.webm
cp "$TMPDIR/track_loop.webm" frontend/public/track_loop.webm
rm -f web/track_loop_new.webm
```

Обе копии обязаны быть одним и тем же файлом: эталон читает `web/`, порт —
`frontend/public/`, и расхождение между ними сделало бы сравнение
бессмысленным.

- [x] **Шаг 5: открыть ролик и сборку для git**

Ограничение снято — убрать из `.gitignore` строки `web/dist/` и
`frontend/public/*.webm` вместе с их комментарием, оставив `web/*.webm`
(копия в `web/` — производная, она уходит в Задаче 12).

Затем убедиться, что в сборке действительно нет ничего тяжёлого:

```bash
cd frontend && npm run build && cd ..
find web/dist -type f -size +10M
```

Ожидается: `find` не печатает ничего. Если печатает — в репозиторий сборку не
коммитить и вернуться к Шагу 2.

- [x] **Шаг 6: коммит**

```bash
git add .gitignore frontend/public/track_loop.webm web/track_loop.webm web/dist
git commit -m "perf(web): пережать фоновый ролик, сборка снова влезает в git"
```

---

## Задача 1: слой стилей — токены, база, анимация

**Файлы:**
- Создать: `frontend/src/shared/styles/tokens.css`, `base.css`, `motion.css`
- Удалить: `frontend/src/shared/styles/main.css`
- Изменить: `frontend/src/App.vue`, `frontend/index.html`

**Интерфейсы:**
- Отдаёт: токены из таблицы «Глобальные ограничения»; `@keyframes` с именами
  `driftA`, `driftB`, `drift`, `sweep`, `rise`, `flicker`, `draw`, `move-dot`.
  Задачи 2–9 пользуются этими именами и ничего своего не объявляют.

- [x] **Шаг 1: токены**

Создать `frontend/src/shared/styles/tokens.css`:

```css
/* Единственный :root приложения. Собран из шести :root эталонных страниц, где
   одноимённые токены расходились: --ink был и #f2f2f2, и #e8e8e8, --ink-dim —
   и #9c9c9c, и #8a8a8a, зелёный назывался то --good, то --ok. Свести их к
   одному значению нельзя — страницы посветлели бы; поэтому расхождения
   разведены по именам, а страницы при переносе ссылаются на нужное. */
:root {
  --bg: #0a0a0a;

  /* Основной текст: --ink на login/main/analysis/profile, --ink-2 на
     live/settings (там он и был --ink). */
  --ink: #f2f2f2;
  --ink-2: #e8e8e8;
  --ink-3: #b8b8b8;

  /* Приглушённый: --ink-dim на login/main, --muted на остальных. */
  --ink-dim: #9c9c9c;
  --muted: #8a8a8a;

  --good: #8fd89a;
  --good-soft: #a9cfb0;
  --bad: #ff6b6b;

  /* Красный — редкий акцент: точка апекса, live-индикатор, отрицательная
     дельта. Не заливка кнопок: основные кнопки светлые (#f0f0f0 на #111). */
  --accent: #ff2d2d;
  --accent-soft: #ff7a7a;

  --display: 'Rajdhani', 'Segoe UI Semibold', sans-serif;
  --body: 'Barlow Semi Condensed', 'Segoe UI', sans-serif;

  --panel: linear-gradient(135deg, rgba(255,255,255,.04), rgba(255,255,255,.015));
  --panel-strong: linear-gradient(135deg, rgba(255,255,255,.055), rgba(255,255,255,.02));
  --edge: rgba(255,255,255,.09);

  --field-bg: rgba(255, 255, 255, .03);
  --field-border: rgba(255, 255, 255, .14);
}
```

- [x] **Шаг 2: база**

Создать `frontend/src/shared/styles/base.css`:

```css
* { margin: 0; padding: 0; box-sizing: border-box; }

body {
  background: var(--bg);
  color: var(--ink);
  font-family: var(--body);
  min-height: 100vh;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}

a { color: inherit; text-decoration: none; }

button { font-family: inherit; cursor: pointer; }

/* Тонкий тёмный скроллбар: дефолтный светлый на #0a0a0a виден как полоса. */
::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: rgba(0, 0, 0, .2); border-radius: 4px; }
::-webkit-scrollbar-thumb { background: rgba(255, 255, 255, .14); border-radius: 4px; }
::-webkit-scrollbar-thumb:hover { background: rgba(255, 45, 45, .4); }

/* Клавиатурная навигация должна быть видна — в эталоне это было только на
   .card главной, здесь поднято до общего правила. */
:focus-visible { outline: 2px solid rgba(255, 255, 255, .7); outline-offset: 3px; }
```

- [x] **Шаг 3: анимация**

`@keyframes` в SFC с `<style scoped>` объявлять нельзя дважды — `drift` со
входа и `driftA` с главной суть одно и то же движение с разными числами, и
обе версии нужны. Держим их в одном глобальном файле.

Создать `frontend/src/shared/styles/motion.css`:

```css
/* Вся анимация сайта. Значения дословно из web/login.html:272-300 и
   web/main.html:250-279. `drift` — версия входа, `driftA`/`driftB` — главной:
   разные амплитуды, поэтому не объединяются. */

@keyframes drift {
  0%   { transform: scale(1.15) translate(0, 0); }
  50%  { transform: scale(1.25) translate(-3%, -2%); }
  100% { transform: scale(1.15) translate(0, 0); }
}

@keyframes driftA {
  0%   { transform: scale(1.15) translate(0, 0); }
  50%  { transform: scale(1.25) translate(-3%, -2%); }
  100% { transform: scale(1.15) translate(0, 0); }
}

@keyframes driftB {
  0%   { transform: scale(1.2) translate(0, 0); }
  50%  { transform: scale(1.3) translate(3%, 2%); }
  100% { transform: scale(1.2) translate(0, 0); }
}

/* Росчерк уезжает на 160% на входе и на 140% на главной — берём дальнюю
   границу, ближняя визуально неотличима: к 140% росчерк уже прозрачен. */
@keyframes sweep {
  0%   { transform: translateX(-40%) skewX(-18deg); opacity: 0; }
  45%  { opacity: .5; }
  100% { transform: translateX(160%) skewX(-18deg); opacity: 0; }
}

@keyframes flicker {
  0%, 100% { opacity: .85; }
  50%      { opacity: 1; }
}

/* Появление: вход поднимает на 20px, главная на 24px — оставляем 24px. */
@keyframes rise {
  0%   { opacity: 0; transform: translateY(24px); }
  100% { opacity: 1; transform: translateY(0); }
}

@keyframes draw { to { stroke-dashoffset: 0; } }

@keyframes move-dot {
  0%   { offset-distance: 0%; opacity: 0; }
  5%   { opacity: 1; }
  100% { offset-distance: 100%; opacity: 1; }
}
```

- [x] **Шаг 4: подключить, удалить старый main.css**

`frontend/src/App.vue` целиком:

```vue
<template>
  <router-view />
</template>

<style>
@import '@/shared/styles/tokens.css';
@import '@/shared/styles/base.css';
@import '@/shared/styles/motion.css';
@import '@/shared/styles/chrome.css';
</style>
```

`chrome.css` появится в Задаче 5; до тех пор создать его пустым с одной
строкой комментария, иначе сборка упадёт на ненайденном импорте:

```css
/* Общая обвязка страниц — наполняется в Задаче 5. */
```

Удалить `frontend/src/shared/styles/main.css` — `@import '/fonts.css'` из него
переезжает в `index.html` (Шаг 5), остальное разошлось по трём файлам.

- [x] **Шаг 5: починить index.html**

Заголовок сейчас в моджибаке (`â€”` — UTF-8, прочитанный как cp1252), а
шрифты подключены `@import` из CSS: браузер узнаёт о них только разобрав
таблицу стилей, то есть на один круг позже, чем нужно. Ставим `<link>`.

`frontend/index.html` целиком:

```html
<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>iRacing Coach</title>
    <link rel="stylesheet" href="/fonts.css" />
  </head>
  <body>
    <div id="app"></div>
    <script type="module" src="/src/main.ts"></script>
  </body>
</html>
```

`lang="en"` — интерфейс страниц английский, как в эталоне; русские только
подсказки от тренера, они приходят данными.

- [x] **Шаг 6: убрать мусор шаблона**

```bash
cd frontend
git rm -r --cached --ignore-unmatch src/components src/style.css src/assets public/icons.svg 2>/dev/null; rm -rf src/components src/style.css src/assets public/icons.svg
npm uninstall @lucide/vue lucide-vue-next
```

`@lucide/vue` и `lucide-vue-next` не используются ни одним компонентом
(проверено поиском по `src/`), а иконки в макете — свои inline-SVG.
`public/icons.svg` — спрайт из шаблона Vite, на него ссылался только
удалённый `HelloWorld.vue`.

- [x] **Шаг 7: проверить сборку**

```bash
cd frontend && npm run build
```

Ожидается: сборка проходит, `vue-tsc` без ошибок. Страницы на этом шаге
выглядят сломанно — это нормально, их CSS переносится в Задачах 3–9.

- [x] **Шаг 8: коммит**

```bash
git add -A frontend
git commit -m "refactor(frontend): токены, база и анимация отдельными слоями"
```

---

## Задача 2: знак и фоновая сцена

`BrandMark` снимает дубль, о котором предупреждал `CLAUDE.md` («марка
продублирована в login.html и main.html и должна меняться в обоих сразу»).
`AmbientBackdrop` собирает фон: на входе он внутри панели, на главной — во всю
сцену, и значения фильтров у них разные, поэтому это один компонент с двумя
вариантами, а не два компонента и не один общий.

**Файлы:**
- Создать: `frontend/src/shared/ui/BrandMark.vue`, `frontend/src/shared/ui/AmbientBackdrop.vue`
- Эталон: `web/login.html:54-90,330-336,342-349`, `web/main.html:47-105,153-168,314-336,354-361`

**Интерфейсы:**
- Отдаёт: `<BrandMark :size="74" />` — ширина в px, высота считается из
  пропорции viewBox 70×46. `<AmbientBackdrop variant="panel" />` (вход) и
  `<AmbientBackdrop variant="stage" />` (главная).

- [x] **Шаг 1: знак**

Геометрия и `--len` каждой дуги переносятся дословно: `--len` — это длина
дуги, посчитанная под конкретный радиус, и любое изменение размеров ломает
прорисовку. Масштаб задаётся только через width/height.

Создать `frontend/src/shared/ui/BrandMark.vue`:

```vue
<template>
  <!--
    Знак: траектория через поворот с отмеченным апексом — ровно то, что считает
    анализатор. Раньше этот SVG лежал копией в login.html и main.html и должен
    был правиться в обоих сразу; теперь копия одна.

    Геометрия и --len правятся только вместе: --len это длина дуги под её
    радиус, из неё сделан stroke-dasharray прорисовки. Масштабировать знак
    можно исключительно через size.
  -->
  <svg class="brand-mark" :width="size" :height="size * 46 / 70"
       viewBox="0 0 70 46" fill="none" aria-hidden="true">
    <g stroke="#d8d8d8" stroke-width="2.4" stroke-linecap="round">
      <path d="M8 44 A36 36 0 0 1 44 8"  opacity=".35" style="--len:56.55;--dur:1.8s;--delay:.15s" />
      <path d="M18 44 A26 26 0 0 1 44 18"               style="--len:40.84;--dur:2.8s;--delay:.4s" />
      <path d="M28 44 A16 16 0 0 1 44 28" opacity=".35" style="--len:25.13;--dur:1.8s;--delay:.15s" />
    </g>
    <circle cx="0" cy="0" r="4" fill="#ff2d2d" style="--dur:2.8s;--delay:.4s" />
  </svg>
</template>

<script setup lang="ts">
withDefaults(defineProps<{ size?: number }>(), { size: 74 })
</script>

<style scoped>
.brand-mark path {
  stroke-dasharray: var(--len);
  stroke-dashoffset: var(--len);
  animation: draw var(--dur, 2.8s) ease-in-out var(--delay, 0s) forwards;
}

/* Точка едет по средней дуге — это и есть апекс. */
.brand-mark circle {
  opacity: 0;
  offset-path: path("M18 44 A26 26 0 0 1 44 18");
  animation: move-dot var(--dur, 2.8s) ease-in-out var(--delay, 0s) both;
}

/* Дуги нарисованы через dashoffset: сняв анимацию, знак остался бы
   недорисованным — возвращаем его в конечное состояние. */
@media (prefers-reduced-motion: reduce) {
  .brand-mark path { animation: none; stroke-dashoffset: 0; }
  .brand-mark circle { animation: none; offset-distance: 100%; opacity: 1; }
}
</style>
```

- [x] **Шаг 2: фоновая сцена**

Оба варианта: видео нижним слоем перекрывалось бы непрозрачными градиентами
в одном stacking context, поэтому в эталоне видео стоит **над** заливками —
порядок элементов сохраняем.

Создать `frontend/src/shared/ui/AmbientBackdrop.vue`:

```vue
<template>
  <!--
    Фон обеих «витринных» страниц. Два варианта, потому что значения разные:
    panel (вход) — резкое видео внутри панели и две дрейфующие заливки;
    stage (главная) — размытое видео во всю сцену, три росчерка, виньетка и
    подсветка пола.

    Видео идёт ПОСЛЕ заливок: в одном stacking context непрозрачные градиенты
    нарисовались бы поверх него и перекрыли целиком. muted+playsinline
    обязательны для автозапуска.
  -->
  <template v-if="variant === 'panel'">
    <video class="bg-video" autoplay muted loop playsinline
           src="/track_loop.webm" aria-hidden="true"></video>
    <div class="bg-wash" aria-hidden="true"></div>
    <div class="sweeps" aria-hidden="true">
      <div class="sweep sweep-1"></div>
      <div class="sweep sweep-2"></div>
    </div>
  </template>

  <template v-else>
    <div class="backdrop" aria-hidden="true">
      <div class="backdrop-base"></div>
      <div class="backdrop-sheen"></div>
    </div>
    <video class="track-video" autoplay muted loop playsinline
           src="/track_loop.webm" aria-hidden="true"></video>
    <div class="sweeps" aria-hidden="true">
      <div class="sweep sweep-1"></div>
      <div class="sweep sweep-2"></div>
      <div class="sweep sweep-3"></div>
    </div>
    <div class="vignette" aria-hidden="true"></div>
    <div class="floor" aria-hidden="true"></div>
  </template>
</template>

<script setup lang="ts">
defineProps<{ variant: 'panel' | 'stage' }>()
</script>

<style scoped>
/* -- variant="panel": вход, web/login.html:54-90 ------------------------- */

.bg-video,
.bg-wash,
.sweeps {
  position: absolute;
  inset: 0;
}

.bg-video {
  width: 100%;
  height: 100%;
  object-fit: cover;
  filter: grayscale(.4) brightness(.5);
  opacity: .7;
}

.bg-wash {
  background:
    radial-gradient(70% 90% at 25% 30%, #2a2a2a, transparent 60%),
    radial-gradient(80% 70% at 80% 70%, #333, transparent 55%),
    linear-gradient(120deg, #141414, #1e1e1e 60%, #0a0a0a);
  filter: saturate(0);
  opacity: .55;
  animation: drift 30s ease-in-out infinite;
}

.sweeps { overflow: hidden; pointer-events: none; }

.sweep {
  position: absolute;
  left: 0;
  animation: sweep 8s linear infinite;
}

.bg-wash ~ .sweeps .sweep-1,
.sweep-1 { top: 30%; width: 28%; height: 4px; background: linear-gradient(90deg, transparent, #999, transparent); filter: blur(3px); }
.sweep-2 { top: 70%; width: 34%; height: 5px; background: linear-gradient(90deg, transparent, #bbb, transparent); filter: blur(4px); animation-duration: 11s; animation-delay: 3s; }

/* -- variant="stage": главная, web/main.html:47-105 ---------------------- */

.backdrop {
  position: absolute;
  inset: -8%;
  filter: blur(38px) saturate(0);
}

.backdrop-base,
.backdrop-sheen {
  position: absolute;
  inset: 0;
}

.backdrop-base {
  background:
    radial-gradient(70% 90% at 25% 30%, #2a2a2a 0%, transparent 60%),
    radial-gradient(80% 70% at 80% 70%, #333 0%, transparent 55%),
    linear-gradient(120deg, #141414, #1e1e1e 60%, #0a0a0a);
  animation: driftA 26s ease-in-out infinite;
}

.backdrop-sheen {
  mix-blend-mode: screen;
  opacity: .4;
  background:
    radial-gradient(45% 60% at 60% 40%, #555 0%, transparent 55%),
    radial-gradient(35% 50% at 30% 75%, #777 0%, transparent 50%);
  animation: driftB 34s ease-in-out infinite;
}

.track-video {
  position: absolute;
  inset: -8%;
  width: 116%;
  height: 116%;
  object-fit: cover;
  filter: blur(14px) grayscale(.3) brightness(.55);
  opacity: .8;
}

.vignette,
.floor {
  position: absolute;
  inset: 0;
  pointer-events: none;
}

.vignette { background: radial-gradient(120% 120% at 50% 40%, transparent 40%, rgba(0, 0, 0, .7) 100%); }
.floor { background: linear-gradient(to top, rgba(10, 10, 10, .92) 0%, transparent 45%); }

/* Видео не подчиняется CSS-анимациям — гасим отдельно, иначе просившим
   меньше движения станет только хуже. */
@media (prefers-reduced-motion: reduce) {
  .bg-wash,
  .backdrop-base,
  .backdrop-sheen,
  .sweep { animation: none; }
  .sweep { opacity: .25; }
  .bg-video,
  .track-video { display: none; }
}
</style>
```

**Внимание при реализации:** у `variant="stage"` росчерки другие
(`top: 22%/58%/78%`, ширины `30%/24%/36%`, длительности `7s/9s/11s`) — их
значения из `web/main.html:93-95` должны попасть в компонент, а селектор
`.sweep-1/2/3` не может одновременно нести оба набора. Разведите варианты
через класс на корне (`.is-panel .sweep-1` / `.is-stage .sweep-1`), навесив
его на общий обёрточный `<div>` внутри каждой ветки `v-if`. Приведённый выше
CSS показывает значения варианта `panel`; значения `stage` берутся из
исходника и добавляются под своим префиксом. Строка
`.bg-wash ~ .sweeps .sweep-1,` в наброске — артефакт, удалить.

- [x] **Шаг 3: проверить изолированно**

Временно вставить `<BrandMark />` в `MainPage.vue` и открыть `/main` на
`http://127.0.0.1:5173`. Ожидается: три дуги прорисовываются слева вверх,
красная точка едет по средней и остаётся в конце. Сверить с эталоном
`http://127.0.0.1:8799/main.html`.

- [x] **Шаг 4: коммит**

```bash
git add frontend/src/shared/ui
git commit -m "feat(frontend): знак и фоновая сцена общими компонентами"
```

---

## Задача 3: страница входа

Самая насыщенная страница макета и первая, которую видит пилот. Приёмка —
попиксельное сравнение с эталоном.

**Файлы:**
- Изменить: `frontend/src/pages/login/LoginPage.vue` (переписать целиком)
- Эталон: `web/login.html` — стили `18-325`, разметка `327-398`, логика `399-442`
- Сверить: `frontend/src/entities/auth/model/authStore.ts` (метод `login`)

**Интерфейсы:**
- Потребляет: `BrandMark`, `AmbientBackdrop` из Задачи 2; `useAuthStore().login({ email, password, client_id, client_secret })`.
- Отдаёт: маршрут `/` в виде эталонной панели.

- [x] **Шаг 1: перенести разметку и стили**

Переписать `LoginPage.vue`: разметка из `web/login.html:328-396` с заменой
`<video>/<div class="bg-*">/<div class="sweeps">` на
`<AmbientBackdrop variant="panel" />` и `<svg class="brand-mark">` на
`<BrandMark :size="74" />`; `<style scoped>` — правила из
`web/login.html:42-324` **без** `:root`, `*`, `body`, `a` (они в Задаче 1) и
**без** `@keyframes` (в `motion.css`).

Сохранить обязательно, это и есть «общий вид»:
- панель `max-width: 960px; min-height: 600px; border-radius: 22px` в две
  половины, тень `0 40px 100px rgba(0,0,0,.65)`;
- `.form-side` — `width: 420px`, `background: rgba(12,12,12,.55)`,
  `backdrop-filter: blur(14px)`, `animation: rise .7s ease both`;
- поля `.fld` без подписей, только placeholder — подписи из текущей версии
  убрать, в макете их нет;
- кнопка `.enter` светлая: `background: #f0f0f0; color: #111`, подъём
  `translateY(-2px)` на hover, `#8f8f8f` и `cursor: progress` в `:disabled`;
- `.divider` с полосками по бокам и подписью `OAuth2 app`;
- `.brand-foot` с `.live-dot` (`animation: flicker 1.6s`) и подписью
  `Secure OAuth2 sign-in`;
- `.skip` — «Continue without signing in →» подчёркнутой ссылкой по центру;
- `@media (max-width: 820px)` из `web/login.html:304-310` — панель в столбец;
- `@media (prefers-reduced-motion: reduce)` из `web/login.html:312-324`.

`body` эталона центрировал панель (`display:flex; align-items:center;
justify-content:center; padding:40px`). В SPA `body` общий, поэтому это
переносится на корневой `.login-page` компонента.

Подписи полей — английские, как в эталоне: `Email`, `Password`, `Client ID`,
`Client secret`; подсказка `From your OAuth2 app in the iRacing member site
(Account → OAuth2 Applications).`; заголовок `Sign in` с надзаголовком
`Welcome back`; текст брендовой половины — `Telemetry, lap analysis and an AI
race engineer — signed in with your iRacing account.`

- [x] **Шаг 2: сохранить разбор `?next=`**

Эталон уводил после входа по `?next=`, пропуская только внутренний путь.
Проверка обязана отбивать и `//host`, и `/\host` — браузер разбирает их
одинаково, как чужой домен. Перенести в `<script setup>`:

```ts
/** Куда уводить после входа: `?next=` только внутренним путём, иначе развилка.
 *  Обратный слэш проверяется наравне с прямым: `/\evil.com` браузер разбирает
 *  ровно как `//evil.com` — адрес чужого домена. */
function safeNext(): string {
  const raw = new URLSearchParams(location.search).get('next') ?? ''
  return /^\/(?![/\\])/.test(raw) ? raw : '/main'
}
```

После успешного входа — `router.push(safeNext())`, а не жёсткое `/main`.

- [x] **Шаг 3: сравнить с эталоном**

Открыть рядом `http://127.0.0.1:8799/login.html` и
`http://127.0.0.1:5173/`. Проверить на `1280×800`: размер панели, положение
знака, ширину формы, цвет кнопки, стеклянное размытие формы, движение
росчерков; на `375×812`: складывание в столбец. Сверить со скриншотами из
`frontend/.reference/login-*.png`.

- [x] **Шаг 4: проверить поведение**

Отправить форму с пустым бэкендом: ожидается текст ошибки в `.error`
(`#ff8a8a`), кнопка возвращается из состояния `Signing in…`. Нажать
«Continue without signing in» — переход на `/main`.

- [x] **Шаг 5: коммит**

```bash
git add frontend/src/pages/login/LoginPage.vue
git commit -m "feat(frontend): вход по эталонному макету"
```

---

## Задача 4: развилка

**Файлы:**
- Изменить: `frontend/src/pages/main/MainPage.vue` (переписать целиком)
- Эталон: `web/main.html` — стили `20-309`, разметка `311-380`

**Интерфейсы:**
- Потребляет: `BrandMark`, `AmbientBackdrop variant="stage"`.
- Отдаёт: маршрут `/main`. Страница ничего не запрашивает — состояния входа
  на ней нет вовсе (выход живёт в настройках, вход к этому моменту позади).

- [x] **Шаг 1: перенести разметку и стили**

Разметка из `web/main.html:312-379`, фон — компонентом. Стили из
`web/main.html:36-308` без `:root`, `*`, `body` и `@keyframes`.

Сохранить обязательно:
- `.stage` — `height: 100vh; min-height: 640px; overflow: hidden`, контент по
  центру;
- `.top-nav` в правом верхнем углу: `.nav-link` — 12px, `letter-spacing: 3px`,
  uppercase, рамка `rgba(255,255,255,.14)`;
- знак `132×87` (`<BrandMark :size="132" />`) и `.brand-name` 44px с
  `letter-spacing: 6px`;
- две `.card` по 300px: `backdrop-filter: blur(8px)`, тень
  `0 18px 50px rgba(0,0,0,.5), inset 0 1px 0 rgba(255,255,255,.08)`, подъём
  `translateY(-4px)` на hover и `:focus-visible`;
- у карточки Live — точка `.card-dot` с `background:#7bd` (инлайн-стиль
  эталона; перенести классом `.card-dot.is-live`, значение то же);
- `@media (max-width: 420px)` и `@media (prefers-reduced-motion: reduce)` из
  `web/main.html:283-308`.

Тексты карточек — как в эталоне: `Live` / `Live Telemetry` / `Real-time fuel,
pace & strategist calls while you drive`; `Review` / `Previous Runs Analysis` /
`Break down past sessions, laps & consistency`.

Карточки — `<router-link>`, но класс и вид `a.card` сохраняются;
`.nav-link` тоже `<router-link>` (`/profile`, `/settings`).

**Осторожно:** класс `.card` на этой странице — большая стеклянная карточка
навигации, а на live/profile/settings так же назван обычный контейнер-панель.
Это разные вещи с одним именем; в `chrome.css` (Задача 5) выносится только
второй смысл, `.card` развилки остаётся в `<style scoped>` этой страницы.

- [x] **Шаг 2: сравнить с эталоном**

`http://127.0.0.1:8799/main.html` против `http://127.0.0.1:5173/main` на
`1280×800` и `375×812`. Отдельно проверить: видео видно (оно над заливками),
росчерки едут, знак прорисовывается, карточки поднимаются на hover, обводка
появляется на Tab.

- [x] **Шаг 3: коммит**

```bash
git add frontend/src/pages/main/MainPage.vue
git commit -m "feat(frontend): развилка по эталонному макету"
```

---

## Задача 5: общая обвязка страниц

Четыре внутренние страницы (analysis, live, profile, settings) несут одну и ту
же обвязку: `.wrap`, `.topbar`, `.topbar-left`, `.back`, `.crumb`, `.banner`,
статусные `.ok`/`.bad`/`.accent`/`.muted`/`.neutral`, `.pill`, `.led`,
`.empty`. Выносим её один раз.

**Файлы:**
- Наполнить: `frontend/src/shared/styles/chrome.css`
- Создать: `frontend/src/shared/ui/TopBar.vue`
- Эталон: `web/live.html:8-235`, `web/profile.html:18-132`, `web/settings.html:19-222`, `web/analysis.html:29-812`

**Интерфейсы:**
- Отдаёт: классы `.wrap`, `.topbar`, `.topbar-left`, `.back`, `.crumb`,
  `.banner`, `.ok`, `.bad`, `.accent`, `.muted`, `.neutral`, `.pill`, `.led`,
  `.empty`; компонент `<TopBar to="/main" crumb="Live" />` со слотом `right`
  для правой части панели.

- [x] **Шаг 1: сверить кандидатов перед выносом**

Одинаковое имя ещё не значит одинаковые правила. Для каждого класса из списка
выше выписать его блок из всех страниц, где он встречается, и сравнить
значения. Выносить в `chrome.css` **только** те, чьи правила совпадают.
Расходящиеся оставить в `<style scoped>` своей страницы под тем же именем —
scoped-атрибут даёт им большую специфичность, конфликта не будет.

Заведомо расходятся: `.card` (см. предупреждение в Задаче 4), `.hint`
(login против settings), `.lbl` (login против live), `.row` (analysis против
settings), `.stat`/`.stat-label` (analysis против profile). Их не выносить.

- [x] **Шаг 2: наполнить chrome.css**

Записать в `frontend/src/shared/styles/chrome.css` совпавшие блоки, дословно,
с шапкой:

```css
/* Обвязка внутренних страниц: то, что в web/*.html было скопировано в четыре
   <style> подряд. Здесь только правила, совпавшие во всех источниках
   дословно; расходящиеся одноимённые классы (.card, .hint, .lbl, .row,
   .stat) остались scoped на своих страницах — там за одним именем стоят
   разные вещи. */
```

- [x] **Шаг 3: компонент верхней панели**

Создать `frontend/src/shared/ui/TopBar.vue` с разметкой панели из эталона
(ссылка «назад» + хлебная крошка слева, слот справа) и без своих стилей —
классы приходят из `chrome.css`.

```vue
<template>
  <div class="topbar">
    <div class="topbar-left">
      <router-link class="back" :to="to">← Back</router-link>
      <span class="crumb">{{ crumb }}</span>
    </div>
    <slot name="right" />
  </div>
</template>

<script setup lang="ts">
withDefaults(defineProps<{ crumb: string; to?: string }>(), { to: '/main' })
</script>
```

Текст ссылки и разделителя взять из эталона той страницы, где панель
появляется первой; если тексты расходятся — оставить проп.

- [x] **Шаг 4: проверить сборку**

```bash
cd frontend && npm run build
```

Ожидается: проходит. Визуально проверять нечего — потребители появятся в
Задачах 6–9.

- [x] **Шаг 5: коммит**

```bash
git add frontend/src/shared/styles/chrome.css frontend/src/shared/ui/TopBar.vue
git commit -m "refactor(frontend): общая обвязка внутренних страниц"
```

---

## Задача 6: страница разбора

Самая большая: 784 строки стилей, 144 селектора, три виджета. 78% её
селекторов в текущем Vue-варианте отсутствуют.

**Файлы:**
- Изменить: `frontend/src/pages/analysis/AnalysisPage.vue`,
  `frontend/src/widgets/turns-table/TurnsTable.vue`,
  `frontend/src/widgets/telemetry-chart/TelemetryChart.vue`,
  `frontend/src/widgets/ai-engineer/AiEngineerDossier.vue`
- Эталон: `web/analysis.html` — стили `29-812`, разметка `814-1162`, логика `1163-1855`

**Интерфейсы:**
- Потребляет: `TopBar`, классы из `chrome.css`, сторы
  `lapStore`, `sessionStore`, `aiEngineerStore`.
- Отдаёт: маршрут `/analysis`.

- [ ] **Шаг 1: разложить стили эталона по компонентам**

Прочитать `web/analysis.html:29-812` целиком и распределить:

| селекторы эталона | куда |
|---|---|
| `.wrap`, `.topbar*`, `.back`, `.crumb`, `.banner`, `.empty*` | уже в `chrome.css` (Задача 5), не дублировать |
| `.laps`, `.laps-label`, `.lap-tab`, `.lit`, `.dirty` | `AnalysisPage.vue` |
| `.panel`, `.panel-head`, `.panel-title`, `.panel-note`, `.title-dot` | `AnalysisPage.vue` |
| `.tiles`, `.tile`, `.tile-label`, `.tile-value` | `AnalysisPage.vue` |
| `.stats`, `.stat`, `.stat-label`, `.stat-value`, `.stat-sub`, `.big` | `AnalysisPage.vue` |
| `.metrics`, `.metric-key`, `.metric-val`, `.key*`, `.legend`, `.ramp` | `AnalysisPage.vue` |
| `.turn-row`, `.turn-rows`, `.turn-head`, `.turn-name`, `.turn-delta`, `.turn-best` | `TurnsTable.vue` |
| `.seg-row`, `.seg-rows`, `.seg-head`, `.seg-source` | `TurnsTable.vue` |
| `.chart`, `.trace-head`, `.traces`, `.placeholder`, `.num`, `.lead` | `TelemetryChart.vue` |
| `.eng-*`, `.setup-*`, `.thread-select`, `.suggestion*`, `.md-*`, `.streaming` | `AiEngineerDossier.vue` |
| `.import-btn`, `.import-status`, `.error-banner`, `.info-banner` | `AnalysisPage.vue` |

Ни один селектор не должен остаться нераспределённым: список выше сверить с
полным перечнем из эталона и дополнить, если что-то не попало.

- [x] **Шаг 2: перенести стили и разметку**

Переносить дословно. Обязательно сохранить:
- сетку панелей и её `@media` из `web/analysis.html`;
- `.md-*` — оформление разметки ответов ИИ-инженера (заголовки, списки,
  таблицы, блоки кода, цитаты): это отдельная типографическая система, её
  теряют первой;
- `.eng-thinking-pulse` и `.streaming` — индикацию потокового ответа;
- цветовую логику дельт: `.good`/`.bad` от знака значения, `--accent` только
  на отрицательном.

Замена токенов на этой странице не нужна: `analysis.html` — источник
канонических имён (`--ink`, `--muted`, `--good`, `--bad`).

- [x] **Шаг 3: сохранить защиту от гонки запросов**

`CLAUDE.md` описывает инвариант: таблица поворотов сводит два параллельных
ответа (`/api/compare` и `/api/laps/{id}/ideal`), а быстрое переключение
кругов защищено счётчиком запросов — ответ по устаревшему кругу отбрасывается.
Проверить, что в `lapStore` этот счётчик есть; если нет — добавить: хранить
номер последнего запроса и в обработчике сравнивать со своим, устаревший
результат не применять.

- [x] **Шаг 4: сохранить обработку ошибок HTTP**

Инвариант из `CLAUDE.md`: у ошибки FastAPI тело тоже JSON (`{"detail": …}`),
поэтому без проверки `response.ok` оно уезжает дальше как данные. Проверить,
что `shared/api/client.ts` проверяет `ok` и что 404 (законно нет эталона, нет
чистых кругов) гасится отдельно от прочих ошибок, а те показываются баннером.

- [x] **Шаг 5: сравнить с эталоном**

`http://127.0.0.1:8799/analysis.html` против `http://127.0.0.1:5173/analysis`.
Сверить: таблицу поворотов с дельтами, график трасс, плитки метрик, панель
ИИ-инженера с оформленным markdown, пустые состояния, баннер ошибки.
Нужна база с импортированной сессией — если её нет, выполнить
`uv run iracing-coach import` на реальных `.ibt`.

- [x] **Шаг 6: коммит**

```bash
git add frontend/src/pages/analysis frontend/src/widgets
git commit -m "feat(frontend): разбор заездов по эталонному макету"
```

---

## Задача 7: живая телеметрия

**Файлы:**
- Изменить: `frontend/src/pages/live/LivePage.vue`,
  `frontend/src/widgets/live-hud/LiveHudGauges.vue`
- Эталон: `web/live.html` — стили `8-235`, разметка `237-365`, логика `366-656`

**Интерфейсы:**
- Потребляет: `TopBar`, `chrome.css`, `liveTelemetryStore`.
- Отдаёт: маршрут `/live`.

- [x] **Шаг 1: перенести с заменой токенов**

`live.html` объявлял `--ink: #e8e8e8` и `--ink-dim: #8a8a8a`, а канон — это
`--ink-2` и `--muted`. При переносе каждое `var(--ink)` заменить на
`var(--ink-2)`, каждое `var(--ink-dim)` — на `var(--muted)`, `var(--ok)` — на
`var(--good)`, `var(--ok-soft)` — на `var(--good-soft)`. Без этой замены
страница станет заметно светлее эталона.

Сохранить: `.hero` с крупными цифрами, `.strip`, `.cols`, `.delta-slot`,
`.spark`, `.bar`, `.feed` с сообщениями стратега, статусные цвета
(`.green`/`.yellow`/`.red`/`.white`/`.checkered` — флаги, `.pit`, `.warn`,
`.calm`), оба `@media` из `web/live.html`.

- [x] **Шаг 2: сохранить непрерывную дельту**

Последняя спека проекта (`docs/superpowers/specs/2026-07-25-live-delta-design.md`)
и план `docs/superpowers/plans/2026-07-26-live-delta.md` описывают live-дельту
к лучшему кругу. Прочитать их и убедиться, что порт сохраняет её отрисовку
(`.delta-slot`, знак и цвет) и частоту обновления.

- [x] **Шаг 3: сравнить с эталоном**

`http://127.0.0.1:8799/live.html` против `http://127.0.0.1:5173/live`.
Без запущенного iRacing проверяется офлайн-состояние: баннер «нет
соединения», пустые слоты. Если iRacing запущен — сверить поток.

- [x] **Шаг 4: коммит**

```bash
git add frontend/src/pages/live frontend/src/widgets/live-hud
git commit -m "feat(frontend): живая телеметрия по эталонному макету"
```

---

## Задача 8: профиль

**Файлы:**
- Изменить: `frontend/src/pages/profile/ProfilePage.vue`
- Эталон: `web/profile.html` — стили `18-132`, разметка `134-264`, логика `265-350`

**Интерфейсы:**
- Потребляет: `TopBar`, `chrome.css`, `profileStore`.
- Отдаёт: маршрут `/profile`.

- [x] **Шаг 1: перенести с заменой токенов**

`var(--ink-dim)` → `var(--muted)`, `var(--ok)` → `var(--good)`.

Сохранить: `.identity` с `.avatar` и `.name`, `.radar`/`.radar-wrap` —
диаграмму навыков (её теряют первой, это SVG в разметке), `.skills-row`,
`.bar-row`/`.bar-track`/`.bar-fill` — полосы рейтингов, `.career-table`,
таблицу кругов `.laps-grid`/`.laps-head`/`.laps-cols`/`.laps-body` с
`.lap-rank`/`.lap-time`/`.lap-track`/`.lap-car`/`.lap-date`, блок избранного
`.fav*`, `@media` из `web/profile.html`.

- [x] **Шаг 2: сравнить с эталоном**

`http://127.0.0.1:8799/profile.html` против `http://127.0.0.1:5173/profile`.
Профиль требует входа; если учётки нет, сверять по офлайн-состоянию
(сводка считается по локальной базе, `GET /api/profile` открыт).

- [x] **Шаг 3: коммит**

```bash
git add frontend/src/pages/profile
git commit -m "feat(frontend): профиль по эталонному макету"
```

---

## Задача 9: настройки

**Файлы:**
- Изменить: `frontend/src/pages/settings/SettingsPage.vue`
- Эталон: `web/settings.html` — стили `19-222`, разметка `224-414`, логика `415-579`

**Интерфейсы:**
- Потребляет: `TopBar`, `chrome.css`, `settingsStore`, `authStore` (выход).
- Отдаёт: маршрут `/settings`.

- [x] **Шаг 1: перенести с заменой токенов**

`var(--ink)` → `var(--ink-2)`, `var(--ink-dim)` → `var(--muted)`,
`var(--ok)` → `var(--good)`, `var(--ok-soft)` → `var(--good-soft)`.
`--field-bg` и `--field-border` уже в токенах.

Сохранить: сетку `.grid`/`.grid-col`/`.grid-full`, `.box`/`.field`,
`.toggle` — переключатели, `.save-btn`/`.mini-btn` с состоянием `.is-saved`,
`.pill`/`.led` — индикаторы состояния синхронизации, `.future`/`.future-note`
— блок «будет позже», `@media` из `web/settings.html`.

- [x] **Шаг 2: сохранить выход**

Выход живёт именно здесь (развилка его не показывает). Проверить, что кнопка
зовёт `POST /api/auth/logout` и после успеха уводит на `/`.

- [x] **Шаг 3: сравнить с эталоном**

`http://127.0.0.1:8799/settings.html` против `http://127.0.0.1:5173/settings`.
Проверить: сохранение поля показывает `.is-saved`, индикатор синхронизации
меняет цвет, переключатели переключаются.

- [x] **Шаг 4: коммит**

```bash
git add frontend/src/pages/settings
git commit -m "feat(frontend): настройки по эталонному макету"
```

---

## Задача 10: гейт профиля в SPA

Серверный редирект `/profile` → `/?next=/profile`
(`iracing_coach/api.py:1141`) срабатывает только на реальном HTTP-запросе.
Внутри SPA переход по `<router-link to="/profile">` до сервера не доходит, и
гейт молча не работает: страница профиля открывается без учётки. Серверный
редирект остаётся (набранный руками путь им и ловится), клиентский guard —
вторым слоем.

**Файлы:**
- Изменить: `frontend/src/app/router/index.ts`, `frontend/src/entities/auth/model/authStore.ts`
- Тест: `frontend/src/app/router/index.spec.ts` — **см. Шаг 1 о выборе раннера**

**Интерфейсы:**
- Потребляет: `GET /api/auth/status` → `{ authenticated, email, client_id, online, last_sync }`.
- Отдаёт: `authStore.status` и `authStore.fetchStatus(): Promise<void>`; guard
  на маршруте `profile`.

- [x] **Шаг 1: завести раннер тестов**

Тестов у фронтенда сейчас нет вовсе. Поставить Vitest:

```bash
cd frontend && npm i -D vitest
```

В `package.json` в `scripts`: `"test": "vitest run"`.

- [x] **Шаг 2: написать падающий тест**

Создать `frontend/src/app/router/index.spec.ts`:

```ts
import { describe, expect, it, vi } from 'vitest'
import { createRouter, createMemoryHistory } from 'vue-router'
import { routes, attachAuthGuard } from './index'

describe('гейт профиля', () => {
  it('уводит на вход с ?next, когда учётки нет', async () => {
    const router = createRouter({ history: createMemoryHistory(), routes })
    attachAuthGuard(router, { isAuthenticated: async () => false })
    await router.push('/profile')
    expect(router.currentRoute.value.fullPath).toBe('/?next=/profile')
  })

  it('пускает на профиль, когда учётка есть', async () => {
    const router = createRouter({ history: createMemoryHistory(), routes })
    attachAuthGuard(router, { isAuthenticated: async () => true })
    await router.push('/profile')
    expect(router.currentRoute.value.fullPath).toBe('/profile')
  })

  it('не гейтит остальные маршруты', async () => {
    const router = createRouter({ history: createMemoryHistory(), routes })
    const probe = vi.fn(async () => false)
    attachAuthGuard(router, { isAuthenticated: probe })
    await router.push('/analysis')
    expect(router.currentRoute.value.fullPath).toBe('/analysis')
    expect(probe).not.toHaveBeenCalled()
  })
})
```

- [x] **Шаг 3: убедиться, что тест падает**

```bash
cd frontend && npm test
```

Ожидается: FAIL — `attachAuthGuard` и `routes` не экспортируются из
`app/router/index.ts`.

- [x] **Шаг 4: реализовать**

В `frontend/src/app/router/index.ts` вынести `routes` в экспорт и добавить:

```ts
/** Кто решает, есть ли учётка. Отдельным интерфейсом — чтобы guard
 *  тестировался без сети и без Pinia. */
export interface AuthProbe {
  isAuthenticated: () => Promise<boolean>
}

/** Клиентский слой гейта профиля. Серверный редирект в api.py ловит только
 *  набранный руками путь: переход внутри SPA до сервера не доходит, и без
 *  этого guard'а профиль открывался бы без учётки. Проверяем ровно этот
 *  маршрут — остальные страницы открыты всем, локальный анализ учётки не
 *  требует. */
export function attachAuthGuard(router: Router, probe: AuthProbe): void {
  router.beforeEach(async (to) => {
    if (to.name !== 'profile') return true
    if (await probe.isAuthenticated()) return true
    return { path: '/', query: { next: to.path } }
  })
}
```

В `main.ts` — вызвать `attachAuthGuard(router, { isAuthenticated: () => useAuthStore().isAuthenticated() })`
после `app.use(router)`, где `isAuthenticated` в сторе дёргает
`GET /api/auth/status` и отдаёт поле `authenticated`.

- [x] **Шаг 5: убедиться, что тест проходит**

```bash
cd frontend && npm test
```

Ожидается: PASS, три теста.

- [x] **Шаг 6: проверить руками**

Без учётки: перейти `/main` → «Profile». Ожидается: адрес становится
`/?next=/profile`, показана страница входа. Набрать `/profile` руками —
серверный редирект приводит туда же.

- [x] **Шаг 7: коммит**

```bash
git add frontend/src/app/router frontend/src/entities/auth frontend/src/main.ts frontend/package.json
git commit -m "fix(frontend): клиентский гейт профиля, серверного мало в SPA"
```

---

## Задача 11: сборка и её место в запуске

Сейчас `web/dist` не в git, а `web/vendor/vue.global.prod.js` из рабочей копии
удалён: в таком состоянии свежий клон не поднимается — все маршруты страниц
отдают `web/dist/index.html`, которого нет. Это ровно тот отказ, от которого
`CLAUDE.md` защищался словами «шага сборки в проекте нет».

**Файлы:**
- Изменить: `.gitignore`, `CLAUDE.md`, `README.md`, `.claude/launch.json`
- Тест: `tests/test_api.py`

- [x] **Шаг 1: написать падающий тест на понятный отказ**

Добавить в `tests/test_api.py`:

```python
def test_missing_build_says_what_to_do(monkeypatch, client):
    """Страница без собранного фронтенда объясняет, что делать.

    Без сборки `web/dist/index.html` нет, и раньше FileResponse падал
    внутренней 500 без текста: выглядело как поломка API, а не как забытый
    `npm run build`.
    """
    monkeypatch.setattr(api, "DIST_DIR", Path("/nonexistent"))
    response = client.get("/main")
    assert response.status_code == 503
    assert "npm run build" in response.text
```

- [x] **Шаг 2: убедиться, что тест падает**

```bash
uv run pytest tests/test_api.py::test_missing_build_says_what_to_do -v
```

Ожидается: FAIL — сейчас отдаётся либо 200 со старым html, либо 500.

- [x] **Шаг 3: реализовать**

В `iracing_coach/api.py` заменить `_page()`:

```python
def _page() -> FileResponse:
    """Отдать собранное SPA. Без сборки — 503 с тем, что делать.

    Раньше здесь был фолбэк на `web/<name>.html`. Он ушёл вместе со
    страницами: фолбэк на файл, которого нет, отдавал 500 без текста, и
    забытый `npm run build` читался как поломка бэкенда.
    """
    index = DIST_DIR / "index.html"
    if not index.exists():
        raise HTTPException(503, "фронтенд не собран: cd frontend && npm run build")
    return FileResponse(index, headers=_REVALIDATE)
```

Все вызовы `_page("…")` заменить на `_page()`. В `profile_page()` — тот же
разбор, но с `_NO_STORE`.

- [x] **Шаг 4: прогнать тесты**

```bash
uv run pytest -q
```

Ожидается: PASS, число падений не выше базового из Задачи 0 Шага 6.
`test_pages_are_revalidated_by_browser` должен остаться зелёным —
`_REVALIDATE` на месте.

- [x] **Шаг 5: закрепить, что сборка коммитится**

Собранный фронтенд коммитится: `uv sync` должен остаться единственной
установкой для того, кто не трогает фронтенд, а `npm run build` перед каждым
запуском — та самая молчаливая поломка, от которой уходили. Задача 0.5 уже
убрала `web/dist/` из `.gitignore`, сделав это возможным.

Сторож на будущее — сборка не должна снова стать некоммитабельной:

```bash
find web/dist -type f -size +10M
```

Ожидается: пусто. Если что-то нашлось, разбираться с этим, а не возвращать
`web/dist/` в `.gitignore`: 503 из Шага 3 объясняет забытую сборку, но не
избавляет от неё.

Добавить в `.claude/launch.json` конфигурацию, поднимающую Vite на 5173
рядом с uvicorn, — для работы над фронтендом с горячей перезагрузкой.

- [x] **Шаг 6: обновить CLAUDE.md**

Раздел «Фронтенд: Vue без сборки» устарел целиком. Переписать:
- сборка есть, стек — Vite + Vue 3 SFC + TS + Pinia + vue-router;
- `web/vendor/vue.global.prod.js` больше нет;
- утверждение «`web/main.html` — единственная страница без Vue» снять;
- требование «марка продублирована в двух файлах и должна меняться в обоих»
  заменить на «марка живёт в `shared/ui/BrandMark.vue`»;
- добавить инвариант токенов: единственный `:root` в
  `shared/styles/tokens.css`, расхождения разведены по именам
  (`--ink`/`--ink-2`, `--ink-dim`/`--muted`), почему — из шапки файла;
- добавить инвариант гейта: серверный редирект **и** клиентский guard, по
  одному нельзя;
- сохранить как есть разделы про `no-cache`/`no-store` и про проверку
  `response.ok` — они по-прежнему верны.

- [x] **Шаг 7: обновить README**

Добавить установку фронтенда и команды `npm run dev` / `npm run build`,
поправить упоминания `web/*.html`.

- [x] **Шаг 8: коммит**

```bash
git add -A
git commit -m "chore: сборка фронтенда как часть запуска, CLAUDE.md под новый стек"
```

---

## Задача 12: снять эталон

Только после приёмки всех шести страниц. До этого момента `web/*.html` —
единственный носитель дизайна, и удалять их нельзя.

**Файлы:**
- Удалить: `web/analysis.html`, `web/live.html`, `web/login.html`,
  `web/main.html`, `web/profile.html`, `web/settings.html`,
  `web/vendor/vue.global.prod.js`, `web/fonts.css`, `web/fonts/`,
  `web/track_loop.webm`, `frontend/scripts/reference-server.mjs`
- Изменить: `frontend/package.json` (убрать скрипт `reference`), `tests/test_api.py`

- [x] **Шаг 1: убедиться, что все шесть страниц приняты**

Пройти по Задачам 3–9 и проверить, что чекбокс сравнения с эталоном отмечен у
каждой. Если хоть одна не сверена — остановиться, эталон ещё нужен.

- [x] **Шаг 2: перенести оставшиеся ассеты**

Убедиться, что `frontend/public/` содержит `fonts.css`, `fonts/`,
`track_loop.webm`, `favicon.svg` — всё, на что ссылается собранное
приложение. Проверить сборкой:

```bash
cd frontend && npm run build
```

Затем открыть `http://127.0.0.1:8712/` и в панели сети браузера проверить: ни
одного 404, ни одного запроса за пределы origin.

- [x] **Шаг 3: удалить эталон и стенд**

```bash
git rm web/analysis.html web/live.html web/login.html web/main.html web/profile.html web/settings.html web/fonts.css web/track_loop.webm frontend/scripts/reference-server.mjs
git rm -r web/fonts web/vendor
```

Из `frontend/package.json` убрать скрипт `reference`.

- [x] **Шаг 4: почистить тесты**

Найти в `tests/` все упоминания удалённых файлов и путей `web/*.html`:

```bash
uv run pytest -q
```

Падения от отсутствующих файлов — починить, переведя проверки на
`web/dist/index.html`. `test_pages_are_revalidated_by_browser` оставить: он
про заголовки, а не про имена файлов.

- [x] **Шаг 5: финальная проверка**

```bash
uv run pytest -q
```

Ожидается: PASS.

```bash
cd frontend && npm test && npm run build
```

Ожидается: PASS, сборка проходит.

Обойти руками все шесть маршрутов на `http://127.0.0.1:8712`: `/`, `/main`,
`/analysis`, `/live`, `/profile`, `/settings`. Проверить, что консоль браузера
чиста.

- [x] **Шаг 6: коммит**

```bash
git add -A
git commit -m "chore(web): снять эталонные страницы, дизайн перенесён в SPA"
```

---

## Самопроверка плана

**Покрытие.** Шесть страниц — Задачи 3, 4, 6, 7, 8, 9. Четыре виджета —
внутри Задач 6 и 7. Дубли (знак, фон, обвязка) — Задачи 2 и 5. Токены и
анимация — Задача 1. Требование «не потерять общий вид» — стенд сравнения в
Задаче 0 и шаг сверки с эталоном в каждой страничной задаче. Найденные
попутно дефекты: гейт профиля — Задача 10, отказ без сборки и устаревший
`CLAUDE.md` — Задача 11, моджибака в `index.html` и мусор шаблона — Задача 1.

**Заглушки.** Единственные места, где план не приводит CSS дословно, — шаги
переноса стилей страниц: там указан файл-источник, диапазон строк и полный
перечень селекторов с адресом назначения. Дублировать 60 КБ CSS в план
означало бы завести второй источник правды.

**Согласованность имён.** `BrandMark(size)`, `AmbientBackdrop(variant)`,
`TopBar(crumb, to)`, `attachAuthGuard(router, probe)`, `AuthProbe.isAuthenticated`,
`routes` — объявлены в Задачах 2, 5, 10 и используются под теми же именами в
Задачах 3, 4, 6–9. Токены из таблицы «Глобальные ограничения» — единственный
их источник; правило замены `--ink`→`--ink-2` и `--ink-dim`→`--muted`
повторено в Задачах 7, 8, 9 адресно, потому что задачи читаются вразнобой.

**Известный риск.** Задача 2 Шаг 2 содержит конфликт: `.sweep-1/2/3` не могут
одновременно нести значения обоих вариантов фона. Разрешение описано в самом
шаге (префикс `.is-panel`/`.is-stage`) — реализующий обязан его применить, а
не скопировать набросок как есть.
