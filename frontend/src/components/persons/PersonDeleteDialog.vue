<script setup lang="ts">
import { onMounted, onUnmounted, shallowRef } from 'vue'
import type { Person } from '../../api/types'
import { usePersonsStore } from '../../stores/persons'
import { personDisplayName } from '../../utils/personDisplayName'

const props = defineProps<{
  person: Person
  open: boolean
}>()

const emit = defineEmits<{
  close: []
  deleted: [personId: number]
}>()

const persons = usePersonsStore()
const deleting = shallowRef(false)
const error = shallowRef<string | null>(null)

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    e.preventDefault()
    emit('close')
  }
}

async function onConfirm() {
  if (deleting.value) return
  deleting.value = true
  error.value = null
  try {
    await persons.deletePerson(props.person.id)
    emit('deleted', props.person.id)
    emit('close')
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    deleting.value = false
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
      class="delete-overlay"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="delete-dialog-title"
      aria-describedby="delete-dialog-desc"
    >
      <button
        type="button"
        class="delete-overlay__backdrop"
        aria-label="Close delete dialog"
        @click="emit('close')"
      />
      <div class="delete-card glass-panel-strong">
        <h2 id="delete-dialog-title" class="delete-card__title">Delete person?</h2>
        <p id="delete-dialog-desc" class="delete-card__message">
          Remove <strong>{{ personDisplayName(person) }}</strong> from this library?
          Their faces will be unassigned and may be regrouped on the next scan.
        </p>
        <p v-if="error" class="delete-card__error">{{ error }}</p>
        <div class="delete-card__actions">
          <button
            type="button"
            class="btn btn-secondary"
            :disabled="deleting"
            @click="emit('close')"
          >
            Cancel
          </button>
          <button
            type="button"
            class="btn btn-danger"
            :disabled="deleting"
            @click="onConfirm"
          >
            {{ deleting ? 'Deleting…' : 'Delete' }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.delete-overlay {
  position: fixed;
  inset: 0;
  z-index: 9000;
  display: grid;
  place-items: center;
  padding: 1.5rem;
}

.delete-overlay__backdrop {
  position: absolute;
  inset: 0;
  border: none;
  background: rgba(8, 10, 16, 0.82);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  cursor: default;
}

.delete-card {
  position: relative;
  width: min(100%, 420px);
  padding: 1.5rem;
}

.delete-card__title {
  margin: 0 0 0.75rem;
  font-size: 1.25rem;
  font-weight: 650;
}

.delete-card__message {
  margin: 0;
  color: var(--text-soft);
  font-size: 0.95rem;
  line-height: 1.5;
}

.delete-card__error {
  margin: 0.75rem 0 0;
  color: #f07178;
  font-size: 0.9rem;
}

.delete-card__actions {
  display: flex;
  justify-content: flex-end;
  gap: 0.6rem;
  margin-top: 1.25rem;
}

.btn {
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 0.5rem 1rem;
  font-size: 0.9rem;
  cursor: pointer;
}

.btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-secondary {
  background: transparent;
  color: var(--text);
}

.btn-danger {
  background: #c94a4a;
  border-color: #c94a4a;
  color: #fff;
  font-weight: 600;
}
</style>
