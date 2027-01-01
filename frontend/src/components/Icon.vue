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
import check from '@fortawesome/fontawesome-free/svgs/solid/check.svg?raw'
import comment from '@fortawesome/fontawesome-free/svgs/regular/comment.svg?raw'
import bullhorn from '@fortawesome/fontawesome-free/svgs/solid/bullhorn.svg?raw'
import inbox from '@fortawesome/fontawesome-free/svgs/solid/inbox.svg?raw'
import userShield from '@fortawesome/fontawesome-free/svgs/solid/user-shield.svg?raw'
import buildingColumns from '@fortawesome/fontawesome-free/svgs/solid/building-columns.svg?raw'
import { computed } from 'vue'

// Drawn for Redlark (Font Awesome Free has neither): a metronome for tempo, and a clip-on (trigger) capo seen from the side.
const metronome =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">' +
  '<path fill="currentColor" fill-rule="evenodd" d="M184 32H328L440 480H72ZM210 84H302L372 404H140Z"/>' +
  '<path fill="currentColor" d="M243 365L359 65L385 75L269 375Z"/>' +
  '<circle fill="currentColor" cx="332" cy="174" r="34"/><circle fill="currentColor" cx="256" cy="370" r="26"/></svg>'
const capo =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">' +
  '<g fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">' +
  '<circle cx="134" cy="108" r="54" stroke-width="44"/><path stroke-width="56" d="M180 82L464 176"/>' +
  '<path stroke-width="50" d="M84 156C72 248 98 320 80 382C68 422 72 448 84 470"/>' +
  '<path stroke-width="40" d="M104 200C154 252 246 266 326 262L404 250"/>' +
  '<path stroke-width="44" d="M318 266C300 326 318 394 384 462"/><path stroke-width="30" d="M290 232L404 220"/></g></svg>'

// Fit: the whole song's lines inside the screen. More: three dots, for the menu of song actions on a narrow screen.
const fit =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">' +
  '<g fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">' +
  '<rect x="40" y="72" width="432" height="368" rx="56" stroke-width="44"/>' +
  '<path stroke-width="40" d="M140 180H372M140 256H332M140 332H292"/></g></svg>'
const ellipsis =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">' +
  '<circle fill="currentColor" cx="88" cy="256" r="52"/><circle fill="currentColor" cx="256" cy="256" r="52"/>' +
  '<circle fill="currentColor" cx="424" cy="256" r="52"/></svg>'

const ICONS = {
  chevronDown,
  print, filePdf, fileExport, moonRegular, moonSolid, youtube, save, folderOpen, fileMedical, copy, arrowLeft,
  circle, circleMinus, circleUser, gear, logout, search, sliders, plus, pen, music, alignLeft, grip, download, upload,
  list, chartSimple, xmark, rotate, bars, users, trash, fileCode, fileLines, expand, compress, chevronLeft, chevronRight,
  headphones, paperclip, bookOpen, fileAudio, arrowUp, arrowDown,
  tag, tags,
  cloudArrowDown, mobileScreen, arrowUpFromBracket, squarePlus, calendar,
  check, comment, bullhorn, inbox, userShield, buildingColumns,
  metronome, capo, fit, ellipsis,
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
