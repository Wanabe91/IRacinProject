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
