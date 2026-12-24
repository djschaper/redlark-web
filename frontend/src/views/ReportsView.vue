<script setup lang="ts">
import UsageReport from '../components/UsageReport.vue'
import { useAppStore } from '../stores/app'

const app = useAppStore()
</script>

<template>
  <div class="form-page">
    <div class="panel reports-page">
      <h2>Reports</h2>
      <p class="muted">For {{ app.library?.name || 'this library' }}.</p>
      <UsageReport />
    </div>
  </div>
</template>

<style>
.reports-page > .muted + section > h3 {
  margin-top: 12px;
  padding-top: 0;
  border-top: 0;
}
</style>
