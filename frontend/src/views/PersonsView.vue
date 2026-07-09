<script setup lang="ts">
import { onMounted, shallowRef, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import AppShell from '../components/layout/AppShell.vue'
import PersonRenameDialog from '../components/persons/PersonRenameDialog.vue'
import PersonThumbGrid from '../components/persons/PersonThumbGrid.vue'
import { usePersonsStore } from '../stores/persons'
import type { Person } from '../api/types'

const props = defineProps<{ libraryId: string }>()
const persons = usePersonsStore()
const route = useRoute()
const renamingPerson = shallowRef<Person | null>(null)

function load() {
  const id = Number(props.libraryId)
  if (!Number.isNaN(id)) {
    void persons.fetchPersons(id)
  }
}

function openRename(person: Person) {
  renamingPerson.value = person
}

function closeRename() {
  renamingPerson.value = null
}

onMounted(load)
watch(() => route.params.libraryId, load)
</script>

<template>
  <AppShell>
    <RouterLink to="/" class="back">← Back to Home</RouterLink>
    <h1>People</h1>
    <p class="hint">Library #{{ libraryId }} — select a person to view their photos.</p>
    <PersonThumbGrid
      :persons="persons.items"
      :loading="persons.loading"
      @rename="openRename"
    />
    <p v-if="persons.error" class="error">{{ persons.error }}</p>
    <PersonRenameDialog
      v-if="renamingPerson"
      :person="renamingPerson"
      :open="renamingPerson != null"
      @close="closeRename"
      @saved="closeRename"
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
.hint {
  color: var(--muted);
  margin-bottom: 1rem;
}
.error {
  color: #f07178;
}
</style>
