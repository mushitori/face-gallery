import type { Person } from '../api/types'

export function personDisplayName(person: Person): string {
  const trimmed = person.display_name?.trim()
  return trimmed || `Person ${person.id}`
}

export function normalizeDisplayNameInput(value: string): string | null {
  const trimmed = value.trim()
  return trimmed || null
}
