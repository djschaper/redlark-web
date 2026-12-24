// Installing the hosted app on a phone or computer (it then opens in its own window, and works offline).
import { ref } from 'vue'

interface BeforeInstallPromptEvent extends Event {
  prompt(): Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}

export type InstallPlatform = 'ios' | 'android' | 'other'

let deferred: BeforeInstallPromptEvent | null = null

/** The browser can show its own Install prompt (Chrome and Edge on Android and computers). */
export const canPrompt = ref(false)
/** Redlark is open as the installed app, not in a browser tab. */
export const installed = ref(isStandalone())

export function isStandalone(): boolean {
  if (typeof window === 'undefined') return false
  const nav = navigator as Navigator & { standalone?: boolean }
  return window.matchMedia?.('(display-mode: standalone)').matches || nav.standalone === true
}

export function installPlatform(ua = navigator.userAgent, touchPoints = navigator.maxTouchPoints || 0): InstallPlatform {
  // iPads ask for the desktop site, so they say "Macintosh"; only they have a touch screen.
  if (/iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && touchPoints > 1)) return 'ios'
  if (/Android/.test(ua)) return 'android'
  return 'other'
}

/** Call once at start-up, before the browser offers to install. */
export function listenForInstall(): void {
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault() // Redlark offers it from its own menu instead of the browser's banner
    deferred = e as BeforeInstallPromptEvent
    canPrompt.value = true
  })
  window.addEventListener('appinstalled', () => {
    installed.value = true
    canPrompt.value = false
    deferred = null
  })
}

/** Show the browser's own Install prompt. True when the person installed it. */
export async function promptInstall(): Promise<boolean> {
  if (!deferred) return false
  const e = deferred
  deferred = null
  canPrompt.value = false
  await e.prompt()
  const { outcome } = await e.userChoice
  if (outcome === 'accepted') installed.value = true
  return outcome === 'accepted'
}

/** The install dialog (App.vue shows it; the menu and the install hint open it). */
export const installDialogOpen = ref(false)
