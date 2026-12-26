<script setup lang="ts">
// Inline Font Awesome Free SVGs (CC BY 4.0) — no webfont, so exported HTML stays small.
import print from '@fortawesome/fontawesome-free/svgs/solid/print.svg?raw'
import chevronDown from '@fortawesome/fontawesome-free/svgs/solid/chevron-down.svg?raw'
import filePdf from '@fortawesome/fontawesome-free/svgs/solid/file-pdf.svg?raw'
import fileExport from '@fortawesome/fontawesome-free/svgs/solid/file-export.svg?raw'
import moonRegular from '@fortawesome/fontawesome-free/svgs/regular/moon.svg?raw'
import moonSolid from '@fortawesome/fontawesome-free/svgs/solid/moon.svg?raw'
import youtube from '@fortawesome/fontawesome-free/svgs/brands/youtube.svg?raw'
import save from '@fortawesome/fontawesome-free/svgs/solid/floppy-disk.svg?raw'
import folderOpen from '@fortawesome/fontawesome-free/svgs/solid/folder-open.svg?raw'
import fileMedical from '@fortawesome/fontawesome-free/svgs/solid/file-medical.svg?raw'
import copy from '@fortawesome/fontawesome-free/svgs/solid/copy.svg?raw'
import arrowLeft from '@fortawesome/fontawesome-free/svgs/solid/arrow-left.svg?raw'
import circle from '@fortawesome/fontawesome-free/svgs/solid/circle.svg?raw'
import circleMinus from '@fortawesome/fontawesome-free/svgs/solid/circle-minus.svg?raw'
import circleUser from '@fortawesome/fontawesome-free/svgs/solid/circle-user.svg?raw'
import gear from '@fortawesome/fontawesome-free/svgs/solid/gear.svg?raw'
import logout from '@fortawesome/fontawesome-free/svgs/solid/right-from-bracket.svg?raw'
import search from '@fortawesome/fontawesome-free/svgs/solid/magnifying-glass.svg?raw'
import sliders from '@fortawesome/fontawesome-free/svgs/solid/sliders.svg?raw'
import plus from '@fortawesome/fontawesome-free/svgs/solid/plus.svg?raw'
import pen from '@fortawesome/fontawesome-free/svgs/solid/pen.svg?raw'
import music from '@fortawesome/fontawesome-free/svgs/solid/music.svg?raw'
import alignLeft from '@fortawesome/fontawesome-free/svgs/solid/align-left.svg?raw'
import grip from '@fortawesome/fontawesome-free/svgs/solid/grip-vertical.svg?raw'
import download from '@fortawesome/fontawesome-free/svgs/solid/download.svg?raw'
import upload from '@fortawesome/fontawesome-free/svgs/solid/upload.svg?raw'
import list from '@fortawesome/fontawesome-free/svgs/solid/list.svg?raw'
import chartSimple from '@fortawesome/fontawesome-free/svgs/solid/chart-simple.svg?raw'
import xmark from '@fortawesome/fontawesome-free/svgs/solid/xmark.svg?raw'
import rotate from '@fortawesome/fontawesome-free/svgs/solid/rotate.svg?raw'
import bars from '@fortawesome/fontawesome-free/svgs/solid/bars.svg?raw'
import users from '@fortawesome/fontawesome-free/svgs/solid/users.svg?raw'
import trash from '@fortawesome/fontawesome-free/svgs/solid/trash.svg?raw'
import fileCode from '@fortawesome/fontawesome-free/svgs/solid/file-code.svg?raw'
import fileLines from '@fortawesome/fontawesome-free/svgs/solid/file-lines.svg?raw'
import expand from '@fortawesome/fontawesome-free/svgs/solid/expand.svg?raw'
import compress from '@fortawesome/fontawesome-free/svgs/solid/compress.svg?raw'
import chevronLeft from '@fortawesome/fontawesome-free/svgs/solid/chevron-left.svg?raw'
import chevronRight from '@fortawesome/fontawesome-free/svgs/solid/chevron-right.svg?raw'
import headphones from '@fortawesome/fontawesome-free/svgs/solid/headphones.svg?raw'
import paperclip from '@fortawesome/fontawesome-free/svgs/solid/paperclip.svg?raw'
import bookOpen from '@fortawesome/fontawesome-free/svgs/solid/book-open.svg?raw'
import fileAudio from '@fortawesome/fontawesome-free/svgs/solid/file-audio.svg?raw'
import arrowUp from '@fortawesome/fontawesome-free/svgs/solid/arrow-up.svg?raw'
import arrowDown from '@fortawesome/fontawesome-free/svgs/solid/arrow-down.svg?raw'
import tag from '@fortawesome/fontawesome-free/svgs/solid/tag.svg?raw'
import tags from '@fortawesome/fontawesome-free/svgs/solid/tags.svg?raw'
import cloudArrowDown from '@fortawesome/fontawesome-free/svgs/solid/cloud-arrow-down.svg?raw'
import mobileScreen from '@fortawesome/fontawesome-free/svgs/solid/mobile-screen.svg?raw'
import arrowUpFromBracket from '@fortawesome/fontawesome-free/svgs/solid/arrow-up-from-bracket.svg?raw'
import squarePlus from '@fortawesome/fontawesome-free/svgs/regular/square-plus.svg?raw'
import calendar from '@fortawesome/fontawesome-free/svgs/regular/calendar.svg?raw'
import { computed } from 'vue'

// Drawn for Redlark (Font Awesome Free has neither): a metronome for tempo, a capo clamped on a guitar neck.
const metronome =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">' +
  '<path fill="currentColor" fill-rule="evenodd" d="M184 32H328L440 480H72ZM210 84H302L372 404H140Z"/>' +
  '<path fill="currentColor" d="M243 365L359 65L385 75L269 375Z"/>' +
  '<circle fill="currentColor" cx="332" cy="174" r="34"/><circle fill="currentColor" cx="256" cy="370" r="26"/></svg>'
const capo =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><path fill="currentColor" d="' +
  'M168 16H200V496H168ZM312 16H344V496H312ZM200 88H312V108H200ZM200 330H312V350H200ZM200 430H312V450H200Z"/>' +
  '<rect fill="currentColor" x="88" y="168" width="304" height="80" rx="40"/>' +
  '<rect fill="currentColor" x="372" y="136" width="64" height="144" rx="24"/></svg>'

const ICONS = {
  chevronDown,
  print, filePdf, fileExport, moonRegular, moonSolid, youtube, save, folderOpen, fileMedical, copy, arrowLeft,
  circle, circleMinus, circleUser, gear, logout, search, sliders, plus, pen, music, alignLeft, grip, download, upload,
  list, chartSimple, xmark, rotate, bars, users, trash, fileCode, fileLines, expand, compress, chevronLeft, chevronRight,
  headphones, paperclip, bookOpen, fileAudio, arrowUp, arrowDown,
  tag, tags,
  cloudArrowDown, mobileScreen, arrowUpFromBracket, squarePlus, calendar,
  metronome, capo,
} as const

export type IconName = keyof typeof ICONS

const props = defineProps<{ name: IconName }>()
const svg = computed(() => ICONS[props.name].replace(/<!--.*?-->/s, ''))
</script>

<template>
  <span class="icon" aria-hidden="true" v-html="svg"></span>
</template>

<style>
.icon {
  display: inline-flex;
  width: 1em;
  height: 1em;
  vertical-align: -0.125em;
}
.icon svg {
  width: 100%;
  height: 100%;
}
</style>
