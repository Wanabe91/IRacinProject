// @ts-check
// Бутстрап profile.html. Вынесен из инлайн-<script>, чтобы Vue мог грузиться с
// `defer` параллельно с разбором HTML (см. login.js — там же обоснование).
//
// HTTP-обёртки живут в `web/app/api.js` (подключается до этого файла), открывают
// `window.api`. Локальный `get()` удалён — используется типизированный слой.

/**
 * @typedef {import('/static/api-types').ProfileResponse} ProfileResponse
 */

const { createApp, ref, reactive, computed, onMounted } = Vue;
const api = window.api;

createApp({
  setup() {
    const loaded = ref(false);
    const error = ref("");
    const driver = reactive({ name: "", custid: 0, irating: 0, license: "" });
    const favorites = reactive({ track: null, car: null });
    const skills = ref([]);
    const bestLaps = ref([]);
    const career = ref(null);

    const initials = computed(() => {
      const parts = (driver.name || "").replace(/["':]/g, " ").split(/\s+/).filter(Boolean);
      if (!parts.length) return "—";
      return (parts[0][0] + (parts[1] ? parts[1][0] : "")).toUpperCase();
    });
    const subtitle = computed(() => driver.custid ? "Cust ID " + driver.custid : "iRacing driver");
    const iratingText = computed(() => {
      const v = driver.irating;
      if (!v) return "—";
      return v >= 1000 ? (v / 1000).toFixed(2) + "k" : String(v);
    });
    const trackTag = computed(() =>
      (favorites.track?.name || "TRK").replace(/[^A-Za-z]/g, "").slice(0, 3).toUpperCase() || "TRK");

    // Радар: та же геометрия, что в макете, но на N осей.
    const radar = computed(() => {
      const data = skills.value;
      const n = data.length, size = 220, cx = size / 2, cy = size / 2, rmax = 82;
      const ang = i => -Math.PI / 2 + i * (Math.PI * 2 / n);
      const pt = (i, r) => ({ x: cx + Math.cos(ang(i)) * r, y: cy + Math.sin(ang(i)) * r });
      const ringPoints = f => data.map((_, i) => { const p = pt(i, rmax * f); return p.x + "," + p.y; }).join(" ");
      const dataPts = data.map((s, i) => pt(i, rmax * s.value / 100));
      return {
        viewBox: "-30 -14 " + (size + 60) + " " + (size + 28),
        rings: [0.25, 0.5, 0.75, 1].map(ringPoints),
        spokes: data.map((_, i) => { const p = pt(i, rmax); return { x1: cx, y1: cy, x2: p.x, y2: p.y }; }),
        data: dataPts.map(p => p.x + "," + p.y).join(" "),
        dots: dataPts,
        labels: data.map((s, i) => { const p = pt(i, rmax + 20); return { x: p.x, y: p.y, text: s.name }; }),
      };
    });

    // Спарклайн iRating: точки нормированы в 0..300 x 0..80 (viewBox svg), без внешних либ.
    const iratingTrend = computed(() => {
      const data = career.value && career.value.irating_trend && career.value.irating_trend.data;
      if (!data || !data.length) return "";
      const xs = data.map((_, i) => i / (data.length - 1 || 1));
      const vals = data.map(d => d.value);
      const lo = Math.min(...vals), hi = Math.max(...vals) || 1;
      return data.map((d, i) =>
        `${(xs[i] * 300).toFixed(1)},${(80 - (d.value - lo) / (hi - lo || 1) * 76).toFixed(1)}`
      ).join(" ");
    });

    onMounted(async () => {
      try {
        const data = await api.getProfile();
        Object.assign(driver, data.driver);
        favorites.track = data.favorites.track;
        favorites.car = data.favorites.car;
        skills.value = data.skills;
        bestLaps.value = data.best_laps;
        career.value = data.career || null;
        loaded.value = true;
      } catch (err) {
        error.value = "Could not load profile: " + err.message;
      }
    });

    return { loaded, error, driver, favorites, skills, bestLaps, career,
             initials, subtitle, iratingText, trackTag, radar, iratingTrend };
  },
}).mount("#app");
