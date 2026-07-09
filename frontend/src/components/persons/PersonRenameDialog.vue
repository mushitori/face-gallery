<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, shallowRef, watch } from 'vue'
import type { Person } from '../../api/types'
import { usePersonsStore } from '../../stores/persons'
import { personDisplayName } from '../../utils/personDisplayName'

const props = defineProps<{
  person: Person
  open: boolean
}>()

const emit = defineEmits<{
  close: []
  saved: [person: Person]
}>()

const persons = usePersonsStore()
const draftName = shallowRef('')
const saving = shallowRef(false)
const error = shallowRef<string | null>(null)
const inputRef = shallowRef<HTMLInputElement | null>(null)

watch(
  () => props.open,
  async (isOpen) => {
    if (!isOpen) return
    draftName.value = props.person.display_name ?? ''
    error.value = null
    await nextTick()
    inputRef.value?.focus()
    inputRef.value?.select()
  },
)

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    e.preventDefault()
    emit('close')
  }
}

async function onSave() {
  if (saving.value) return
  saving.value = true
  error.value = null
  try {
    const updated = await persons.updateDisplayName(props.person.id, draftName.value)
    emit('saved', updated)
    emit('close')
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    saving.value = false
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
      class="rename-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="rename-dialog-title"
    >
      <button
        type="button"
        class="rename-overlay__backdrop"
        aria-label="Close rename dialog"
        @click="emit('close')"
      />
      <form class="rename-card glass-panel-strong" @submit.prevent="onSave">
        <h2 id="rename-dialog-title" class="rename-card__title">Rename person</h2>
        <p class="rename-card__hint">
          Current label: {{ personDisplayName(person) }}
        </p>
        <label class="rename-card__label" for="person-rename-input">Display name</label>
        <input
          id="person-rename-input"
          ref="inputRef"
          v-model="draftName"
          type="text"
          class="rename-card__input"
          autocomplete="off"
          placeholder="Leave empty to use default label"
          :disabled="saving"
        />
        <p v-if="error" class="rename-card__error">{{ error }}</p>
        <div class="rename-card__actions">
          <button
            type="button"
            class="btn btn-secondary"
            :disabled="saving"
            @click="emit('close')"
          >
            Cancel
          </button>
          <button type="submit" class="btn btn-primary" :disabled="saving">
            {{ saving ? 'Saving…' : 'Save' }}
          </button>
        </div>
      </form>
    </div>
  </Teleport>
</template>

<style scoped>
.rename-overlay {
  position: fixed;
  inset: 0;
  z-index: 9000;
  display: grid;
  place-items: center;
  padding: 1.5rem;
}

.rename-overlay__backdrop {
  position: absolute;
  inset: 0;
  border: none;
  background: rgba(8, 10, 16, 0.82);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  cursor: default;
}

.rename-card {
  position: relative;
  width: min(100%, 420px);
  padding: 1.5rem;
}

.rename-card__title {
  margin: 0 0 0.5rem;
  font-size: 1.25rem;
  font-weight: 650;
}

.rename-card__hint {
  margin: 0 0 1rem;
  color: var(--muted);
  font-size: 0.9rem;
}

.rename-card__label {
  display: block;
  margin-bottom: 0.4rem;
  font-size: 0.85rem;
  color: var(--text-soft);
}

.rename-card__input {
  width: 100%;
  box-sizing: border-box;
  padding: 0.6rem 0.75rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--text);
  font-size: 0.95rem;
}

.rename-card__input:focus {
  outline: none;
  border-color: var(--accent-teal);
}

.rename-card__error {
  margin: 0.75rem 0 0;
  color: #f07178;
  font-size: 0.9rem;
}

.rename-card__actions {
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

.btn-primary {
  background: var(--accent-teal);
  border-color: var(--accent-teal);
  color: #081018;
  font-weight: 600;
}
</style>
