// @ts-check
// Бутстрап live.html. Вынесен из инлайн-<script>, чтобы Vue мог грузиться с
// `defer` параллельно с разбором HTML (см. login.js — там же обоснование).
//
// HTTP-обёртки живут в `web/app/api.js` (подключается до этого файла).
// SSE-стрим `/api/live/stream` остаётся здесь: он через `fetch + ReadableStream`,
// не через обёртки api.js.

/**
 * @typedef {import('/static/api-types').LiveFrame} LiveFrame
 * @typedef {import('/static/api-types').LiveStatusResponse} LiveStatusResponse
 */

const { createApp } = Vue;
const api = window.api;

const EVENT_LABELS = {
  lap_completed: 'Круг закрыт',
  fuel_marginal: 'Топливо',
  flag_change: 'Флаг',
  off_track: 'Вылет',
};
const PHASE_LABELS = {
  green: 'зелёный',
  yellow: 'жёлтый',
  red: 'красный',
  white: 'белый',
  checkered: 'клетчатый',
};

createApp({
  data() {
    return {
      connected: false, streaming: false, phase: '', error: '',
      // стратегия
      fuel: null, fuelPerLap: null, lapsOfFuel: null, lapsRemain: null,
      fuelToFinish: null, lastLap: null, paceDelta: null,
      // приборы — демотированы в полосу
      speed: 0, gear: 0, rpm: 0,
      lap: null, lapDistPct: 0, timeRemain: null,
      // окно последних времён круга для спарклайна — единственное состояние,
      // которого нет в кадре: сервер шлёт только последний круг
      lapTimes: [], sawPitRoad: false,
      // лента
      advice: [], adviceId: 0,
      // темп потока — честное доказательство, что кадры идут
      fps: 0, _ticks: 0,
    };
  },

  computed: {
    pillClass() {
      if (this.streaming) return 'ok';
      return this.connected ? 'neutral' : 'bad';
    },
    statusText() {
      if (this.streaming) return 'Приём';
      if (this.connected) return 'Сим на связи — жду кадры';
      return 'Сим не запущен — жду подключения';
    },
    phaseLabel() { return PHASE_LABELS[this.phase] || ''; },

    speedKmh() { return Math.round((this.speed || 0) * 3.6); },
    gearLabel() {
      if (this.gear === -1) return 'R';
      if (!this.gear) return 'N';
      return String(this.gear);
    },
    rpmLabel() { return this.rpm ? Math.round(this.rpm).toLocaleString('ru-RU') : '—'; },
    lapPctLabel() { return `${Math.round((this.lapDistPct || 0) * 100)}%`; },
    timeRemainLabel() {
      if (this.timeRemain === null) return '—';
      const s = Math.max(0, Math.round(this.timeRemain));
      return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
    },
    // «Осталось» — кругами, когда сервер уже может их оценить (strategy.laps_remaining
    // берёт remain_s / mean_lap_time), иначе часами: до первого чистого круга
    // средний темп неизвестен, и показывается таймер сессии, а не оценка.
    remainLabel() {
      if (this.lapsRemain !== null) return `${Math.round(this.lapsRemain)} кр.`;
      return this.timeRemainLabel;
    },
    fuelTight() {
      return this.lapsOfFuel !== null && this.lapsRemain !== null
        && this.lapsOfFuel < this.lapsRemain + 1;
    },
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
    // Порог — тот же, что у fuelHeroClass (margin < 1 → warn): иначе
    // «Хватает до конца» спокойно стоит под тёплым геройским числом
    // и строка действия противоречит цвету над ней.
    pitCalm() {
      return this.lapsOfFuel !== null && this.lapsRemain !== null
        && !this.fuelTight;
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
    paceHeroValue() { return this.paceDelta === null ? '—' : this.signed(this.paceDelta, 3); },
    // best_lap_time — это LapBestLapTime, который iRacing уже обновил с учётом
    // только что закрытого круга. Личный рекорд поэтому даёт дельту РОВНО 0,
    // а не отрицательную: минуса в этом поле не бывает никогда. Ноль — это
    // «только что проехал быстрее всех», зелёный, а не тёплый «медленнее».
    paceHeroClass() {
      if (this.paceDelta === null) return 'dim';
      return this.paceDelta <= 0 ? 'ok' : 'warn';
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
    // Кадры идут ~20 раз/с, и v-for пересчитывался бы на каждый, даже когда
    // лента не меняется. Вынесенный computed кэшируется Vue и пересобирается
    // только когда сам advice меняется, а не на каждый тик speed/rpm/lapDistPct.
    adviceHistory() { return this.advice.slice(1); },
  },

  mounted() {
    this.checkStatus();
    this.stream();
    // Считаем кадры посекундно: пилот должен видеть, что поток живой, даже
    // когда машина стоит и все числа на экране законно не меняются.
    this._fpsTimer = setInterval(() => {
      this.fps = this._ticks;
      this._ticks = 0;
    }, 1000);
  },
  unmounted() { clearInterval(this._fpsTimer); },

  methods: {
    // Знак пишем явно и типографским минусом: «−2.3» и «+0.4» читаются
    // краем глаза, «-2.3»/«2.3» — нет.
    signed(v, d) {
      if (v === null || v === undefined) return '—';
      const s = Number(v).toFixed(d);
      return v > 0 ? `+${s}` : s.replace('-', '−');
    },
    litres(v) { return (v === null || v === undefined) ? '—' : `${Number(v).toFixed(2)} л`; },
    lapTime(v) {
      // iRacing шлёт -1 в LapLastLapTime как сигнал «валидного круга ещё нет»
      if (v === null || v === undefined || v <= 0) return '—';
      const m = Math.floor(v / 60);
      return m ? `${m}:${(v - m * 60).toFixed(3).padStart(6, '0')}` : v.toFixed(3);
    },
    eventLabel(name) { return EVENT_LABELS[name] || name; },

    async checkStatus() {
      try {
        const b = await api.getLiveStatus();
        this.connected = b.connected;
        this.phase = b.phase;
      } catch (e) { /* статус необязателен: поток поднимет связь сам */ }
    },

    /**
     * Одна нагрузка кадра SSE в состояние панели.
     * @param {LiveFrame} f
     */
    applyFrame(f) {
      if (f.type === 'telemetry') {
        this._ticks += 1;
        this.connected = true;
        this.fuel = f.fuel;
        this.fuelPerLap = f.fuel_per_lap ?? null;
        this.lapsOfFuel = f.laps_of_fuel ?? null;
        this.lapsRemain = f.laps_remain ?? null;
        this.fuelToFinish = f.fuel_to_finish ?? null;
        // Флаг выставляем ДО проверки нового времени круга: LapLastLapTime
        // приходит с задержкой, уже на СЛЕДУЮЩЕМ круге (см. laps.py:131), так
        // что пилот, который заехал в боксы, к моменту прихода значения может
        // уже снова быть на pit road — на выезде. Если бы флаг выставлялся
        // после, вы-круг проскочил бы мимо этой проверки.
        if (f.on_pit_road) this.sawPitRoad = true;
        // Новый круг — это НОВОЕ значение last_lap_time, а не новый кадр:
        // одно и то же время приходит десятки раз подряд весь следующий круг.
        // Новизну сверяем со СТАРЫМ this.lastLap (а не с хвостом lapTimes) —
        // пит-круг ниже намеренно не попадает в lapTimes, и если бы новизна
        // проверялась по lapTimes, то же самое значение опять показалось бы
        // «новым» на следующем кадре, когда sawPitRoad уже сброшен, и всё
        // равно просочилось бы в спарклайн на кадр позже.
        const lt = f.last_lap_time;
        const isNewLap = lt && lt > 0 && lt !== this.lastLap;
        this.lastLap = lt;
        if (isNewLap) {
          // В-круг (заезд в боксы) и вы-круг (выезд) не показывают темп на
          // трассе: ~124с в-лап насыщает нормализацию спарклайна и красит
          // все чистые круги вокруг него как "медленные" на восемь кругов
          // вперёд. Такие круги просто не попадают в окно.
          if (!this.sawPitRoad) {
            this.lapTimes = [...this.lapTimes, lt].slice(-8);
          }
          this.sawPitRoad = false;
        }
        this.paceDelta = f.pace_delta ?? null;

        this.speed = f.speed ?? 0;
        this.gear = f.gear ?? 0;
        this.rpm = f.rpm ?? 0;
        this.lap = f.lap ?? null;
        this.lapDistPct = f.lap_dist_pct ?? 0;
        this.timeRemain = f.session_time_remain ?? null;
      } else if (f.type === 'advice') {
        this.advice.unshift({
          id: ++this.adviceId,
          event: f.event,
          text: f.text,
          at: new Date().toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' }),
        });
        // Лента живёт всю сессию у экрана на второй монитор — без потолка
        // это неограниченно растущий массив, который час за часом дороже
        // копировать и перерисовывать.
        if (this.advice.length > 50) this.advice.length = 50;
      } else if (f.type === 'status') {
        this.connected = f.connected;
        if (f.phase === 'disconnected' || f.phase === 'finished') {
          this.streaming = false;
          this.fps = 0;
        } else {
          this.phase = f.phase;
        }
      }
    },

    async stream() {
      // Один разрыв не должен хоронить страницу: движок на сервере переживает
      // выход из сессии и поднимается снова, вкладка обязана вести себя так же.
      while (true) {
        try {
          const r = await fetch('/api/live/stream');
          if (!r.ok) throw new Error(`поток недоступен (${r.status})`);
          this.error = '';
          this.streaming = true;
          const reader = r.body.getReader();
          const decoder = new TextDecoder();
          let buffer = '';
          while (true) {
            const { value, done } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            let sep;
            while ((sep = buffer.indexOf('\n\n')) >= 0) {
              const chunk = buffer.slice(0, sep);
              buffer = buffer.slice(sep + 2);
              const line = chunk.split('\n').find((l) => l.startsWith('data:'));
              if (line) this.applyFrame(JSON.parse(line.slice(5).trim()));
            }
          }
        } catch (e) {
          this.error = `Поток телеметрии прервался: ${e.message}. Переподключаюсь.`;
        }
        this.streaming = false;
        this.fps = 0;
        await new Promise((res) => setTimeout(res, 2000));
        this.checkStatus();
      }
    },
  },
}).mount('#app');
