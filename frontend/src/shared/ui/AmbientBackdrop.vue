<template>
  <!--
    Фон обеих «витринных» страниц. Два варианта, потому что значения разные:
    panel (вход) — резкое видео внутри панели и две дрейфующие заливки;
    stage (главная) — размытое видео во всю сцену, три росчерка, виньетка и
    подсветка пола.

    Видео идёт ПОСЛЕ заливок: в одном stacking context непрозрачные градиенты
    нарисовались бы поверх него и перекрыли целиком. muted+playsinline
    обязательны для автозапуска.

    Росчерки (.sweep-1/2/3) у вариантов несут разные значения (top/ширина/
    длительность — см. web/login.html:89-90 и web/main.html:93-95), поэтому
    класс варианта (.is-panel/.is-stage) висит на обёрточном .scene и разводит
    правила через префикс — один общий селектор .sweep-1 не может одновременно
    хранить оба набора чисел.
  -->
  <template v-if="variant === 'panel'">
    <div class="scene is-panel">
      <video class="bg-video" autoplay muted loop playsinline
             :src="'/track_loop.webm'" aria-hidden="true"></video>
      <div class="bg-wash" aria-hidden="true"></div>
      <div class="sweeps" aria-hidden="true">
        <div class="sweep sweep-1"></div>
        <div class="sweep sweep-2"></div>
      </div>
    </div>
  </template>

  <template v-else>
    <div class="scene is-stage">
      <div class="backdrop" aria-hidden="true">
        <div class="backdrop-base"></div>
        <div class="backdrop-sheen"></div>
      </div>
      <video class="track-video" autoplay muted loop playsinline
             :src="'/track_loop.webm'" aria-hidden="true"></video>
      <div class="sweeps" aria-hidden="true">
        <div class="sweep sweep-1"></div>
        <div class="sweep sweep-2"></div>
        <div class="sweep sweep-3"></div>
      </div>
      <div class="vignette" aria-hidden="true"></div>
      <div class="floor" aria-hidden="true"></div>
    </div>
  </template>
</template>

<script setup lang="ts">
defineProps<{ variant: 'panel' | 'stage' }>()
</script>

<style scoped>
/* Обёртка занимает то же место, что раньше занимали прямые дети контейнера
   страницы (.panel/.stage) — сама она не позиционируется относительно чего
   бы то ни было своего, просто задаёт общую area для .sweep-1/2/3 из is-panel
   /is-stage и для абсолютных детей внутри. */
.scene {
  position: absolute;
  inset: 0;
}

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

/* -- Световые росчерки — общая механика, но числа у вариантов разные ----- */

.sweeps { overflow: hidden; }
.is-stage .sweeps { pointer-events: none; }

.sweep { position: absolute; left: 0; }

/* panel: web/login.html:83-90 — длительность базовой прокрутки 8s */
.is-panel .sweep { animation: sweep 8s linear infinite; }
.is-panel .sweep-1 { top: 30%; width: 28%; height: 4px; background: linear-gradient(90deg, transparent, #999, transparent); filter: blur(3px); }
.is-panel .sweep-2 { top: 70%; width: 34%; height: 5px; background: linear-gradient(90deg, transparent, #bbb, transparent); filter: blur(4px); animation-duration: 11s; animation-delay: 3s; }

/* stage: web/main.html:86-95 — базовая прокрутка 7s и общий blur(3px) */
.is-stage .sweep { animation: sweep 7s linear infinite; filter: blur(3px); }
.is-stage .sweep-1 { top: 22%; width: 30%; height: 4px; background: linear-gradient(90deg, transparent, #999, transparent); }
.is-stage .sweep-2 { top: 58%; width: 24%; height: 3px; background: linear-gradient(90deg, transparent, #888, transparent); animation-duration: 9s; animation-delay: 2.5s; }
.is-stage .sweep-3 { top: 78%; width: 36%; height: 5px; background: linear-gradient(90deg, transparent, #bbb, transparent); filter: blur(4px); animation-duration: 11s; animation-delay: 4s; }

/* Видео не подчиняется CSS-анимациям — гасим отдельно, иначе просившим
   меньше движения станет только хуже.

   .sweep отключается через .is-panel .sweep/.is-stage .sweep, а не голым
   .sweep: у безусловных правил .is-panel .sweep/.is-stage .sweep (строки
   149, 154) специфичность (0,2,0), медиа-запрос её не поднимает, и голое
   .sweep { animation: none } с (0,1,0) проиграло бы им независимо от
   порядка в файле — росчерки продолжили бы ехать при reduce. */
@media (prefers-reduced-motion: reduce) {
  .bg-wash,
  .backdrop-base,
  .backdrop-sheen,
  .is-panel .sweep,
  .is-stage .sweep { animation: none; }
  .sweep { opacity: .25; }
  .bg-video,
  .track-video { display: none; }
}
</style>
