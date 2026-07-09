<script setup lang="ts">
import { computed, onMounted, shallowRef } from 'vue'
import { RouterLink } from 'vue-router'
import AppShell from '../components/layout/AppShell.vue'
import PersonRenameDialog from '../components/persons/PersonRenameDialog.vue'
import PhotoVirtualGrid from '../components/photos/PhotoVirtualGrid.vue'
import { api } from '../api/client'
import type { Person } from '../api/types'
import { usePersonsStore } from '../stores/persons'
import { personDisplayName } from '../utils/personDisplayName'

const props = defineProps<{ personId: string }>()
const personsStore = usePersonsStore()
const person = shallowRef<Person | null>(null)
const rootPath = shallowRef<string | undefined>()
const photoTotal = shallowRef(0)
const renameOpen = shallowRef(false)

const peopleLink = computed(() =>
  person.value
    ? { name: 'persons' as const, params: { libraryId: String(person.value.library_id) } }
    : null,
)

const title = computed(() =>
  person.value ? personDisplayName(person.value) : `Person ${props.personId}`,
)

onMounted(async () => {
  const id = Number(props.personId)
  const res = await api.listPersons()
  person.value = res.items.find((p) => p.id === id) ?? null
  if (person.value) {
    const libs = await api.listLibraries()
    rootPath.value = libs.find((l) => l.id === person.value!.library_id)?.root_path
  }
})

function onRenamed(updated: Person) {
  person.value = updated
  personsStore.patchPersonInItems(updated)
  renameOpen.value = false
}
</script>

<template>
  <AppShell>
    <RouterLink v-if="peopleLink" :to="peopleLink" class="back">
      ← Back to People
    </RouterLink>
    <span v-else class="back muted">← Back to People</span>

    <header class="page-header">
      <div class="title-row">
        <h1>{{ title }}</h1>
        <button
          v-if="person"
          type="button"
          class="edit-btn"
          aria-label="Rename person"
          @click="renameOpen = true"
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path
              d="M4 20h4l10.5-10.5a2.1 2.1 0 0 0 0-3L17.5 4.5a2.1 2.1 0 0 0-3 0L4 15v5z"
              stroke="currentColor"
              stroke-width="2"
              stroke-linejoin="round"
            />
          </svg>
        </button>
      </div>
      <p v-if="photoTotal > 0" class="subtitle">{{ photoTotal }} photos</p>
    </header>

    <PhotoVirtualGrid
      v-if="!Number.isNaN(Number(personId))"
      :person-id="Number(personId)"
      :root-path="rootPath"
      @total-change="photoTotal = $event"
    />

    <PersonRenameDialog
      v-if="person"
      :person="person"
      :open="renameOpen"
      @close="renameOpen = false"
      @saved="onRenamed"
    />
  </AppShell>
</template>

<style scoped>
.back {
  display: inline-block;
  color: var(--accent-teal);
  text-decoration: none;
  font-size: 0.9rem;
  margin-bottom: 1rem;
}
.back:hover {
  color: var(--accent-cyan);
}
.back.muted {
  color: var(--muted);
  pointer-events: none;
}
.page-header {
  margin-bottom: 1.25rem;
}
.title-row {
  display: flex;
  align-items: center;
  gap: 0.6rem;
}
.page-header h1 {
  margin: 0;
  font-size: 1.75rem;
  font-weight: 700;
  letter-spacing: -0.02em;
}
.edit-btn {
  display: grid;
  place-items: center;
  width: 2rem;
  height: 2rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface);
  color: var(--text);
  cursor: pointer;
}
.edit-btn:hover {
  border-color: var(--accent-teal);
  color: var(--accent-teal);
}
.subtitle {
  margin: 0.35rem 0 0;
  color: var(--muted);
  font-size: 0.95rem;
}
</style>
