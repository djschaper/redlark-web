<script setup lang="ts">
import LibrarySelect from '../components/LibrarySelect.vue'
import UsageReport from '../components/UsageReport.vue'
import { useAppStore } from '../stores/app'

const app = useAppStore()
</script>

<template>
  <div class="form-page">
    <div class="panel reports-page">
      <h2>Reports</h2>
      <LibrarySelect v-if="app.libraries.length > 1" class="page-library" />
      <p v-else class="muted">For {{ app.library?.name || 'this library' }}.</p>
      <UsageReport />
    </div>
  </div>
</template>

<style>
.reports-page > .muted + section > h3,
.reports-page > .page-library + section > h3 {
  margin-top: 12px;
  padding-top: 0;
  border-top: 0;
}

.page-library {
  margin-bottom: 4px;
}
</style>
