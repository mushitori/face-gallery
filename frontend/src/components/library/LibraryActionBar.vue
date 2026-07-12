<script setup lang="ts">
defineProps<{
  disabled: boolean
  scanBusy: boolean
  showViewScans: boolean
}>()

const emit = defineEmits<{
  scanNew: []
  forceRescan: []
  browsePeople: []
  viewScans: []
}>()
</script>

<template>
  <div class="bar">
    <button
      type="button"
      class="btn"
      :disabled="disabled || scanBusy"
      @click="emit('scanNew')"
    >
      Scan for new photos
    </button>
    <button type="button" class="btn" :disabled="disabled" @click="emit('browsePeople')">
      Browse people
    </button>
    <button
      type="button"
      class="btn btn-danger"
      :disabled="disabled || scanBusy"
      @click="emit('forceRescan')"
    >
      Force full rescan
    </button>
    <button
      v-if="showViewScans"
      type="button"
      class="btn"
      @click="emit('viewScans')"
    >
      View In Scan History
    </button>
  </div>
</template>

<style scoped>
.bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.85rem;
  padding: 1.15rem 1.35rem;
  margin-top: 0;
  border-top: 1px solid var(--glass-border);
  background: rgba(0, 0, 0, 0.15);
  border-radius: 0 0 18px 18px;
}

.btn-danger {
  border-color: rgba(240, 113, 120, 0.45);
  color: var(--danger);
}

.btn-danger:hover:not(:disabled) {
  border-color: rgba(240, 113, 120, 0.75);
  background: rgba(240, 113, 120, 0.14);
  color: #f8a0a5;
}
</style>
