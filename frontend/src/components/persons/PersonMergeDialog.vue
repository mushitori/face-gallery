<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, shallowRef, useTemplateRef, watch } from 'vue'
import type { Person } from '../../api/types'
import { api } from '../../api/client'
import { usePersonsStore } from '../../stores/persons'
import { personDisplayName } from '../../utils/personDisplayName'

const props = defineProps<{
  sourcePerson: Person
  persons: Person[]
  open: boolean
}>()

const emit = defineEmits<{
  close: []
  merged: [person: Person]
}>()

const persons = usePersonsStore()
const targetId = shallowRef<number | null>(null)
const searchQuery = shallowRef('')
const merging = shallowRef(false)
const error = shallowRef<string | null>(null)
const searchRef = useTemplateRef<HTMLInputElement>('search')

const candidates = computed(() =>
  props.persons.filter((p) => p.id !== props.sourcePerson.id),
)

const filteredCandidates = computed(() => {
  const q = searchQuery.value.trim().toLowerCase()
  if (!q) return candidates.value
  return candidates.value.filter((p) => {
    const label = personDisplayName(p).toLowerCase()
    const name = p.display_name?.trim().toLowerCase() ?? ''
    const idText = String(p.id)
    return label.includes(q) || name.includes(q) || idText.includes(q)
  })
})

const selectedTarget = computed(() =>
  filteredCandidates.value.find((p) => p.id === targetId.value)
    ?? candidates.value.find((p) => p.id === targetId.value)
    ?? null,
)

function syncSelection() {
  if (targetId.value != null && filteredCandidates.value.some((p) => p.id === targetId.value)) {
    return
  }
  targetId.value = filteredCandidates.value[0]?.id ?? null
}

watch(
  () => props.open,
  async (isOpen) => {
    if (!isOpen) return
    searchQuery.value = ''
    error.value = null
    targetId.value = candidates.value[0]?.id ?? null
    await nextTick()
    searchRef.value?.focus()
  },
)

watch(filteredCandidates, () => {
  syncSelection()
})

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    e.preventDefault()
    emit('close')
  }
}

