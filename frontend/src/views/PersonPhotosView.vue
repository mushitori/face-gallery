<script setup lang="ts">
import { computed, onMounted, shallowRef } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import AppShell from '../components/layout/AppShell.vue'
import PersonDeleteDialog from '../components/persons/PersonDeleteDialog.vue'
import PersonMergeDialog from '../components/persons/PersonMergeDialog.vue'
import PersonRenameDialog from '../components/persons/PersonRenameDialog.vue'
import PhotoVirtualGrid from '../components/photos/PhotoVirtualGrid.vue'
import { api } from '../api/client'
import type { Person } from '../api/types'
import { useLibraryStore } from '../stores/library'
import { usePersonsStore } from '../stores/persons'
import { personDisplayName } from '../utils/personDisplayName'

const props = defineProps<{ personId: string }>()
const router = useRouter()
const personsStore = usePersonsStore()
const libraryStore = useLibraryStore()
const person = shallowRef<Person | null>(null)
const libraryPersons = shallowRef<Person[]>([])
const rootPath = shallowRef<string | undefined>()
const photoTotal = shallowRef(0)
const renameOpen = shallowRef(false)
const deleteOpen = shallowRef(false)
const mergeOpen = shallowRef(false)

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
    const libRes = await api.listPersons(person.value.library_id)
    libraryPersons.value = libRes.items
    const libs = await api.listLibraries()
    rootPath.value = libs.find((l) => l.id === person.value!.library_id)?.root_path
  }
})

function onRenamed(updated: Person) {
  person.value = updated
  personsStore.patchPersonInItems(updated)
  renameOpen.value = false
}

async function onDeleted() {
  deleteOpen.value = false
  await libraryStore.fetchLibraries()
  if (peopleLink.value) {
    await router.push(peopleLink.value)
  } else {
    await router.push({ name: 'home' })
  }
}

async function onMerged(updated: Person) {
  mergeOpen.value = false
  await libraryStore.fetchLibraries()
  await router.push({ name: 'person-photos', params: { personId: String(updated.id) } })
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
        <div v-if="person" class="header-actions">
          <button
            type="button"
            class="icon-btn"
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
          <button
            type="button"
            class="icon-btn"
            aria-label="Merge person"
            @click="mergeOpen = true"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path
                d="M7 7h4v4H7V7zm6 0h4v4h-4V7zM9 15h6M12 11v8"
                stroke="currentColor"
                stroke-width="2"
                stroke-linecap="round"
                stroke-linejoin="round"
              />
            </svg>
          </button>
          <button
            type="button"
            class="icon-btn icon-btn--danger"
            aria-label="Delete person"
            @click="deleteOpen = true"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path
                d="M4 7h16M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2m2 0v12a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V7h12z"
                stroke="currentColor"
                stroke-width="2"
                stroke-linecap="round"
                stroke-linejoin="round"
              />
            </svg>
          </button>
        </div>
      </div>
      <p v-if="photoTotal > 0" class="subtitle">{{ photoTotal }} photos</p>
    </header>

    <PhotoVirtualGrid
      v-if="person && !Number.isNaN(Number(personId))"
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
    <PersonDeleteDialog
      v-if="person"
      :person="person"
      :open="deleteOpen"
      @close="deleteOpen = false"
      @deleted="onDeleted"
    />
    <PersonMergeDialog
      v-if="person"
      :source-person="person"
      :persons="libraryPersons"
      :open="mergeOpen"
      @close="mergeOpen = false"
      @merged="onMerged"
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
.header-actions {
  display: flex;
  gap: 0.4rem;
}
.page-header h1 {
  margin: 0;
  font-size: 1.75rem;
  font-weight: 700;
  letter-spacing: -0.02em;
}
.icon-btn {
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
.icon-btn:hover {
  border-color: var(--accent-teal);
  color: var(--accent-teal);
}
.icon-btn--danger:hover {
  border-color: #c94a4a;
  color: #f07178;
}
.subtitle {
  margin: 0.35rem 0 0;
  color: var(--muted);
  font-size: 0.95rem;
}
</style>
