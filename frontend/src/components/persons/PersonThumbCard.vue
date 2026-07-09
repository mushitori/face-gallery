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
    <button
      type="button"
      class="edit-btn"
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
.edit-btn {
  position: absolute;
  top: 0.45rem;
  right: 0.45rem;
  width: 1.75rem;
  height: 1.75rem;
  display: grid;
  place-items: center;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: rgba(8, 10, 16, 0.75);
  color: var(--text);
  cursor: pointer;
  opacity: 0;
  transition: opacity 0.15s, border-color 0.15s;
}
.card-wrap:hover .edit-btn,
.edit-btn:focus-visible {
  opacity: 1;
}
.edit-btn:hover {
  border-color: var(--accent-teal);
  color: var(--accent-teal);
}
</style>
