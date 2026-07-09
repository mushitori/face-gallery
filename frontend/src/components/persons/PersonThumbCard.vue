<script setup lang="ts">
import { RouterLink } from 'vue-router'
import type { Person } from '../../api/types'
import { api } from '../../api/client'
import { personDisplayName } from '../../utils/personDisplayName'

defineProps<{
  person: Person
}>()

const emit = defineEmits<{
  rename: [person: Person]
  delete: [person: Person]
  merge: [person: Person]
}>()
</script>

<template>
  <div class="card-wrap">
    <RouterLink
      :to="{ name: 'person-photos', params: { personId: person.id } }"
      class="card"
    >
      <img
        :src="api.personThumbUrl(person.id)"
        :alt="personDisplayName(person)"
        loading="lazy"
      />
      <div class="info">
        <span class="name">{{ personDisplayName(person) }}</span>
        <span class="count">{{ person.photo_count }} photos</span>
      </div>
    </RouterLink>
    <div class="actions">
      <button
        type="button"
        class="action-btn"
        aria-label="Rename person"
        @click="emit('rename', person)"
      >
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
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
        class="action-btn"
        aria-label="Merge person"
        @click="emit('merge', person)"
      >
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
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
        class="action-btn action-btn--danger"
        aria-label="Delete person"
        @click="emit('delete', person)"
      >
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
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
</template>

<style scoped>
.card-wrap {
  position: relative;
}

.card {
  display: flex;
  flex-direction: column;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  overflow: hidden;
  text-decoration: none;
  color: inherit;
  transition: border-color 0.15s;
}
.card:hover {
  border-color: var(--accent);
}
img {
  width: 100%;
  aspect-ratio: 1;
  object-fit: cover;
  background: var(--bg);
}
.info {
  padding: 0.5rem 0.65rem;
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
}
.name {
  font-size: 0.9rem;
  font-weight: 600;
}
.count {
  font-size: 0.8rem;
  color: var(--muted);
}
.actions {
  position: absolute;
  top: 0.45rem;
  right: 0.45rem;
  display: flex;
  gap: 0.35rem;
  opacity: 0;
  transition: opacity 0.15s;
}
.card-wrap:hover .actions,
.actions:focus-within {
  opacity: 1;
}
.action-btn {
  width: 1.75rem;
  height: 1.75rem;
  display: grid;
  place-items: center;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: rgba(8, 10, 16, 0.75);
  color: var(--text);
  cursor: pointer;
}
.action-btn:hover {
  border-color: var(--accent-teal);
  color: var(--accent-teal);
}
.action-btn--danger:hover {
  border-color: #c94a4a;
  color: #f07178;
}
</style>
