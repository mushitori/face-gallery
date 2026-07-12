<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'

defineProps<{
  open: boolean
}>()

const emit = defineEmits<{
  close: []
  confirm: []
}>()

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    e.preventDefault()
    emit('close')
  }
}

onMounted(() => {
  window.addEventListener('keydown', onKeydown)
})

onUnmounted(() => {
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="overlay"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="force-rescan-title"
      aria-describedby="force-rescan-desc"
    >
      <button
        type="button"
        class="overlay__backdrop"
        aria-label="Close force rescan dialog"
        @click="emit('close')"
      />
      <div class="card glass-panel-strong">
        <h2 id="force-rescan-title" class="card__title">Force full rescan?</h2>
        <div id="force-rescan-desc" class="card__body">
          <p>
            This reprocesses <strong>every photo</strong> in the selected library,
            even ones that have not changed. It is much slower than
            &ldquo;Scan for new photos.&rdquo;
          </p>
          <ul>
            <li>
              <strong>Scan for new photos</strong> — only indexes new or changed
              files (same size and date are skipped).
            </li>
            <li>
              <strong>Force full rescan</strong> — re-embeds all images; use after
              a failed or partial scan, or when you need a clean rebuild.
            </li>
          </ul>
        </div>
        <div class="card__actions">
          <button type="button" class="btn" @click="emit('close')">Cancel</button>
          <button type="button" class="btn btn-warn" @click="emit('confirm')">
            Force full rescan
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.overlay {
  position: fixed;
  inset: 0;
  z-index: 9000;
  display: grid;
  place-items: center;
  padding: 1.5rem;
}

.overlay__backdrop {
  position: absolute;
  inset: 0;
  border: none;
  background: rgba(8, 10, 16, 0.82);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  cursor: default;
}

.card {
  position: relative;
  width: min(100%, 460px);
  padding: 1.5rem;
}

.card__title {
  margin: 0 0 0.75rem;
  font-size: 1.25rem;
  font-weight: 650;
}

.card__body {
  color: var(--text-soft);
  font-size: 0.95rem;
  line-height: 1.5;
}

.card__body p {
  margin: 0 0 0.85rem;
}

.card__body ul {
  margin: 0;
  padding-left: 1.15rem;
  display: flex;
  flex-direction: column;
  gap: 0.55rem;
}

.card__body li {
  padding-left: 0.15rem;
}

.card__actions {
  display: flex;
  justify-content: flex-end;
  gap: 0.6rem;
  margin-top: 1.25rem;
}

.btn-warn {
  background: rgba(251, 146, 60, 0.18);
  border-color: rgba(251, 146, 60, 0.55);
  color: #fdba74;
  font-weight: 600;
}

.btn-warn:hover:not(:disabled) {
  background: rgba(251, 146, 60, 0.28);
  border-color: #fb923c;
  color: #fed7aa;
}
</style>