async function onConfirm() {
  if (merging.value || targetId.value == null) return
  merging.value = true
  error.value = null
  try {
    const updated = await persons.mergePersons(props.sourcePerson.id, targetId.value)
    emit('merged', updated)
    emit('close')
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    merging.value = false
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
      class="merge-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="merge-dialog-title"
    >
      <button
        type="button"
        class="merge-overlay__backdrop"
        aria-label="Close merge dialog"
        @click="emit('close')"
      />
      <div class="merge-card glass-panel-strong">
        <h2 id="merge-dialog-title" class="merge-card__title">Merge people</h2>
        <p class="merge-card__hint">
          Combine <strong>{{ personDisplayName(sourcePerson) }}</strong> (ID
          {{ sourcePerson.id }}) into another person. All faces and photos will move to the
          selected person.
        </p>

        <div v-if="!candidates.length" class="merge-card__empty">
          No other people in this library to merge with.
        </div>
        <template v-else>
          <label class="search-label" for="merge-person-search">Search by name or ID</label>
          <input
            id="merge-person-search"
            ref="search"
            v-model="searchQuery"
            type="search"
            class="search-input"
            placeholder="e.g. Mom or 42"
            autocomplete="off"
            :disabled="merging"
          />

          <p v-if="searchQuery.trim() && !filteredCandidates.length" class="merge-card__empty">
            No people match "{{ searchQuery.trim() }}".
          </p>
          <ul
            v-else
            class="candidate-list"
            role="listbox"
            aria-label="Merge target"
          >
            <li v-for="p in filteredCandidates" :key="p.id">
              <button
                type="button"
                class="candidate"
                :class="{ selected: targetId === p.id }"
                :aria-selected="targetId === p.id"
                @click="targetId = p.id"
              >
                <img
                  :src="api.personThumbUrl(p.id)"
                  :alt="personDisplayName(p)"
                  loading="lazy"
                />
                <div class="candidate__meta">
                  <span class="candidate__name">{{ personDisplayName(p) }}</span>
                  <span class="candidate__id">ID {{ p.id }}</span>
                </div>
                <span class="candidate__count">{{ p.photo_count }} photos</span>
              </button>
            </li>
          </ul>
        </template>

        <p v-if="selectedTarget" class="merge-card__summary">
          {{ personDisplayName(sourcePerson) }} will be merged into
          <strong>{{ personDisplayName(selectedTarget) }}</strong> (ID
          {{ selectedTarget.id }}).
        </p>
        <p v-if="error" class="merge-card__error">{{ error }}</p>

        <div class="merge-card__actions">
          <button
            type="button"
            class="btn btn-secondary"
            :disabled="merging"
            @click="emit('close')"
          >
            Cancel
          </button>
          <button
            type="button"
            class="btn btn-primary"
            :disabled="merging || targetId == null || !filteredCandidates.length"
            @click="onConfirm"
          >
            {{ merging ? 'Merging…' : 'Merge' }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.merge-overlay {
  position: fixed;
  inset: 0;
  z-index: 9000;
  display: grid;
  place-items: center;
  padding: 1.5rem;
}

.merge-overlay__backdrop {
  position: absolute;
  inset: 0;
  border: none;
  background: rgba(8, 10, 16, 0.82);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  cursor: default;
}

.merge-card {
  position: relative;
  display: flex;
  flex-direction: column;
  width: min(100%, 720px);
  min-height: min(78vh, 720px);
  max-height: min(90vh, 820px);
  padding: 1.75rem;
}

.merge-card__title {
  margin: 0 0 0.5rem;
  font-size: 1.35rem;
  font-weight: 650;
}

.merge-card__hint {
  margin: 0 0 1.25rem;
  color: var(--muted);
  font-size: 0.95rem;
  line-height: 1.5;
}

.search-label {
  display: block;
  margin-bottom: 0.45rem;
  font-size: 0.85rem;
  color: var(--text-soft);
}

.search-input {
  width: 100%;
  box-sizing: border-box;
  margin-bottom: 1rem;
  padding: 0.65rem 0.8rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--text);
  font-size: 0.95rem;
}

.search-input:focus {
  outline: none;
  border-color: var(--accent-teal);
}

.merge-card__empty {
  color: var(--muted);
  padding: 1rem 0;
}

.candidate-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 0.55rem;
  flex: 1;
  min-height: 320px;
  max-height: none;
  overflow: auto;
}

.candidate {
  width: 100%;
  display: grid;
  grid-template-columns: 56px 1fr auto;
  align-items: center;
  gap: 0.85rem;
  padding: 0.65rem 0.8rem;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--bg);
  color: inherit;
  cursor: pointer;
  text-align: left;
}

.candidate.selected {
  border-color: var(--accent-teal);
  background: rgba(34, 211, 238, 0.08);
}

.candidate img {
  width: 56px;
  height: 56px;
  border-radius: 8px;
  object-fit: cover;
}

.candidate__meta {
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
  min-width: 0;
}

.candidate__name {
  font-weight: 600;
  font-size: 1rem;
}

.candidate__id {
  color: var(--muted);
  font-size: 0.8rem;
}

.candidate__count {
  color: var(--muted);
  font-size: 0.85rem;
  white-space: nowrap;
}

.merge-card__summary {
  margin: 1rem 0 0;
  font-size: 0.95rem;
  color: var(--text-soft);
}

.merge-card__error {
  margin: 0.75rem 0 0;
  color: #f07178;
  font-size: 0.9rem;
}

.merge-card__actions {
  display: flex;
  justify-content: flex-end;
  gap: 0.6rem;
  margin-top: 1.25rem;
  padding-top: 0.25rem;
}

.btn {
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 0.55rem 1.1rem;
  font-size: 0.95rem;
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
