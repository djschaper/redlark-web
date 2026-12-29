<script setup lang="ts">
// The Privacy policy (/privacy) and Terms of use (/terms). Both open without signing in, so people
// can read them before creating an account. Names and dates come from lib/legal.ts.
import { computed } from 'vue'
import { LEGAL } from '../lib/legal'
import { useAppStore } from '../stores/app'

const props = defineProps<{ doc: 'privacy' | 'terms' }>()
const app = useAppStore()
const title = computed(() => (props.doc === 'privacy' ? 'Privacy policy' : 'Terms of use'))
const mailto = computed(() => `mailto:${LEGAL.contactEmail}`)
</script>

<template>
  <div class="form-page legal-page">
    <article class="panel">
      <p v-if="LEGAL.DRAFT" class="legal-draft" role="note">
        Draft for review. This is a starting point, not legal advice, and the bracketed details still need
        filling in.
      </p>
      <h2>{{ title }}</h2>
      <p class="muted">Effective {{ LEGAL.effective }}</p>

      <template v-if="doc === 'privacy'">
        <p>
          Redlark is a song library and set planner for worship teams. This policy explains what information
          Redlark keeps about you, why, where it's stored, and how you can see or delete it. Redlark is run by
          {{ LEGAL.operator }} ("we"), who is responsible for the personal information it holds.
        </p>

        <h3>What we collect</h3>
        <ul>
          <li><b>Your account:</b> your email address, your name, and your password. The password is stored only as
            a one-way hash, so nobody can read it, us included.</li>
          <li><b>What you and your team add:</b> songs (lyrics, chords, keys, notes and details like CCLI numbers),
            tags, sets, libraries, and attached audio and PDF files.</li>
          <li><b>People on your teams:</b> the names of team members and set rosters. Some of these people may not
            have a Redlark account; if you add someone by name, make sure they're fine with it.</li>
          <li><b>Feedback:</b> messages you send with Send feedback, with the page you were on, the Redlark
            version and your browser's name, to help fix what you report.</li>
          <li><b>Signing in:</b> a cookie that keeps you signed in. It holds a random code, not your password, and
            expires after a while or when you sign out.</li>
          <li><b>Server logs:</b> like most websites, the server records requests (such as your IP address, the page
            and the time) to keep the service running and secure.</li>
        </ul>
        <p>
          Redlark has no advertising and no tracking or analytics scripts. We don't collect payment details.
        </p>

        <h3>Why we use it</h3>
        <p>
          Only to run Redlark for you: to sign you in, show your libraries and sets to you and the people you
          share them with, keep the service secure, fix problems, and contact you about your account if we need
          to. By creating an account you agree to that use. We don't use your information for anything else
          without asking you first.
        </p>

        <h3>Who can see it</h3>
        <ul>
          <li><b>Your organization:</b> people in your organization can see your name and email address, and the
            libraries, sets and files you share with them, according to the roles they're given.</li>
          <li><b>Service providers:</b> companies that host or help run Redlark: Amazon Web Services for servers,
            backups and the emails Redlark sends (like confirming your address or resetting your password), a
            forwarding service for mail sent to our support address, and, if it's turned on, Sentry for error
            reports. An error report says what went wrong
            and on which page, without your songs, password or account details. These companies handle the
            data for us and may not use it for anything else.</li>
          <li><b>When the law requires it:</b> we may disclose information if a valid legal request requires it.</li>
        </ul>
        <p><b>We don't sell, rent or trade your personal information.</b></p>

        <h3>Where it's stored</h3>
        <p>
          Redlark's servers and backups are with Amazon Web Services in Oregon, in the United States. That means
          your information is stored outside Canada and may be reachable by courts and authorities there under
          United States law.
        </p>
        <p>
          If you use Redlark offline, a copy of your libraries and sets is also kept on your own device, in the
          browser or in a folder you choose. That copy stays on your device until you sign out or delete it.
        </p>

        <h3>How we protect it</h3>
        <p>
          Connections to Redlark are encrypted, passwords are hashed, the database is not reachable from the
          internet, and backups are kept in private storage. No system is perfectly secure, but if a breach ever
          put your information at real risk, we'd tell you and report it as Canadian law requires.
        </p>

        <h3>How long we keep it</h3>
        <p>
          We keep your information while you have an account. When you delete your account, it's removed from
          Redlark straight away. Backup copies of the database are deleted within 30 days, and backup copies of
          attached files within {{ LEGAL.attachmentBackupDays }} days.
        </p>

        <h3>Deleting your account</h3>
        <p>
          Signed in, go to <b>Settings</b> and choose <b>Delete my account</b>. Libraries and organizations that only
          you use are deleted with it. Organizations shared with other people stay with them, and you're removed
          from them; your name stays on past set rosters. If you're the only owner of a shared organization, make
          someone else an owner first.
        </p>

        <h3>Your rights</h3>
        <p>
          You can ask to see the personal information we hold about you, ask us to correct it, or withdraw your
          consent by deleting your account. You can change your name in Settings. For anything else, email
          <a :href="mailto">{{ LEGAL.contactEmail }}</a> and we'll answer within 30 days. If you're not satisfied
          with our answer, you can contact the
          <a href="https://www.priv.gc.ca/" target="_blank" rel="noopener">Office of the Privacy Commissioner of
          Canada</a>.
        </p>

        <h3>Children</h3>
        <p>
          Redlark is meant for adults and teams run by adults. Children shouldn't create an account without a
          parent's or guardian's permission.
        </p>

        <h3>Changes to this policy</h3>
        <p>
          If we change this policy, we'll update the date above, and tell you in Redlark before a big change
          takes effect.
        </p>

        <h3>Contact</h3>
        <p>{{ LEGAL.operator }} · <a :href="mailto">{{ LEGAL.contactEmail }}</a></p>
      </template>

      <template v-else>
        <p>
          These terms are the agreement between you and {{ LEGAL.operator }} ("we") for using Redlark. By creating
          an account or using Redlark, you agree to them. If you use Redlark for a church or another group, you're
          agreeing for yourself and confirming you're allowed to add that group's material.
        </p>

        <h3>Your account</h3>
        <p>
          Keep your password to yourself, and tell us if you think someone else has used your account. You're
          responsible for what happens under your account. You can delete it at any time in Settings.
        </p>

        <h3>Song licensing is your responsibility</h3>
        <p>
          Most worship songs are protected by copyright. <b>You're responsible for having the right licences for
          the lyrics, chord charts, sheet music and recordings you add to Redlark</b>, such as a CCLI Church
          Copyright Licence, a CCLI SongSelect subscription, or permission from the publisher.
        </p>
        <ul>
          <li><b>Each church or organization using Redlark needs its own licence</b> for the lyrics it stores in
            Redlark and shows, prints or projects from it, such as its own CCLI Church Copyright Licence or an
            equivalent licence where it is. One organization's licence doesn't cover another's use, even when they
            share songs or people.</li>
          <li>Redlark doesn't give you any licence to songs, and adding a CCLI number to a song doesn't license it.</li>
          <li>The song usage report is a helper. You're responsible for reporting your song use accurately to CCLI or
            anyone else you report to.</li>
          <li>Only share songs with people your licence covers, for example the people in your church.</li>
          <li>If a copyright owner tells us material in Redlark infringes their rights, we may remove it and will let
            you know.</li>
        </ul>

        <h3>Your content</h3>
        <p>
          What you add stays yours. You give us permission to store, copy and display it only so Redlark can work
          for you and the people you share it with, including keeping backups. In an organization, its owners
          and admins decide who can see and change its libraries.
        </p>

        <h3>Acceptable use</h3>
        <p>Don't use Redlark to:</p>
        <ul>
          <li>upload material you don't have the right to use or share;</li>
          <li>break the law, or harass or harm anyone;</li>
          <li>try to get into other people's accounts or data, or test or attack Redlark's security;</li>
          <li>overload the service, or scrape it with automated tools.</li>
        </ul>
        <p>We may suspend or close an account that breaks these terms, and will tell you why when we can.</p>

        <h3>The service</h3>
        <p>
          Redlark is provided as it is. We work to keep it running and your data safe, but we can't promise it
          will always be available or free of mistakes, so keep your own copies of anything important (Redlark
          can export your songs and sets). We may change or stop features, and will give reasonable notice before
          closing the service so you can export your data.
        </p>

        <h3>Limits on liability</h3>
        <p>
          As far as the law allows, we're not liable for indirect or consequential losses, or for lost data or
          content, from using Redlark. Nothing in these terms takes away rights you have under consumer protection
          laws that can't be excluded.
        </p>

        <h3>Privacy</h3>
        <p>
          How we handle personal information is in the <RouterLink to="/privacy">Privacy policy</RouterLink>.
        </p>

        <h3>Changes and law</h3>
        <p>
          If we change these terms, we'll update the date above and tell you in Redlark before a big change takes
          effect. Using Redlark after that means you accept the new terms. These terms are governed by the laws of
          {{ LEGAL.province }} and of Canada.
        </p>

        <h3>Contact</h3>
        <p>{{ LEGAL.operator }} · <a :href="mailto">{{ LEGAL.contactEmail }}</a></p>
      </template>

      <p class="legal-links">
        <RouterLink v-if="doc === 'privacy'" to="/terms">Terms of use</RouterLink>
        <RouterLink v-else to="/privacy">Privacy policy</RouterLink>
        <RouterLink v-if="!app.user" to="/login">Back to sign in</RouterLink>
      </p>
    </article>
  </div>
</template>

<style>
.legal-page .panel {
  line-height: 1.55;
}

.legal-page .panel > h2 {
  padding-bottom: 2px;
}

.legal-page h3 {
  margin-top: 24px;
}

.legal-page p,
.legal-page ul {
  margin: 8px 0;
  max-width: 68ch;
}

.legal-page li {
  margin: 4px 0;
}

.legal-draft {
  margin: 0 0 16px;
  padding: 10px 14px;
  border-radius: var(--radius);
  border: 1px solid var(--border-strong);
  background: var(--surface-2);
  font-weight: 500;
}

.legal-links {
  display: flex;
  gap: 18px;
  margin-top: 28px !important;
}

@media (max-width: 700px) {
  .legal-page .panel {
    padding: 18px 16px;
  }
}
</style>
