// @ts-check
// Бутстрап analysis.html. Вынесен из инлайн-<script>, чтобы Vue мог грузиться с
// `defer` параллельно с разбором HTML (см. login.js — там же обоснование).
//
// HTTP-обёртки (`get`/`post`/`optional`/`ApiError`) живут в `web/app/api.js`,
// который подключается ДО этого файла через `<script defer>`, и открывают
// `window.api`. Локальные дубликаты удалены — используется типизированный слой.

/**
 * @typedef {import('/static/api-types').EngineerEvent} EngineerEvent
 * @typedef {import('/static/api-types').SessionRow} SessionRow
 * @typedef {import('/static/api-types').LapRow} LapRow
 * @typedef {import('/static/api-types').LapDetailResponse} LapDetailResponse
 * @typedef {import('/static/api-types').CompareResponse} CompareResponse
 * @typedef {import('/static/api-types').LapTraceResponse} LapTraceResponse
 * @typedef {import('/static/api-types').IdealLapResponse} IdealLapResponse
 * @typedef {import('/static/api-types').IdealSegment} IdealSegment
 * @typedef {import('/static/api-types').AiStatusResponse} AiStatusResponse
 * @typedef {import('/static/api-types').SetupResponse} SetupResponse
 * @typedef {import('/static/api-types').ThreadRow} ThreadRow
 * @typedef {import('/static/api-types').ThreadDetailResponse} ThreadDetailResponse
 * @typedef {import('/static/api-types').AuthStatusResponse} AuthStatusResponse
 * @typedef {import('/static/api-types').Garage61StatusResponse} Garage61StatusResponse
 * @typedef {import('/static/api-types').ImportResponse} ImportResponse
 */

const { createApp, ref, computed, watch, onMounted } = Vue;
const api = window.api;
const { optional, ApiError } = api;

