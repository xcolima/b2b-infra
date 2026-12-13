# b2b-infra

Docker Compose for the Colima stack, and the scripts that deploy it to a server.

In production the web (`app-web`) runs on Vercel at `colima.vizook.com`. Its `vercel.ts` forwards `/api` and
`/media/colima-public` to the origin in its `API_ORIGIN` variable (`https://api.colima.vizook.com`), so the browser sees a single origin and there is no CORS.

## Local development

Requirement: the repositories `b2b-auth`, `b2b-cct`, `b2b-pim`, `b2b-bff`, `b2b-oms` and `app-web` next to this
folder, which must be named `infra`.

    cp .env.example .env      # fill in the passwords
    ../b2b-auth/dev-keys.sh   # signing key, only once

Only the database, storage and Kafka, to run the services from the IDE:

    docker compose up -d

The whole stack, built from source, with the web at http://localhost:8088:

    docker compose --profile app up -d --build --wait
    docker compose --profile app down

- One database, `colima`, with a user and a schema per service. `db/init.sh` only runs on an empty volume;
  `docker compose down -v` recreates it and **deletes all data**.
- Kafka listens on `localhost:9092` (`b2b-kafka:19092` between containers); `kafka/start.sh` creates the topics.
- Storage is SeaweedFS with its S3 API on port 8333; `storage/start.sh` creates the public bucket.

## Deployment

The **Deploy** workflow (Actions tab, manual, on `main`) does everything from GitHub. The server builds and
clones nothing.

| Step | What it does | Where |
|---|---|---|
| 1 | gets `b2b-infra` and `b2b-configs` | GitHub |
| 2 | decrypts the `prod` secrets | GitHub |
| 3 | builds `docker-compose.yml` and `.env` (`scripts/render.py`) | GitHub |
| 4 | copies them, with the start scripts, over SSH | GitHub to VPS |
| 5 | `docker compose pull` and `up` | VPS |
| 6 | checks that the bff and the storage answer | VPS |

To release a new version, change `image.tag` in `b2b-configs` and run the workflow; only the changed containers
are recreated. To roll back, restore the previous tag and run it again.

The server ends up with:

    /opt/colima/
      docker-compose.yml  .env      rewritten on every deployment; .env holds the secrets, mode 600
      db/  kafka/  storage/         start scripts mounted by the containers
      scripts/backup-db.sh
      keys/b2b-auth.key.pem         created on the first deployment

### Prepare the server (once)

1. Install Docker with Compose. OpenSSL is also needed, and usually present.
2. Add swap; a 4 GB server has little margin without it:

       sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
       sudo mkswap /swapfile && sudo swapon /swapfile
       echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

3. Create a `deploy` user in the `docker` group (equivalent to root: use it only for this) and the folder:
   `sudo install -d -o deploy -g deploy /opt/colima`.
4. Let Docker pull the images: make the GHCR packages public, or `docker login ghcr.io` as `deploy` with a token
   that only has `read:packages`.
5. Point the DNS record of `api.colima.vizook.com` to the server, copy the site in `caddy/colima.caddy` to the
   server's Caddyfile and reload Caddy. The stack only listens on `127.0.0.1`: bff on 8080, storage on 8333.

### Prepare GitHub (once)

1. SSH key for the server: `ssh-keygen -t ed25519 -f vps-deploy -N ''`; add `vps-deploy.pub` to
   `~deploy/.ssh/authorized_keys`.
2. SSH key to read the private configs: `ssh-keygen -t ed25519 -f configs-read -N ''`; add `configs-read.pub` as
   a read-only deploy key of `b2b-configs`.
3. In this repository, create the environment `prod` (Settings, Environments), limit it to `main` and add:

| Secret | Value |
|---|---|
| `VPS_HOST`, `VPS_USER` | address of the server and `deploy` |
| `VPS_SSH_KEY` | content of `vps-deploy` |
| `VPS_KNOWN_HOSTS` | `ssh-keyscan -t ed25519 <host>`; compare the fingerprint with the server's |
| `CONFIGS_DEPLOY_KEY` | content of `configs-read` |
| `SOPS_AGE_KEY` | content of `prod.txt`, the age key |

Delete the local copies of both private keys afterwards. The workflow logs of a public repository are public:
no step may print configuration or secrets.

The database passwords are set when its volume is created. Changing a `*_DB_PASSWORD` later also needs an
`ALTER ROLE` in PostgreSQL.

### Backups

`/opt/colima/scripts/backup-db.sh` dumps the database to `/opt/colima/backups/` and keeps the last 14 copies;
schedule it with cron. Also back up `keys/`.

### Before opening it to the public

The demo accounts have a known password, published in the contracts. Decide whether to keep them.
