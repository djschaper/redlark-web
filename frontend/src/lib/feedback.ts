// The Send feedback form, opened from the menu on any page.
import { ref } from 'vue'

export const feedbackOpen = ref(false)
/** The page the form was opened on, sent along to help find a problem. */
export const feedbackPage = ref('')

export function openFeedback(page: string): void {
  feedbackPage.value = page
  feedbackOpen.value = true
}
