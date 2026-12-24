<script setup lang="ts">
// A song's tags as small chips. Clicking one searches the song list for that tag.
defineProps<{ tags: string[]; clickable?: boolean }>()
const emit = defineEmits<{ pick: [tag: string] }>()
</script>

<template>
  <ul v-if="tags.length" class="tag-chips">
    <li v-for="t in tags" :key="t">
      <button v-if="clickable" type="button" class="tag-chip" :title="`Show songs tagged ${t}`" @click.stop="emit('pick', t)">
        {{ t }}
      </button>
      <span v-else class="tag-chip">{{ t }}</span>
    </li>
  </ul>
</template>

<style>
/* Same look as the shared .chip: soft accent pill. */
.tag-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.tag-chip {
  display: inline-block;
  max-width: 100%;
  padding: 2px 8px;
  border: none;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent-text);
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.4;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

button.tag-chip {
  cursor: pointer;
}

button.tag-chip:hover {
  background: var(--accent);
  color: var(--on-accent);
}

button.tag-chip:focus-visible {
  outline: none;
  box-shadow: 0 0 0 3px var(--focus-ring);
}
</style>