createApp({
  setup() {
    const sessions = ref([]);
    const sessionId = ref(null);
    const laps = ref([]);
    const lapId = ref(null);
    const idealScope = ref("all");
    const importing = ref(false);
    const importStatus = ref("");

    const detail = ref(null);
    const comparison = ref(null);
    const ideal = ref(null);
    const trace = ref(null);
    const refTrace = ref(null);
    const trackMap = ref(null);

    // Статус входа для честной деградации: null, пока не узнали, потом объект
    // /api/auth/status. Баннер молчит, пока состояние неизвестно, — иначе он
    // мигал бы на каждой загрузке страницы до ответа сервера.
    const authStatus = ref(null);
    const showOfflineBanner = computed(
      () => authStatus.value !== null && !(authStatus.value.authenticated && authStatus.value.online)
    );

    // Эталон сравнения: локальный лучший круг ("best") или community-круг
    // Garage61 ("community"). Инициализируется из lap_detail.reference_kind
    // (бэкенд ставит community приоритетнее, когда он есть) при загрузке круга;
    // пилот переключает вручную сегментным контролом в шапке.
    const refKind = ref(/** @type {"best" | "community"} */ ("best"));

    // Статус Garage61 — нужен для disabled-состояния селектора community и для
    // баннера «community недоступен». null, пока не спросили; сбой не роняет
    // страницу (мягкая деградация по образцу authStatus).
    const g61Status = ref(null);

    // Загрузчики ниже ошибки поштучно не ловят: любая непойманная — поломка, и
    // место ей одно, в баннере наверху. Молча гасить их нельзя — так пустой
    // экран выдаёт себя за «данных нет».
    const error = ref(null);
    window.addEventListener("unhandledrejection", (e) => {
      const reason = e.reason;
      error.value =
        reason instanceof ApiError
          ? `ошибка ${reason.status}: ${reason.message}`
          : String(reason?.message ?? reason);
      e.preventDefault();
    });

    // Гонка ответов: при быстром переключении кругов ответ по старому кругу
    // может прийти позже нового. Считаем актуальным только последний запрос.
    let idealSeq = 0;

    // ---------- форматирование ----------

    /** Секунды в «1:32.114». Меньше минуты — без ведущего нуля минут. */
    function fmtTime(sec) {
      if (sec == null || !isFinite(sec)) return "—";
      const m = Math.floor(sec / 60);
      const s = sec - m * 60;
      return m > 0 ? `${m}:${s.toFixed(3).padStart(6, "0")}` : s.toFixed(3);
    }

    const fmtDelta = (d) =>
      d == null || !isFinite(d) ? "—" : `${d >= 0 ? "+" : "−"}${Math.abs(d).toFixed(3)}s`;

    const fmtNum = (v, digits = 3) =>
      v == null || !isFinite(v) ? "—" : Number(v).toFixed(digits);

    // ---------- загрузка ----------

    async function reloadSessions() {
      const currentId = sessionId.value;
      sessions.value = (await api.getSessions()) || [];
      if (sessions.value.length) {
        if (!sessions.value.some((s) => s.id === currentId)) {
          sessionId.value = sessions.value[0].id;
        }
      } else {
        sessionId.value = null;
      }
    }

    async function runImport() {
      if (importing.value) return;
      importing.value = true;
      importStatus.value = "";
      try {
        const res = await api.importTelemetry();
        await reloadSessions();
        if (res.imported_files > 0) {
          importStatus.value = `Импортировано: ${res.imported_files} (кругов: ${res.laps_imported})`;
        } else {
          importStatus.value = `Новых файлов не найдено (${res.skipped_files} пропущено)`;
        }
        setTimeout(() => {
          if (importStatus.value) importStatus.value = "";
        }, 5000);
      } catch (err) {
        const msg = err instanceof ApiError ? err.message : String(err?.message ?? err);
        error.value = `Ошибка импорта: ${msg}`;
      } finally {
        importing.value = false;
      }
    }

    onMounted(async () => {
      // /api/auth/status всегда отвечает 200 (см. api.py), но статус входа —
      // не критичные данные дашборда: сбой здесь ловим сами и не даём ему
      // всплыть через unhandledrejection в error-баннер, иначе недоступность
      // необязательного онлайн-обогащения выглядела бы как поломка страницы.
      try {
        authStatus.value = await api.getAuthStatus();
      } catch (e) {
        authStatus.value = { authenticated: false, online: false };
      }

      // Garage61-статус — та же категория «необязательного обогащения»:
      // селектор community и баннер строятся по нему, но его отсутствие не
      // должно ронять локальный разбор. optional() гасит 404, остальное —
      // тихий null.
      try {
        g61Status.value = await api.getGarage61Status();
      } catch (e) {
        g61Status.value = null;
      }

      await reloadSessions();
    });

    watch(sessionId, async (id) => {
      if (id == null) return;
      laps.value = (await api.getSessionLaps(id)) || [];
      lapId.value = laps.value.length ? laps.value[0].id : null;
    });

    // Один наблюдатель на [lapId, refKind]: смена круга грузит всё (детали,
    // трассировку, compare, ref-trace), смена эталона — только compare и
    // ref-trace. Та же защита от устаревшего ответа (loadSeq): при быстром
    // переключении кругов или эталона ответ по старому состоянию отбрасывается.
    let loadSeq = 0;
    watch([lapId, refKind], async ([id, kind], [prevId]) => {
      const seq = ++loadSeq;
      const lapChanged = id !== prevId;
      if (lapChanged) {
        detail.value = comparison.value = trace.value = refTrace.value = trackMap.value = null;
        error.value = null;
      } else {
        // Сменился только эталон — детали круга и своя трассировка остаются,
        // перерисовывать нужно лишь delta-кривую и overlay скорости эталона.
        comparison.value = refTrace.value = null;
      }
      if (id == null) return;

      if (lapChanged) {
        const [d, t] = await Promise.all([
          api.getLapDetail(id),
          api.getLapTrace(id, "Speed,Throttle,Brake"),
        ]);
        if (seq !== loadSeq) return;
        detail.value = d;
        trace.value = t;
        trackMap.value = d.track_map;

        // Бэкенд ставит community приоритетнее best, когда он есть (см.
        // api.py LapDetailResponse.reference_kind). Подтягиваем селектор к
        // этому выбору на каждом новом круге; ручное переключение пилота
        // переписывает это значение до следующей смены круга.
        const backendKind = d.reference_kind === "community" ? "community" : "best";
        if (refKind.value !== backendKind) {
          refKind.value = backendKind;
          return; // повторный запуск наблюдателя загрузит compare для нового kind
        }
      }

      const c = await optional(api.getCompare(id, kind));
      if (seq !== loadSeq) return;
      comparison.value = c;

      // Overlay скорости эталона: запрашивается по laps.id. У community
      // reference_lap_id === null — community-круг живёт в отдельной таблице
      // и не имеет /api/laps/{id}/trace (такой ручки нет, см. план Этап 4).
      // Поэтому для community overlay намеренно НЕ рисуем: график скорости
      // показывает свою кривую, а разница видна по delta-кривой ниже. Это
      // сознательное упрощение, а не пропуск фичи.
      if (c && c.reference_lap_id != null) {
        const r = await api.getLapTrace(c.reference_lap_id, "Speed");
        if (seq === loadSeq) refTrace.value = r;
      }
    });

    watch([lapId, idealScope], async ([id, scope]) => {
      const seq = ++idealSeq;
      ideal.value = null;
      if (id == null) return;
      const result = await optional(api.getIdealLap(id, scope));
      if (seq === idealSeq) ideal.value = result;
    });

    // ---------- инженер по сетапу ----------
    //
    // Панель привязана к сессии, а не к кругу. Разворачивание лишь подгружает
    // статус и сетап (дёшево); сам разбор стоит денег и запускается кнопкой.

    const engineerOpen = ref(false);
    const aiStatus = ref(null);
    const setup = ref([]);
    const threadId = ref(null);
    const engineerText = ref("");
    const toolActivity = ref("");
    const engineerRunning = ref(false);
    const engineerError = ref("");
    const askText = ref("");

    const trackThreads = ref([]);
    const selectedThreadId = ref(null);
    const loadingThread = ref(false);

    // Тот же приём, что и с кругами: номер запроса растёт при смене сессии и на
    // каждом запуске, и кадры устаревшего треда отбрасываются.
    let engSeq = 0;

    const engineerBusy = computed(() => engineerRunning.value || aiStatus.value == null || loadingThread.value);

    async function loadEngineerContext() {
      const id = sessionId.value;
      if (id == null) return;
      loadingThread.value = true;
      try {
        const [status, setupResp] = await Promise.all([
          api.getAiStatus(),
          api.getSessionSetup(id),
        ]);
        aiStatus.value = status;
        setup.value = setupResp.setup || [];

        const s = session.value;
        let threads = [];
        if (s && s.track_id && s.car_id) {
          threads = (await optional(api.getTrackCarThreads(s.track_id, s.car_id))) || [];
        } else {
          threads = (await optional(api.getSessionThreads(id))) || [];
        }
        trackThreads.value = threads;

        const sessionThread = threads.find((t) => t.session_id === id);
        const targetThread = sessionThread || (threads.length ? threads[0] : null);

        if (targetThread) {
          await loadThread(targetThread.id);
        } else {
          threadId.value = null;
          selectedThreadId.value = null;
          engineerText.value = "";
        }
      } finally {
        loadingThread.value = false;
      }
    }

    async function loadThread(tid) {
      if (!tid) return;
      loadingThread.value = true;
      try {
        const data = await api.getThread(tid);
        threadId.value = tid;
        selectedThreadId.value = tid;

        // Дефолтный вопрос первого хода — не пилотский, в истории его не место.
        // Текст берём из /api/ai/status: копия в разметке разъедется с
        // питоновской константой при первой же правке.
        const seedQuestion = aiStatus.value?.default_question || "";
        const textParts = [];
        for (const m of data.messages || []) {
          if (m.role === "user" && m.content) {
            let userQ = m.content;
            if (userQ.includes("---\n")) {
              userQ = userQ.split("---\n").pop().trim();
            }
            if (userQ && !userQ.startsWith("# Досье") && userQ !== seedQuestion) {
              textParts.push(`> **Вопрос:** ${userQ}`);
            }
          } else if (m.role === "assistant" && m.content) {
            textParts.push(m.content);
          }
        }
        engineerText.value = textParts.join("\n\n");
      } catch (err) {
        engineerError.value = `Не удалось загрузить чат: ${err.message}`;
      } finally {
        loadingThread.value = false;
      }
    }

    async function switchThread() {
      if (selectedThreadId.value) {
        await loadThread(selectedThreadId.value);
      }
    }

    // Подпись чата в списке. Одна сессия за вечер набирает несколько тредов,
    // поэтому «сессия + дата» их не различает — пункты выходят одинаковыми.
    // Различают время и объём; номер треда идёт первым как единственное
    // заведомо уникальное поле (два пустых треда бывают и в одну минуту).
    // `created_at` пишется в UTC (`datetime('now')`) — показываем по местным.
    function threadLabel(t) {
      const who = t.session_id === sessionId.value ? "Эта сессия" : `Сессия #${t.session_id}`;
      const at = t.created_at ? new Date(`${t.created_at.replace(" ", "T")}Z`) : null;
      const stamp = at && !isNaN(at)
        ? ` · ${at.toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}`
        : "";
      const size = t.message_count ? ` · ${t.message_count} сообщ.` : "";
      return `#${t.id} · ${who}${stamp}${size}`;
    }

    function toggleEngineer() {
      engineerOpen.value = !engineerOpen.value;
      if (engineerOpen.value && aiStatus.value == null) loadEngineerContext();
    }

    // Сменилась сессия — прежний тред больше не наш: гасим состояние и
    // отбрасываем возможный текущий стрим.
    watch(sessionId, () => {
      engSeq++;
      threadId.value = null;
      engineerText.value = "";
      toolActivity.value = "";
      engineerError.value = "";
      engineerRunning.value = false;
      aiStatus.value = null;
      setup.value = [];
      setupQuery.value = "";
      if (engineerOpen.value) loadEngineerContext();
    });

    /** Одна нагрузка кадра SSE в состояние панели.
     * @param {EngineerEvent} evt */
    function applyFrame(evt) {
      if (evt.type === "text") {
        engineerText.value += evt.text;
      } else if (evt.type === "tool") {
        const bits = Object.entries(evt.arguments || {}).map(([k, v]) => `${k}=${v}`).join(" ");
        toolActivity.value = `инженер смотрит: ${evt.name}${bits ? " " + bits : ""}`;
      } else if (evt.type === "truncated") {
        toolActivity.value = `достигнут потолок раундов (${evt.rounds})`;
      } else if (evt.type === "done") {
        threadId.value = evt.thread_id;
        toolActivity.value = "";
        engineerRunning.value = false;
      } else if (evt.type === "error") {
        engineerError.value = evt.detail;
        engineerRunning.value = false;
      }
    }

    // Ручки инженера — POST, поэтому EventSource не годится: читаем стрим сами
    // через fetch + ReadableStream и режем на кадры по пустой строке.
    async function streamEngineer(url, question, seq) {
      const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new ApiError(response.status, body?.detail ?? response.statusText);
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let sep;
        while ((sep = buffer.indexOf("\n\n")) >= 0) {
          const frame = buffer.slice(0, sep);
          buffer = buffer.slice(sep + 2);
          if (seq !== engSeq) return; // тред устарел — молча выходим
          const line = frame.split("\n").find((l) => l.startsWith("data:"));
          if (line) applyFrame(JSON.parse(line.slice(5).trim()));
        }
      }
    }

    function engineerFailure(error, seq) {
      if (seq !== engSeq) return;
      engineerError.value =
        error instanceof ApiError
          ? `ошибка ${error.status}: ${error.message}`
          : String(error?.message ?? error);
      engineerRunning.value = false;
    }

    async function runEngineer() {
      const id = sessionId.value;
      if (id == null || engineerRunning.value) return;
      const seq = ++engSeq;
      engineerText.value = "";
      toolActivity.value = "Инженер размышляет над решением…";
      engineerError.value = "";
      threadId.value = null;
      engineerRunning.value = true;
      try {
        await streamEngineer(`/api/sessions/${id}/engineer`, "", seq);
      } catch (error) {
        engineerFailure(error, seq);
      }
    }

    async function askEngineer() {
      const question = askText.value.trim();
      if (!question || threadId.value == null || engineerRunning.value) return;
      const seq = ++engSeq;
      const tid = threadId.value;
      engineerText.value += `\n\n> **Вопрос:** ${question}\n\n`;
      toolActivity.value = "Инженер размышляет над решением…";
      engineerError.value = "";
      askText.value = "";
      engineerRunning.value = true;
      try {
        await streamEngineer(`/api/threads/${tid}/messages`, question, seq);
      } catch (error) {
        engineerFailure(error, seq);
      }
    }

    // ---------- форматирование markdown ----------

    const setupQuery = ref("");

    const filteredSetup = computed(() => {
      const q = setupQuery.value.trim().toLowerCase();
      if (!q) return setup.value;
      return setup.value.filter(
        (p) => p.path.toLowerCase().includes(q) || p.raw.toLowerCase().includes(q)
      );
    });

    const groupedSetup = computed(() => {
      const groups = {};
      for (const p of filteredSetup.value) {
        const parts = p.path.split(".");
        const category = parts.length > 1 ? parts[0] : "General";
        const shortKey = parts.length > 1 ? parts.slice(1).join(" · ") : p.path;
        if (!groups[category]) groups[category] = [];
        groups[category].push({ ...p, shortKey });
      }
      return groups;
    });

    function renderMarkdownTable(block) {
      const lines = block.split("\n").map((l) => l.trim()).filter(Boolean);
      if (lines.length < 2) return null;
      const isSeparator = (l) => /^\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)+\|?$/.test(l);
      if (!isSeparator(lines[1])) return null;

      const parseRow = (line) => {
        let clean = line;
        if (clean.startsWith("|")) clean = clean.slice(1);
        if (clean.endsWith("|")) clean = clean.slice(0, -1);
        return clean.split("|").map((cell) => cell.trim());
      };

      const headerCells = parseRow(lines[0]);
      const rows = lines.slice(2).map(parseRow);

      let html = '<div class="md-table-wrap"><table class="md-table"><thead><tr>';
      for (const cell of headerCells) {
        html += `<th>${cell}</th>`;
      }
      html += "</tr></thead><tbody>";

      for (const row of rows) {
        html += "<tr>";
        for (let i = 0; i < headerCells.length; i++) {
          html += `<td>${row[i] ?? ""}</td>`;
        }
        html += "</tr>";
      }

      html += "</tbody></table></div>";
      return html;
    }

    function renderMarkdown(text) {
      if (!text) return "";
      let html = text
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");

      html = html.replace(/```([\s\S]*?)```/g, (_, p1) => `<pre class="md-codeblock"><code>${p1.trim()}</code></pre>`);
      html = html.replace(/`([^`]+)`/g, '<code class="md-inline-code">$1</code>');
      html = html.replace(/^### (.*$)/gim, '<h4 class="md-h3">$1</h4>');
      html = html.replace(/^## (.*$)/gim, '<h3 class="md-h2">$1</h3>');
      html = html.replace(/^# (.*$)/gim, '<h2 class="md-h1">$1</h2>');
      html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
      html = html.replace(/\*([^*]+)\*/g, '<em>$1</em>');
      html = html.replace(/^\s*[-*]\s+(.*$)/gim, '<li class="md-li">$1</li>');
      html = html.replace(/^\s*\d+\.\s+(.*$)/gim, '<li class="md-li-num">$1</li>');
      html = html.replace(/((?:<li class="md-li">.*<\/li>\n?)+)/g, '<ul class="md-ul">$1</ul>');
      html = html.replace(/((?:<li class="md-li-num">.*<\/li>\n?)+)/g, '<ol class="md-ol">$1</ol>');
      html = html.replace(/^&gt;\s+(.*$)/gim, '<blockquote class="md-quote">$1</blockquote>');

      const blocks = html.split(/\n\n+/);
      return blocks.map((b) => {
        b = b.trim();
        if (!b) return "";
        const tableHtml = renderMarkdownTable(b);
        if (tableHtml) return tableHtml;
        if (
          b.startsWith("<h") ||
          b.startsWith("<ul") ||
          b.startsWith("<ol") ||
          b.startsWith("<pre") ||
          b.startsWith("<blockquote")
        ) {
          return b;
        }
        return `<p class="md-p">${b.replace(/\n/g, "<br>")}</p>`;
      }).join("");
    }

    const renderedEngineerText = computed(() => renderMarkdown(engineerText.value));

    // ---------- производные значения ----------

    const session = computed(() => sessions.value.find((s) => s.id === sessionId.value) || null);
    const lap = computed(() => laps.value.find((l) => l.id === lapId.value) || null);

    const findings = computed(() => (detail.value ? detail.value.findings : []));
    const metrics = computed(() => (detail.value ? detail.value.metrics : {}));
    const metricCount = computed(() => Object.keys(metrics.value).length);

    const refLabel = computed(() => {
      if (refKind.value === "community") return "Community (Garage61)";
      const ref = comparison.value ? comparison.value.reference_lap_id : null;
      return ref ? `Local best lap #${ref}` : "Local best";
    });

    // Community-эталон доступен, только если он есть для этой связки трасса+
    // машина: бэкенд выставляет lap_detail.reference_kind='community', когда
    // community-круг найден и быстрее локального. Иначе селектор community
    // выключен — compare?reference=community всё равно вернул бы 404.
    const communityAvailable = computed(
      () => detail.value != null && detail.value.reference_kind === "community"
    );

    // Подсказка для disabled-кнопки community: объясняет причину.
    const communityTitle = computed(() => {
      if (communityAvailable.value) return "Сравнить с community-эталоном Garage61";
      const authed = g61Status.value && g61Status.value.authenticated;
      return authed
        ? "Для этой связки нет community-круга быстрее вашего"
        : "Нужен вход в Garage61 и Pro — раздел Settings";
    });

    // Плашка «community недоступен»: показывается, когда для текущего круга
    // community-эталона нет И пилот не вошёл в Garage61 — то есть случай, где
    // вход мог бы что-то изменить. Authed-пилот без community-эталона плашку
    // не видит (Pro есть, просто чужих быстрых кругов под связку не нашлось).
    const showCommunityBanner = computed(
      () =>
        !communityAvailable.value &&
        g61Status.value != null &&
        !g61Status.value.authenticated
    );

    const losing = computed(() =>
      comparison.value ? fmtDelta(comparison.value.total_delta) : "no ref"
    );

    const losingClass = computed(() => {
      if (!comparison.value) return "";
      return comparison.value.total_delta > 0 ? "bad" : "good";
    });

    // Без этой оговорки «Lap Time − Session Best» на экране не сойдётся с
    // «Losing»: первое — официальное время со стартом с решётки, второе
    // считается от линии до линии.
    const lineToLine = computed(() => {
      const c = comparison.value;
      if (!c || Math.abs(c.lap_time - c.lap_duration) <= 0.1) return "";
      return `line to line ${fmtTime(c.lap_duration)}`;
    });

    /** Лучшее время участка по номеру поворота — из идеального круга. */
    const idealByTurn = computed(() => {
      const map = {};
      if (ideal.value) {
        for (const s of ideal.value.segments) {
          if (s.turn_no != null) map[s.turn_no] = s.duration_s;
        }
      }
      return map;
    });

    // Ради этой строки всё и затевалось: таблица поворотов сводит два
    // независимых ответа (/compare и /ideal), и колонка Best дорисовывается
    // сама, когда идеал доедет. Раньше это был проход по DOM после загрузки.
    const turnRows = computed(() =>
      (comparison.value ? comparison.value.per_turn : []).map((t) => ({
        ...t,
        best: idealByTurn.value[t.turn_no] ?? null,
      }))
    );

    const turnsPlaceholder = computed(() =>
      comparison.value
        ? "No turns marked for this track + car yet."
        : "No reference lap selected for this track + car yet."
    );

    const idealSegments = computed(() => (ideal.value ? ideal.value.segments : []));

    const idealSummary = computed(() => {
      const i = ideal.value;
      if (!i) return "No clean laps available to build an ideal lap.";
      // «Резерв» — сколько лежит между лучшим реальным кругом и идеальным:
      // время, которое пилот уже показывал, но раскидал по разным кругам.
      let s =
        `Ideal ${fmtTime(i.ideal_time)} from ${i.lap_count} clean laps · ` +
        `best real ${fmtTime(i.best_real_duration)} · reserve ${fmtNum(i.gain_available)}s`;
      // included_community=true — в сборку идеала вошли community-сегменты
      // Garage61 (значит, и в таблице ниже такие сегменты помечены бейджем).
      if (i.included_community) s += " · incl. Garage61";
      return s;
    });

    const idealGain = computed(() =>
      ideal.value ? `${fmtNum(ideal.value.gain_available, 2)}s` : "—"
    );

    // Консистентность — разброс времён чистых кругов сессии относительно среднего.
    const consistency = computed(() => {
      const times = laps.value.filter((l) => l.is_clean && l.duration_s).map((l) => l.duration_s);
      if (times.length < 2) return "—";
      const mean = times.reduce((a, b) => a + b, 0) / times.length;
      const sd = Math.sqrt(times.reduce((a, b) => a + (b - mean) ** 2, 0) / times.length);
      return `${(100 * (1 - sd / mean)).toFixed(1)}%`;
    });

    // Speed в трейсе — м/с, макет подписан km/h.
    const speedKmh = computed(() =>
      trace.value && trace.value.channels.Speed
        ? trace.value.channels.Speed.map((v) => v * 3.6)
        : null
    );

    const refSpeedKmh = computed(() =>
      refTrace.value && refTrace.value.channels.Speed
        ? refTrace.value.channels.Speed.map((v) => v * 3.6)
        : null
    );

    const topSpeed = computed(() =>
      speedKmh.value ? Math.round(Math.max(...speedKmh.value)) : "—"
    );

    /** Ломаная по массиву значений в координатах viewBox графика. */
    function polyline(values, width, height, pad, lo, hi) {
      const span = hi - lo || 1;
      const x = (i) => (i / (values.length - 1)) * width;
      const y = (v) => height - pad - ((v - lo) / span) * (height - pad * 2);
      return values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(" ");
    }

    /** Общая шкала для своей скорости и эталонной, чтобы кривые были сравнимы. */
    const speedScale = computed(() => {
      if (!speedKmh.value) return null;
      const all = refSpeedKmh.value ? speedKmh.value.concat(refSpeedKmh.value) : speedKmh.value;
      return { lo: Math.min(...all), hi: Math.max(...all) };
    });

    const speedPath = computed(() =>
      speedKmh.value && speedScale.value
        ? polyline(speedKmh.value, 1000, 150, 18, speedScale.value.lo, speedScale.value.hi)
        : ""
    );

    const speedRefPath = computed(() =>
      refSpeedKmh.value && speedScale.value
        ? polyline(refSpeedKmh.value, 1000, 150, 18, speedScale.value.lo, speedScale.value.hi)
        : ""
    );

    /** Заливка от нуля: Throttle и Brake приходят долями 0..1. */
    function areaPath(values) {
      const n = values.length;
      const x = (i) => (i / (n - 1)) * 1000;
      const y = (v) => 110 - 8 - v * (110 - 16);
      const body = values.map((v, i) => `L${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(" ");
      return `M0 ${y(0).toFixed(1)} ${body} L1000 ${y(0).toFixed(1)} Z`;
    }

    const throttlePath = computed(() =>
      trace.value && trace.value.channels.Throttle ? areaPath(trace.value.channels.Throttle) : ""
    );

    const brakePath = computed(() =>
      trace.value && trace.value.channels.Brake ? areaPath(trace.value.channels.Brake) : ""
    );

    const deltaLimit = computed(() =>
      comparison.value ? Math.max(0.1, ...comparison.value.delta.map(Math.abs)) : 0
    );

    const deltaPath = computed(() =>
      comparison.value
        ? polyline(comparison.value.delta, 1000, 110, 8, -deltaLimit.value, deltaLimit.value)
        : ""
    );

    const deltaScale = computed(() =>
      comparison.value ? `±${deltaLimit.value.toFixed(2)}s · above the line = slower` : ""
    );

    return {
      error,
      authStatus, showOfflineBanner,
      refKind, g61Status, communityAvailable, communityTitle, showCommunityBanner,
      sessions, sessionId, laps, lapId, idealScope,
      importing, importStatus, runImport,
      session, lap, findings, metrics, metricCount, trackMap,
      refLabel, losing, losingClass, lineToLine,
      turnRows, turnsPlaceholder, idealSegments, idealSummary, idealGain,
      consistency, topSpeed,
      speedPath, speedRefPath, throttlePath, brakePath, deltaPath, deltaScale,
      engineerOpen, aiStatus, setup, threadId, engineerText, toolActivity,
      engineerRunning, engineerError, askText, engineerBusy,
      toggleEngineer, runEngineer, askEngineer, renderedEngineerText,
      setupQuery, filteredSetup, groupedSetup,
      trackThreads, selectedThreadId, loadingThread, switchThread, threadLabel,
      fmtTime, fmtDelta, fmtNum,
    };
  },
}).mount("#app");
