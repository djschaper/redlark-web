# Hosting Redlark on Amazon Lightsail

One small Lightsail server runs the Redlark Docker image on SQLite, with Caddy in front for HTTPS.
Expected cost is about $7.50 to $8 USD a month: the $7 Lightsail plan (1 GB, needed for Chromium's
PDF rendering), automatic snapshots, and a few cents of S3 for backups.

Files in this folder:

| File | What it does |
| --- | --- |
| `compose.yaml` | Runs the app (SQLite in the `redlark-data` volume) and Caddy |
| `Caddyfile` | HTTPS for `REDLARK_HOST`, proxied to the app |
| `.env.example` | Settings to copy into `.env` on the server |
| `setup-server.sh` | One-time server setup: updates, Docker, swap |
| `backup.sh` | Nightly SQLite backup to S3, with a line in `backup.log` for every run |
| `restore.sh` | Checks a backup on a scratch copy, or puts one back on the live site |
| `update.sh` | Pulls the newest image and restarts the app when it changed (run by cron) |

The image is built by `.github/workflows/publish-image.yml` on every push to `v2` and published at
`ghcr.io/djschaper/redlark-web`.

## 1. Publish the image (GitHub)

1. Merge this branch into `v2` and push. The **Publish image** workflow builds and pushes the image
   (watch it under the repo's Actions tab; the first build takes several minutes).
2. Make the image public so the server can pull it without a token: on GitHub, open your profile,
   **Packages**, **redlark-web**, **Package settings**, then **Change visibility** to Public.
   The code is already public, and the image holds no secrets.

## 2. Create the server (AWS console, Lightsail)

1. Open Lightsail and choose **Create instance**.
2. Region **Oregon (us-west-2)**, platform **Linux/Unix**, blueprint **OS Only, Ubuntu 24.04 LTS**.
3. Plan: the **$7 USD** dual-stack plan (1 GB memory, 40 GB SSD). Name it `redlark`. Create it.
4. **Networking** tab: **Attach static IP** (free while attached). Note the address, for example `52.10.20.30`.
5. Still under **Networking**, IPv4 firewall:
   - Add a rule for **HTTPS** (TCP 443). HTTP (TCP 80) is there already; keep it, Caddy needs it for the certificate.
   - Edit the **SSH** rule: tick **Restrict to IP address**, add your home IP, and keep
     **Allow Lightsail browser SSH** ticked so the browser terminal still works.
6. **Snapshots** tab: turn on **Automatic snapshots**.

## 3. Set up the server

Open the browser terminal (**Connect using SSH**) and run:

```bash
git clone --branch v2 https://github.com/djschaper/redlark-web ~/redlark-web
sudo bash ~/redlark-web/deploy/lightsail/setup-server.sh
exit
```

Reconnect, then:

```bash
cd ~/redlark-web/deploy/lightsail
cp .env.example .env
nano .env        # REDLARK_HOST = your static IP with dashes + .sslip.io, e.g. 52-10-20-30.sslip.io
docker compose pull
```

## 4. Bring your data over

Your current library is in `D:\Documents\redlark-web\backend\.devdata\redlark.db` on your PC.
Stop the local Redlark server and ngrok first, so the file isn't changing.

1. In Lightsail, **Account**, **SSH keys**, download the default key for Oregon (a `.pem` file).
2. From PowerShell on your PC:

   ```powershell
   ssh -i $HOME\Downloads\LightsailDefaultKey-us-west-2.pem ubuntu@52.10.20.30 "mkdir -p ~/redlark-web/deploy/lightsail/import"
   scp -i $HOME\Downloads\LightsailDefaultKey-us-west-2.pem D:\Documents\redlark-web\backend\.devdata\redlark.db ubuntu@52.10.20.30:~/redlark-web/deploy/lightsail/import/
   ```

3. On the server, copy it into the data volume and mark it as up to date (it was made without migrations):

   ```bash
   cd ~/redlark-web/deploy/lightsail
   docker compose run --rm --no-deps -v "$PWD/import:/import:ro" app \
     sh -c "cp /import/redlark.db /data/redlark.db && uv run --no-sync redlark migrate --adopt-existing"
   ```

4. Replace the short test password (this also signs out every old session). Your login email stays the same:

   ```bash
   docker compose run --rm --no-deps app uv run --no-sync redlark set-password derek@redlark.local
   ```

5. Start it, then delete the import copy:

   ```bash
   docker compose up -d
   docker compose logs -f app      # Ctrl+C once you see "Uvicorn running"
   rm -r import
   ```

Open `https://52-10-20-30.sslip.io` (your address) on your phone, log in, and try a PDF export.

Starting fresh instead: skip steps 1 to 4, run `docker compose up -d`, then
`docker compose exec app uv run --no-sync redlark create-user you@example.org --library "Church name" --admin`.
After that, a site admin can make other accounts from the Admin page in the menu.

## 5. Nightly backups to S3

1. **S3**: create a bucket in us-west-2, for example `redlark-backups-<something unique>`, with
   **Block all public access** on (the default). Under **Properties**, turn on **Bucket Versioning**.
   Under **Management**, add two lifecycle rules (the privacy policy promises both):
   - `db-29-days`, prefix `db/`: **Expire current versions of objects** after 29 days and
     **Permanently delete noncurrent versions of objects** after 1 day, so database backups are gone
     within 30 days.
   - `attachments-30-days`, prefix `attachments/`: **Permanently delete noncurrent versions of
     objects** after 30 days, and **Delete expired object delete markers**. A file deleted in Redlark
     is removed from the backup the next night and kept as an old version for 30 days, so it can still
     be got back if it was deleted by mistake.
2. **IAM**: create a user `redlark-backup` with no console access, and add this inline policy
   (put your bucket name in):

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       { "Effect": "Allow", "Action": "s3:PutObject", "Resource": "arn:aws:s3:::BUCKET-NAME/db/*" },
       { "Effect": "Allow", "Action": ["s3:PutObject", "s3:DeleteObject"], "Resource": "arn:aws:s3:::BUCKET-NAME/attachments/*" },
       {
         "Effect": "Allow",
         "Action": "s3:ListBucket",
         "Resource": "arn:aws:s3:::BUCKET-NAME",
         "Condition": { "StringLike": { "s3:prefix": ["attachments/*"] } }
       }
     ]
   }
   ```

   The last two statements let the backup copy song attachments (audio and PDF files) to
   `attachments/`, and remove the ones deleted in Redlark. If you made the user before attachments
   existed, or before `s3:DeleteObject` was added, update its policy.

   Then create an access key for it (use case: **Application running outside AWS**).
3. On the server, save the key, set `REDLARK_BACKUP_BUCKET` in `.env` to your bucket's name and
   `REDLARK_BACKUP_PRUNE=1` (once step 1's versioning and rules and step 2's policy are in place), and test:

   ```bash
   docker run --rm -it -v "$HOME/.aws:/root/.aws" amazon/aws-cli configure   # region: us-west-2, output: json
   cd ~/redlark-web/deploy/lightsail
   nano .env
   ./backup.sh
   ```

4. Run it nightly (10:15 UTC is 2:15 AM in Vancouver): `crontab -e` and add

   ```
   15 10 * * * $HOME/redlark-web/deploy/lightsail/backup.sh >> $HOME/redlark-web/deploy/lightsail/backup.log 2>&1
   ```

   Every run adds one line to `backup.log`: `backed up redlark-....db.gz (size)` when it worked, or
   `backup FAILED (exit N) at line N: <command>` when it didn't (the script also exits non-zero).
   The copy passes SQLite's integrity check before it's uploaded.

5. Get an email if backups stop (optional, free): make an account at [healthchecks.io](https://healthchecks.io),
   add a check with **Period** 1 day and **Grace** 2 hours, and copy its ping URL into `.env`:

   ```
   REDLARK_BACKUP_PING_URL=https://hc-ping.com/your-check-uuid
   ```

   `backup.sh` pings it after each good backup and pings `/fail` when one fails, so you get an email
   when a backup fails or doesn't run at all (a stopped cron, a full disk, an expired AWS key).

### Checking that backups work

Do this once after setting up, and again every few months. Nothing here touches the live site.

1. **The log:** `tail -n 5 ~/redlark-web/deploy/lightsail/backup.log` should end with a `backed up`
   line from last night (10:15 UTC). A `backup FAILED` line names the step that failed.
2. **The bucket:** in the AWS console, open the bucket's `db/` folder and check there's a
   `redlark-<date>.db.gz` for each recent night. (The backup key can only upload, so it can't list them.)
3. **A test restore:** try the newest local copy on a scratch database:

   ```bash
   cd ~/redlark-web/deploy/lightsail
   ./restore.sh check "$(ls -t backups/redlark-*.db.gz | head -1)"
   ```

   It prints how many users, songs and sets the backup holds and ends with
   `The backup checked out and migrated cleanly on a scratch copy.` Check the counts look right.

Attachments are sent once each and kept while they're in Redlark. With `REDLARK_BACKUP_PRUNE=1`, one
deleted in Redlark leaves `attachments/` the next night and its old version is removed 30 days later
(until then it's under **Show versions** in the console). To get
them back on a new server, with an AWS key that can read the bucket (the backup key can't): `docker run --rm --volumes-from "$(docker compose ps -q app)" -v "$HOME/.aws:/root/.aws:ro" amazon/aws-cli s3 sync "s3://BUCKET-NAME/attachments/" /data/attachments`,
then `docker compose exec -u 0 app chown -R redlark /data/attachments`.

### Restoring

The server keeps the last week of backups in `backups/`. For an older one, download its `.db.gz`
from the bucket's `db/` folder in the AWS console and copy it into `backups/` (with `scp`, as in section 4).

```bash
cd ~/redlark-web/deploy/lightsail
ls -t backups/                                          # pick one
./restore.sh apply backups/redlark-2026-12-28T101500Z.db.gz
```

It checks the backup on a scratch copy first, asks you to type `restore`, saves the current database
to `backups/redlark-before-restore-<time>.db.gz`, puts the backup in place, restarts the app and waits
for its health check. Anything changed in Redlark after that backup was taken is lost, and the
`before-restore` copy is how to undo it (`./restore.sh apply backups/redlark-before-restore-....db.gz`).
Song attachments aren't touched; to copy those back from the bucket, see above.

## 6. Spending alert

In **Billing and Cost Management**, **Budgets**, create a monthly cost budget of $10 with an email alert.

## 7. Alerts when something breaks

**Uptime:** the app answers `https://redlark.ca/health` (your `REDLARK_HOST`) with `200` and
`{"status": "ok", ...}` when it and its database work, and `503` when the database can't be read
or the disk has less than 200 MB free. `docker compose ps` shows the same as `healthy` or `unhealthy`.

