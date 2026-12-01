<script setup lang="ts">
defineProps<{ page: 'overview' | 'live' | 'report' }>()
</script>

<template>
  <div class="dashboard-loading loading-hint" role="status">
    <span class="sr-only">{{ page === 'report' ? 'Загружаем отчёт' : 'Загружаем данные смены' }}</span>
    <div v-if="page === 'report'" class="report-story" aria-hidden="true">
      <section v-for="label in ['Простой по сменам', 'Доля брака']" :key="label" class="surface">
        <h2>{{ label }}</h2><i class="skeleton-bar reading"></i><i class="skeleton-bar plot"></i>
      </section>
    </div>
    <div class="loading-metrics" aria-hidden="true">
      <section v-for="label in ['Эффективность оборудования', 'Выполнение плана', page === 'report' ? 'Выпуск за период' : 'Выпуск за смену']" :key="label" class="surface demo-loading">
        <h2>{{ label }}</h2><i class="skeleton-bar reading"></i><i class="skeleton-bar line"></i>
      </section>
    </div>
    <section class="surface loading-timeline demo-loading" aria-hidden="true">
      <h2>{{ page === 'report' ? 'Смены' : 'Хронология смены' }}</h2>
      <i class="skeleton-bar timeline"></i>
      <template v-if="page === 'report'"><i v-for="n in 3" :key="n" class="skeleton-bar line"></i></template>
    </section>
    <div v-if="page === 'overview'" class="review-layout" aria-hidden="true">
      <section v-for="label in ['Журнал остановок', 'Разбор остановки']" :key="label" class="surface">
        <h2>{{ label }}</h2><i v-for="n in 3" :key="n" class="skeleton-bar line"></i>
      </section>
    </div>
  </div>
</template>

<style scoped>
.dashboard-loading { display: grid; gap: var(--panel-gap); container: skeleton / inline-size; }
.dashboard-loading section { min-width: 0; padding: var(--panel-pad-y) var(--panel-pad-x); }
.loading-metrics, .report-story, .review-layout { display: grid; gap: var(--panel-gap); }
.loading-metrics { grid-template-columns: 1.44fr 1.05fr 1fr; }
.loading-metrics section { min-height: 12.5rem; }
.report-story { grid-template-columns: 1.85fr 1fr; }
.review-layout { grid-template-columns: 1fr 1.44fr; }
.loading-timeline { min-height: 8rem; }
.plot { height: 8rem; margin-block: 2rem; }
.reading { width: 38%; height: 2.15rem; margin: 18px 0; }
.line { width: 70%; height: 9px; margin-block: 16px; }
.timeline { height: var(--timeline-height); margin-top: 14px; }
@container skeleton (425px < width <= 840px) {
  .loading-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .loading-metrics section:last-child { grid-column: 1 / -1; min-height: 6rem; }
}
@container skeleton (425px < width <= 660px) {
  .loading-metrics section:first-child { grid-column: 1 / -1; }
  .loading-metrics section:last-child { grid-column: auto; }
}
@container skeleton (width <= 760px) {
  .report-story, .review-layout { grid-template-columns: 1fr; }
}
@container skeleton (width <= 425px) {
  .loading-metrics { grid-template-columns: 1fr; }
  .loading-metrics section { min-height: 9rem; }
}
</style>
