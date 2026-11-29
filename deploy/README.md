# Production deploy: HTTPS and database backups

`docker-compose.prod.yml` is an overlay on `docker-compose.yml`. Development (`docker compose up`, plain HTTP on port 8080) does not change.

## Start

1. Point the domain's DNS at the server and set `PUBLIC_HOST`, for example `PUBLIC_HOST=storycraft.example.com` in `.env`.
2. Put the certificate in `deploy/certs/` as `fullchain.pem` and `privkey.pem`, or set `CERT_DIR` to the folder that holds them. With Let's Encrypt:
   ```sh
   certbot certonly --webroot -w deploy/certbot-www -d "$PUBLIC_HOST"
   # then set CERT_DIR=/etc/letsencrypt/live/$PUBLIC_HOST
   ```
   For the first certificate the web server is not yet running with a certificate, so use `certbot certonly --standalone` once instead.
3. Start:
   ```sh
   docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
   ```

The web server then:
- answers HTTPS on port 443 (TLS 1.2 and 1.3, HSTS);
- redirects plain HTTP on port 80 to HTTPS, except the Let's Encrypt challenge path.

## Backups

The `postgres-backup` and `mongo-backup` services write one dump per `BACKUP_INTERVAL_SECONDS` (default 86400, once a day) to `BACKUP_DIR` (default `./backups`). They delete dumps older than `BACKUP_KEEP_DAYS` (default 7).

| Database | File |
|---|---|
| PostgreSQL | `backups/postgres/ephurin-<UTC time>.dump` (`pg_dump --format=custom`) |
| MongoDB | `backups/mongo/ephurin-<UTC time>.archive.gz` (`mongodump --archive --gzip`) |

Copy `BACKUP_DIR` to storage off the server. A backup on the same disk does not survive losing the disk.

Take one backup now:
```sh
docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm -e BACKUP_RUN_ONCE=1 postgres-backup
docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm -e BACKUP_RUN_ONCE=1 mongo-backup
```

## Restore

Restore into a new database first and check it before replacing the live one.

```sh
# PostgreSQL
docker compose exec postgres createdb -U postgres ephurin_restore
docker compose exec -T postgres pg_restore -U postgres -d ephurin_restore --no-owner < backups/postgres/ephurin-<time>.dump

# MongoDB
docker compose exec -T mongodb mongorestore --archive --gzip --nsFrom='ephurin.*' --nsTo='ephurin_restore.*' < backups/mongo/ephurin-<time>.archive.gz
```

## Not covered

Uptime monitoring (the SRS 99.9% target) needs an external monitor on the public domain. It is not part of this overlay.