To get an email when the site goes down, make a free account at [UptimeRobot](https://uptimerobot.com)
(or Better Stack), add an **HTTP(s)** monitor for `https://redlark.ca/health` with a 5-minute
interval, and pick email as the alert contact. It emails again when the site is back.

**Errors:** with no setup, server errors and errors from people's browsers are written to
`docker compose logs app`. To get an email when one happens, use Sentry's free plan
(5,000 errors a month, which is plenty here, and repeats of one error are grouped into one alert):

1. Sign up at [sentry.io](https://sentry.io) and create a project with the platform **FastAPI**.
2. Copy its **DSN** (Settings, Client Keys) into `.env`, then restart:

   ```bash
   cd ~/redlark-web/deploy/lightsail
   nano .env        # REDLARK_SENTRY_DSN=https://...ingest.us.sentry.io/...
   docker compose up -d
   ```

Reports leave out request bodies, cookies, signed-in user details and local variables, so song lyrics
and passwords don't go to Sentry; they hold the error, where in the code it happened, and the page
address. Browser errors go through the server (`/api/client-errors`, limited to a few a minute per
address), so they use the same DSN.

What Sentry gets:

- **Issues (these email you):** crashes, errors from people's browsers, and anything the server
  logs as an error, such as an email that couldn't be sent or a failed health check.
- **Logs:** the server's warnings and errors. Routine lines and the access log (which lists every
  request with its IP address) stay in `docker compose logs app` only.
- **Metrics:** counts of sign-ins (`auth.login`, by result), sign-ups, password reset requests,
  emails sent and failed, songs and sets saved, exports (by format) and browser errors.

Email addresses and link tokens are replaced with `[email]` and `[Filtered]` before anything is sent.

## 8. Email with Amazon SES (account confirmation and password reset)

Optional. Without it Redlark works as before: sign-up signs in right away, and a forgotten password
is reset on the server with `docker compose exec app uv run --no-sync redlark set-password EMAIL`.
With it, new accounts confirm their email address before they can log in, and the log-in page offers
**Forgot password?**. Turn on open sign-up (`REDLARK_ALLOW_SIGNUP=true`) only after this works.

Redlark sends over SMTP on port 587 (Lightsail blocks port 25). Use the same region as the server,
**us-west-2**. The example below uses `redlark.ca` with its DNS at GoDaddy.

1. **Verify the domain.** In the **Amazon SES** console (region us-west-2), **Configuration**,
   **Identities**, **Create identity**: choose **Domain**, enter `redlark.ca`.
   - Under **Advanced DKIM settings** keep **Easy DKIM**, **RSA_2048_BIT**.
   - Tick **Use a custom MAIL FROM domain**, enter `mail` (so `mail.redlark.ca`), and pick
     **Use default MAIL FROM domain** for when the MX record isn't found.
   - Create the identity. SES lists DNS records to add.
2. **Add the DNS records at GoDaddy** (**My Products**, the domain, **DNS**, **Add New Record**).
   In GoDaddy's **Name** field, leave off `.redlark.ca`.
   - The 3 **CNAME** records for DKIM: name `xxxx._domainkey`, value `xxxx.dkim.amazonses.com`.
   - **MX** for the MAIL FROM domain: name `mail`, value `feedback-smtp.us-west-2.amazonses.com`, priority `10`.
   - **TXT** for the MAIL FROM domain: name `mail`, value `v=spf1 include:amazonses.com ~all`.
   - Keep the existing DMARC record (`_dmarc`). With DKIM signing as `redlark.ca` and the MAIL FROM
     on `mail.redlark.ca`, Redlark's email passes DMARC, so `p=quarantine` won't send it to spam.

   SES shows the identity as **Verified** once it sees the records (minutes, sometimes a few hours).
3. **Leave the sandbox.** New SES accounts can only send to addresses you've verified, 200 a day.
   In SES, **Get set up** (or **Account dashboard**), **Request production access**: mail type
   **Transactional**, website `https://redlark.ca`, and describe it, for example "Account
   confirmation and password reset emails for Redlark, a worship song library app. Only sent when a
   person signs up or asks to reset their password." AWS usually answers within a day. Until then you
   can test by also verifying your own email address as an identity.
4. **Create SMTP credentials.** In SES, **SMTP settings**, **Create SMTP credentials**. This makes an
   IAM user that can only send email. Copy the **SMTP user name** and **SMTP password** (shown once;
   they are not your AWS access keys).
5. **Set them on the server** in `~/redlark-web/deploy/lightsail/.env`:

   ```
   REDLARK_PUBLIC_URL=https://redlark.ca
   REDLARK_MAIL_FROM="Redlark <no-reply@redlark.ca>"
   REDLARK_SMTP_HOST=email-smtp.us-west-2.amazonaws.com
   REDLARK_SMTP_USERNAME=<SMTP user name>
   REDLARK_SMTP_PASSWORD=<SMTP password>
   ```

   then `docker compose up -d`. `REDLARK_PUBLIC_URL` is used for the links in the emails, so it must
   be the address people open the site at.
6. **Test it:** log out, choose **Forgot password?** and enter your own email. If no email comes,
   `docker compose logs app | grep -i email` shows why.
7. **Open sign-up:** add `REDLARK_ALLOW_SIGNUP=true` to `.env` and `docker compose up -d`.

Each organization gets 2 GB for song files (`REDLARK_ORG_STORAGE_MB`, default `2048`). To give one
organization more, by its name or id:

```bash
docker compose exec app uv run --no-sync redlark set-org-storage "Derek's organization" 8192
```

## 9. Bounces and complaints from SES

SES asks every sender to handle bounces (an address that doesn't exist) and complaints (someone
marking an email as spam), and it can pause sending if they pile up. With this set up, SES reports
each one to Redlark through an SNS topic, and Redlark stops emailing that address. Someone who asks
for a password reset or a confirmation email at a blocked address is told why it didn't come.
Blocked addresses are listed at the bottom of the **Admin** page, where **Allow again** removes one
(or `docker compose exec app uv run --no-sync redlark unsuppress-email ADDRESS`).

Do these in region **us-west-2**, the same region as SES. Step 2 needs a Redlark version that has
this (December 29, 2026 or later).

1. **Create the topic.** In the **Amazon SNS** console: **Topics**, **Create topic**, type
   **Standard**, name `redlark-ses-feedback`, leave the rest as it is, **Create topic**. Copy its
   **ARN** (like `arn:aws:sns:us-west-2:123456789012:redlark-ses-feedback`).
2. **Tell Redlark the topic.** On the server, add to `~/redlark-web/deploy/lightsail/.env`:

   ```
   REDLARK_SES_SNS_TOPIC_ARN=arn:aws:sns:us-west-2:123456789012:redlark-ses-feedback
   ```

   then `docker compose up -d`. Redlark only accepts reports signed by Amazon for this topic.
3. **Let SES publish to it.** On the topic, **Edit**, open **Access policy**, and add this statement
   to the `Statement` list (put in your account ID, which is the number in the ARN):

   ```json
   {
     "Sid": "AllowSESPublish",
     "Effect": "Allow",
     "Principal": { "Service": "ses.amazonaws.com" },
     "Action": "sns:Publish",
     "Resource": "arn:aws:sns:us-west-2:123456789012:redlark-ses-feedback",
     "Condition": {
       "StringEquals": {
         "AWS:SourceAccount": "123456789012",
         "AWS:SourceArn": "arn:aws:ses:us-west-2:123456789012:identity/redlark.ca"
       }
     }
   }
   ```

   **Save changes**.
4. **Subscribe Redlark.** On the topic, **Create subscription**: protocol **HTTPS**, endpoint
   `https://redlark.ca/api/ses/notifications`. Leave **Enable raw message delivery** off.
   **Create subscription**. Redlark confirms it by itself, so within a minute its status reads
   **Confirmed**. If it stays **Pending confirmation**, check step 2, then
   `docker compose logs app | grep -i sns` and **Request confirmation** on the subscription.
5. **Point SES at the topic.** In the **Amazon SES** console: **Identities**, `redlark.ca`, the
   **Notifications** tab, **Feedback notifications**, **Edit**. Set **Bounce feedback** and
   **Complaint feedback** to `redlark-ses-feedback` (leave **Delivery feedback** at **No SNS topic**),
   **Save changes**.
6. **Turn off email forwarding** (optional). On the same tab, **Email feedback forwarding**,
   **Edit**, clear **Enabled**. SES otherwise also emails bounce reports to the sender address,
   which nobody reads.
7. **Test it** with Amazon's bounce test address. In SES, **Identities**, `redlark.ca`,
   **Send test email**: from `no-reply@redlark.ca`, scenario **Bounce**, any subject and body, **Send
   test email**. A minute later the Admin page lists `bounce@simulator.amazonses.com` as bounced.
   Choose **Allow again** to clear it.

SES also keeps its own account-level suppression list (in SES, **Suppression list**), which skips
addresses that bounced or complained before. Redlark's list is what lets the app tell people why
no email came, and keeps it from trying those addresses at all.

## Updating

Every push to `v2` publishes a new image (the **Publish image** workflow, a few minutes). To have
the server pick it up by itself, run `update.sh` every 5 minutes. It pulls the repo and the newest
image, restarts the app only when the image changed, and removes the old image.

```bash
chmod +x ~/redlark-web/deploy/lightsail/update.sh   # once, if git didn't keep it executable
crontab -e
```

and add this line under the backup one:

```
*/5 * * * * $HOME/redlark-web/deploy/lightsail/update.sh >> $HOME/redlark-web/deploy/lightsail/update.log 2>&1
```

`update.log` gets a line only when the app updates or a step fails. So a push shows up on the
site about 5 to 15 minutes later: the image build, then the next check.

To update by hand instead: `~/redlark-web/deploy/lightsail/update.sh`.

To stop auto-updates, remove that line with `crontab -e`.

`update.sh` doesn't restart Caddy, so after a change to `Caddyfile` (like the upload size limit
added on December 29, 2026), run `docker compose restart caddy` once.

## Custom domain later

1. Buy the domain (Lightsail, Route 53 or any registrar).
2. In Lightsail, **Domains & DNS**, create a DNS zone for it (free) and point the registrar's
   name servers at it. Add an **A record**, for example `redlark`, to the static IP.
3. Set `REDLARK_HOST=redlark.example.com` in `.env` and run `docker compose up -d`.
   Caddy gets the new certificate by itself.
