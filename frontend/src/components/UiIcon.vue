<script setup lang="ts">
import {
  Activity, ArrowLeft, Calendar, ChartColumn, Check, ChevronRight, Clock, Download, Ellipsis, Factory,
  FileText, Info, LayoutDashboard, List, NotebookText, Package, Play,
  SlidersHorizontal, Sparkles, Wrench,
} from '@lucide/vue'

const icons = {
  mark: Factory,
  shift: LayoutDashboard,
  back: ArrowLeft,
  report: ChartColumn,
  live: Activity,
  import: Download,
  arrow: ChevronRight,
  spark: Sparkles,
  check: Check,
  info: Info,
  calendar: Calendar,
  clock: Clock,
  note: FileText,
  timeline: List,
  journal: NotebookText,
  product: Package,
  wrench: Wrench,
  sliders: SlidersHorizontal,
  more: Ellipsis,
  play: Play,
}

defineProps<{ name: keyof typeof icons }>()
</script>

<template>
  <component :is="icons[name]" class="icon" :stroke-width="1.75" aria-hidden="true" focusable="false" />
</template>
