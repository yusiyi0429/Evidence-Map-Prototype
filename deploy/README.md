# Deploying the demo

The demo runs on the VM `vps-tw` at https://demo.iamyoshi.com, behind the Caddy already running there. It is a
Compose project of its own, `evidence-demo`: Neo4j and the app, each with a memory cap. Only the app is published,
on the VM's loopback (`127.0.0.1:8765`); Caddy adds HTTPS, and the app's own login page asks for a shared password.
No firewall rule or public port changes.

| File | What it does |
| --- | --- |
| `Dockerfile` | The app image: Python 3.13 via uv, runs as a non-root user |
| `start.sh` | Container start: waits for Neo4j, loads the claims (`pipeline.build`), makes the personas if missing, serves |
| `compose.yaml` | Neo4j (heap 256m, page cache 64m, cap 1g) and the app (cap 512m); volumes `neo4j-data` and `runtime` |
| `deploy.sh` | Packs the code, uploads it over ssh, rebuilds on the VM, waits until healthy |
| `demo.caddy.example` | The site block for the VM's Caddy |

## Once, before the first deploy

1. **DNS.** At Dynadot, add an A record `demo` → `104.155.222.55` (the VM's static address). Leave the other
   records as they are. `ssh vps-tw getent ahostsv4 demo.iamyoshi.com` prints the address once the record is live;
   a local `dig` behind a proxy in fake-ip mode shows a `198.18.x.x` address instead.
2. **The VM.** On the VM (`ssh vps-tw`):

   ```bash
   free -m; df -h ~                                      # the demo uses about 800 MiB of memory
   docker compose up --help | grep -c -- --wait-timeout  # 1; 0 means Docker Compose is too old for deploy.sh
   docker ps > /dev/null && echo docker ok               # if this needs sudo, deploy with DEPLOY_DOCKER="sudo docker"
   ss -ltn | grep -c ':8765 '                            # 0; otherwise set another DEMO_PORT below
   ```

3. **The env file.** It lives on the VM in `~/evidence-demo/.env` and every deploy carries it over. Create it there,
   so the password never reaches the screen or the shell history:

   ```bash
   mkdir -p ~/evidence-demo && cd ~/evidence-demo
   (umask 077; printf 'NEO4J_PASSWORD=%s\n' "$(openssl rand -hex 24)" > .env)
   ```

   Without a DeepSeek key the demo runs offline. For LLM mode, append the key the same way:

   ```bash
   read -rsp 'DeepSeek API key: ' k && printf 'DEEPSEEK_API_KEY=%s\n' "$k" >> .env; unset k; echo
   ```

   For the login page, add the password's bcrypt hash and a secret that signs the session cookie (without one, every
   restart signs everyone out). This asks for the password on the VM and writes only the hash, in single quotes so
   Compose does not read its `$` signs as variables:

   ```bash
   read -rsp 'Demo password: ' p && h=$(printf '%s\n' "$p" | caddy hash-password) && printf "DEMO_PASSWORD_HASH='%s'\nDEMO_SESSION_SECRET=%s\n" "$h" "$(openssl rand -hex 32)" >> .env; unset p h; echo
   ```

   Without `DEMO_PASSWORD_HASH` there is no login: only do that on a machine nobody else can reach.

   Optional: `HKG_MODEL` (default `deepseek-flash`), `DEMO_BIND` and `DEMO_PORT` (where the app listens, default
   `127.0.0.1` and `8765`). Leave out `NEO4J_URI` and `NEO4J_USER`: Compose points the app at its own Neo4j.

## Deploy

From the project root on your own machine:

```bash
deploy/deploy.sh
```

It uploads the code without `.env`, `.venv`, `build/`, `runtime/`, `design/`, `tests/` and `eval/` (`deploy/deploy.sh --list`
shows what goes), unpacks it next to the live copy, carries `.env` over and swaps the two; the previous copy stays
as `~/evidence-demo.old`. Then it builds the image on the VM, so the image matches the VM's CPU, starts both
containers, waits until the app is healthy and prints `/api/health`. Run it again after every change. The first run
downloads the Neo4j and uv images and the Python packages; later runs reuse them.

`DEPLOY_HOST` (default `vps-tw`), `DEPLOY_DIR` (default `evidence-demo`, under the remote home) and `DEPLOY_DOCKER`
(default `docker`) change the defaults.

## Caddy, once

The VM's Caddy also serves other sites: add the block from `demo.caddy.example` to its config without touching
theirs, and without an access log for it. Back the file up first (`Caddyfile.<yyyymmdd>-pre-<change>`). Then
validate and reload:
`caddy validate --config <Caddyfile> --adapter caddyfile`, then `sudo systemctl reload caddy`, or
`docker exec <container> caddy reload --config <Caddyfile> --adapter caddyfile` for a container. Caddy fetches the
certificate itself once the DNS record resolves.

If Caddy runs in a container, `127.0.0.1` there is the container itself. Bind the app to the Docker bridge instead:
`DEMO_BIND=172.17.0.1` in `.env`, deploy again, and proxy to `172.17.0.1:8765`. Other containers on the VM can then
reach the app, still behind its login page.

## Check, logs, stop

```bash
curl -sI https://demo.iamyoshi.com | head -1  # HTTP/2 303 (to /login): DNS, certificate and login gate all work
```

On the VM, in `~/evidence-demo`:

```bash
docker compose --env-file .env -f deploy/compose.yaml ps
docker compose --env-file .env -f deploy/compose.yaml logs -f app
docker compose --env-file .env -f deploy/compose.yaml stop     # stop, keep everything
docker compose --env-file .env -f deploy/compose.yaml down     # remove the containers, keep the volumes
docker compose --env-file .env -f deploy/compose.yaml down -v  # also delete the volumes; cannot be undone
```

To roll back, swap the folders and start the old copy: `cd ~ && mv evidence-demo evidence-demo.bad && mv
evidence-demo.old evidence-demo`, then in `~/evidence-demo` run `docker compose --env-file .env -f
deploy/compose.yaml up -d --build --wait`. To take the demo down for good: `down -v --rmi local`, remove the Caddy
block and reload Caddy, delete the DNS record, then `rm -rf ~/evidence-demo ~/evidence-demo.old`.

## Good to know

- Every start of the app loads the graph from the YAML again, as "从 YAML 重建图谱" does, so a claim marked
  superseded in the demo is active again after the app restarts (a deploy that changes code, a VM reboot).
- Every visitor shares one state: the three personas, their conversation logs, and the demo console's regenerate,
  wipe, supersede and rebuild. The login is one shared password: pages redirect to `/login` and API calls get 401
  until it is entered; a session lasts 7 days; 10 wrong tries from one address within 15 minutes lock that address
  out for the rest of the window. To change the password, delete the `DEMO_PASSWORD_HASH` and `DEMO_SESSION_SECRET` lines from `.env`, run
  the command above with the new password and deploy again.
- In LLM mode each question goes to DeepSeek with the retrieved evidence and the persona's features, and each
  answer is billed. Offline mode sends nothing out.
- Memory, measured locally on arm64 Docker Desktop after a dozen questions and a rebuild: Neo4j about 660 MiB
  resident, mostly the JVM outside its heap; the app about 110 MiB. The VM is amd64, so expect close, not equal.
  File cache charged to the Neo4j container can fill the rest of its 1 GiB cap; the kernel reclaims it when memory
  runs short.
- Docker keeps at most 3 × 10 MB of logs per container. `restart: unless-stopped` brings both containers back after
  a VM reboot, unless you stopped them.
