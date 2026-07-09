import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type { Person } from '../api/types'
import { normalizeDisplayNameInput } from '../utils/personDisplayName'

export const usePersonsStore = defineStore('persons', () => {
  const items = ref<Person[]>([])
  const loading = ref(false)
  const error = ref<string | null>(null)

  async function fetchPersons(libraryId?: number) {
    loading.value = true
    error.value = null
    try {
      const res = await api.listPersons(libraryId)
      items.value = res.items
    } catch (e) {
      error.value = e instanceof Error ? e.message : String(e)
    } finally {
      loading.value = false
    }
  }

  function patchPersonInItems(updated: Person) {
    const idx = items.value.findIndex((p) => p.id === updated.id)
    if (idx !== -1) {
      items.value[idx] = updated
    }
  }

  async function updateDisplayName(personId: number, displayName: string) {
    error.value = null
    const normalized = normalizeDisplayNameInput(displayName)
    const updated = await api.updatePerson(personId, { display_name: normalized })
    patchPersonInItems(updated)
    return updated
  }

  async function deletePerson(personId: number) {
    error.value = null
    await api.deletePerson(personId)
    items.value = items.value.filter((p) => p.id !== personId)
  }

  async function mergePersons(sourcePersonId: number, targetPersonId: number) {
    error.value = null
    const updated = await api.mergePersons({
      source_person_id: sourcePersonId,
      target_person_id: targetPersonId,
    })
    items.value = items.value
      .filter((p) => p.id !== sourcePersonId)
      .map((p) => (p.id === targetPersonId ? updated : p))
    return updated
  }

  return {
    items,
    loading,
    error,
    fetchPersons,
    updateDisplayName,
    deletePerson,
    mergePersons,
    patchPersonInItems,
  }
})
