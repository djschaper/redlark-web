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
| `backup.sh` | Nightly SQLite backup to S3 |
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
`docker compose exec app uv run --no-sync redlark create-user you@example.org --library "Church name"`.

## 5. Nightly backups to S3

1. **S3**: create a bucket in us-west-2, for example `redlark-backups-<something unique>`, with
   **Block all public access** on (the default). Under **Management**, add a lifecycle rule that
   expires objects under `db/` after 30 days.
2. **IAM**: create a user `redlark-backup` with no console access, and add this inline policy
   (put your bucket name in):

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       { "Effect": "Allow", "Action": "s3:PutObject", "Resource": "arn:aws:s3:::BUCKET-NAME/db/*" },
       { "Effect": "Allow", "Action": "s3:PutObject", "Resource": "arn:aws:s3:::BUCKET-NAME/attachments/*" },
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
   `attachments/`. If you made the user before attachments existed, add them to its policy.

   Then create an access key for it (use case: **Application running outside AWS**).
3. On the server, save the key, set `REDLARK_BACKUP_BUCKET` in `.env` to your bucket's name, and test:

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

Attachments are kept in the bucket without the 30-day rule, since each file is sent once. To get
them back on a new server, with an AWS key that can read the bucket (the backup key can't): `docker run --rm --volumes-from "$(docker compose ps -q app)" -v "$HOME/.aws:/root/.aws:ro" amazon/aws-cli s3 sync "s3://BUCKET-NAME/attachments/" /data/attachments`,
then `docker compose exec -u 0 app chown -R redlark /data/attachments`.

To restore: download a `.db.gz` into `import/`, `gunzip` it, rename it `redlark.db`, run
`docker compose stop app`, then section 4's step 3 command with plain `redlark migrate` in place of
`redlark migrate --adopt-existing` (a backup already has its migration history), and `docker compose up -d`.

## 6. Spending alert

In **Billing and Cost Management**, **Budgets**, create a monthly cost budget of $10 with an email alert.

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

## Custom domain later

1. Buy the domain (Lightsail, Route 53 or any registrar).
2. In Lightsail, **Domains & DNS**, create a DNS zone for it (free) and point the registrar's
   name servers at it. Add an **A record**, for example `redlark`, to the static IP.
3. Set `REDLARK_HOST=redlark.example.com` in `.env` and run `docker compose up -d`.
   Caddy gets the new certificate by itself.
