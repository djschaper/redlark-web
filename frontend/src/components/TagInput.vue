<script setup lang="ts">
// Tag editor: chips for the song's tags and a box that suggests the library's existing tags,
// most used first, so the same tag gets reused instead of retyped a slightly different way.
import { computed, ref } from 'vue'
import { addTag, suggestTags } from '../lib/tags'
import type { TagCount } from '../lib/types'
import Icon from './Icon.vue'

const model = defineModel<string[]>({ required: true })
const props = defineProps<{ known: TagCount[] }>()

const text = ref('')
const open = ref(false)
const active = ref(-1)
const inputEl = ref<HTMLInputElement | null>(null)
const uid = `tag-input-${Math.random().toString(36).slice(2, 8)}`

const suggestions = computed(() => suggestTags(text.value, props.known, model.value))
const typedIsNew = computed(() => {
  const t = text.value.trim().toLocaleLowerCase()
  return !!t && !props.known.some((k) => k.name.toLocaleLowerCase() === t)
})

function add(raw: string) {
  model.value = addTag(model.value, raw, props.known)
  text.value = ''
  active.value = -1
  open.value = true
}

function remove(i: number) {
  model.value = model.value.filter((_, j) => j !== i)
  inputEl.value?.focus()
}

function move(step: number) {
  open.value = true
  const n = suggestions.value.length
  if (!n) return
  active.value = (active.value + step + n) % n
}

function onEnter() {
  const pick = suggestions.value[active.value]
  if (pick) add(pick.name)
  else if (text.value.trim()) add(text.value)
}

function onKey(e: KeyboardEvent) {
  if (e.isComposing) return
  if (e.key === 'ArrowDown') {
    e.preventDefault()
    move(1)
  } else if (e.key === 'ArrowUp') {
    e.preventDefault()
    move(-1)
  } else if (e.key === 'Enter') {
    e.preventDefault() // never submit the song form from here
    onEnter()
  } else if (e.key === ',' || e.key === ';') {
    e.preventDefault()
    if (text.value.trim()) add(text.value)
  } else if (e.key === 'Tab' && text.value.trim() && open.value) {
    e.preventDefault()
    onEnter()
  } else if (e.key === 'Backspace' && !text.value && model.value.length) {
    model.value = model.value.slice(0, -1)
  } else if (e.key === 'Escape') {
    open.value = false
  }
}

function onInput() {
  open.value = true
  active.value = -1
}

function onBlur() {
  // Whatever was typed but not added still counts, so leaving the box doesn't lose it.
  if (text.value.trim()) add(text.value)
  open.value = false
  active.value = -1
}
</script>

<template>
  <div class="tag-input" @click="inputEl?.focus()">
    <span v-for="(t, i) in model" :key="t" class="tag-chip editable">
      {{ t }}
      <button type="button" :aria-label="`Remove tag ${t}`" :title="`Remove ${t}`" @click.stop="remove(i)">
        <Icon name="xmark" />
      </button>
    </span>
    <input
      ref="inputEl"
      v-model="text"
      class="tag-text"
      :placeholder="model.length ? '' : 'Add tags, e.g. Christmas'"
      role="combobox"
      aria-autocomplete="list"
      :aria-expanded="open && (suggestions.length > 0 || typedIsNew)"
      :aria-controls="uid"
      :aria-activedescendant="active >= 0 ? `${uid}-${active}` : undefined"
      autocomplete="off"
      @focus="open = true"
      @input="onInput"
      @keydown="onKey"
      @blur="onBlur"
    />
    <ul v-if="open && (suggestions.length || typedIsNew)" :id="uid" class="tag-suggestions" role="listbox">
      <li
        v-for="(s, i) in suggestions"
        :id="`${uid}-${i}`"
        :key="s.name"
        role="option"
        :aria-selected="i === active"
        :class="{ active: i === active }"
        @mousedown.prevent="add(s.name)"
      >
        <span>{{ s.name }}</span><small>{{ s.count }}</small>
      </li>
      <li v-if="typedIsNew" class="new-tag" @mousedown.prevent="add(text)">
        Add new tag “{{ text.trim() }}”
      </li>
    </ul>
  </div>
</template>

<style>
/* Looks like .text-input, with the chips inside it. */
.tag-input {
  position: relative;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  min-height: var(--control-h);
  padding: 4px 8px;
  box-sizing: border-box;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius);
  background: var(--surface);
  cursor: text;
  transition: border-color 0.12s, box-shadow 0.12s;
}

.tag-input:focus-within {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--focus-ring);
}

.tag-input .tag-chip.editable {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 13px;
}

.tag-input .tag-chip button {
  display: inline-flex;
  padding: 0;
  border: 0;
  background: none;
  color: inherit;
  cursor: pointer;
  font-size: 10px;
  opacity: 0.75;
}

.tag-input .tag-chip button:hover {
  opacity: 1;
}

.tag-text {
  flex: 1;
  min-width: 120px;
  border: 0;
  outline: none;
  background: transparent;
  color: var(--text);
  font: inherit;
  font-size: 14px;
  padding: 2px;
}

.tag-text::placeholder {
  color: var(--text-2);
}

.tag-suggestions {
  position: absolute;
  z-index: 20;
  top: calc(100% + 4px);
  left: 0;
  right: 0;
  margin: 0;
  padding: 4px;
  list-style: none;
  max-height: 260px;
  overflow: auto;
  background: var(--surface);
  color: var(--text);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  box-shadow: var(--shadow-pop);
}

.tag-suggestions li {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 10px;
  border-radius: calc(var(--radius) - 2px);
  font-size: 14px;
  cursor: pointer;
}

.tag-suggestions li.active,
.tag-suggestions li:hover {
  background: var(--accent-soft);
  color: var(--accent-text);
}

.tag-suggestions small {
  color: var(--text-2);
}

.tag-suggestions .new-tag {
  color: var(--text-2);
}
</style>
