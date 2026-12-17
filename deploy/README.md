# Server deployment

The production server is an Oracle Cloud free VM: Ubuntu 26.04, 2 vCPU, **1 GB RAM**, a 4 GB
swapfile on a network block volume. Everything here is a copy of what runs there, so the server can
be rebuilt from the repository. Why it is set up this way:
[decisions 22 to 24 and 32](../docs/DECISIONS.md#32-the-server-is-tuned-for-1-gb-of-ram).

| File in `deploy/` | Goes to | What it does |
|---|---|---|
| `systemd/nse-api.service` | `/etc/systemd/system/` | The read-only API (uvicorn on 127.0.0.1:8000, user `nse`, one worker). No MySQL needed. |
| `systemd/nse-api.service.d/override.conf` | `/etc/systemd/system/nse-api.service.d/` | 10 s stop limit; memory: protected up to 150 MB, slowed above 400 MB, restarted at 650 MB (decision 32). |
| `systemd/nse-nightly.service`, `nse-nightly.timer` | `/etc/systemd/system/` | `scripts/nightly_update.sh` at 23:59 IST. |
| `systemd/nse-nightly.service.d/override.conf` | `/etc/systemd/system/nse-nightly.service.d/` | Lower CPU and disk priority than the live site; no memory cap (it peaks near 700 MB). |
| `system/zram-generator.conf` | `/etc/systemd/zram-generator.conf` | 475 MB of compressed swap in RAM (lz4, about 4:1), used before the swapfile. |
| `system/99-nse-memory.conf` | `/etc/sysctl.d/` | Swap settings that suit zram. |
| `mysql/zz-nse.cnf` | `/etc/mysql/mysql.conf.d/` | 64 MB buffer pool, no binary log, 20 connections, 10-minute `net_write_timeout`. |
| `nginx/site.conf.example` | `/etc/nginx/sites-available/` (edit first) | HTTPS, the login (HTTP Basic auth, everything except `/robots.txt`), rate limits, the routes (`/api/` to the API, the built app from `/srv/nse-web/current`) and the gzip lines for `nginx.conf`. |
| `nginx/cloudflare-real-ip.conf` | `/etc/nginx/cloudflare-real-ip.conf` | Cloudflare's address ranges and `real_ip_header CF-Connecting-IP`, included by the site file, so rate limits count each visitor. |
| `../scripts/deploy_web.sh` | run from the repository | Installs a built `web/dist` as a release under `/srv/nse-web/releases/` and switches `current`. |
| `../scripts/smoke_api.py` | run from the repository | Calls every kind of API endpoint once and prints status, size and time. |

No secrets are kept here: passwords and alert tokens live only in the server's `.env`.

## Rebuild the server (as `ubuntu`, with sudo)

1. Packages and swap: MySQL 8.4, nginx, Python 3.14 with venv, `systemd-zram-generator`; a 4 GB
   `/swapfile` in `/etc/fstab`.
2. User and code: `sudo adduser --disabled-password nse`, then as `nse`: clone the repository to
   `/home/nse/nse-screener`, `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`,
   write `.env` (see `.env.example`), `alembic upgrade head`, restore the newest backup from
   `~/nse-backups`.
3. Configuration files, from the repository folder:

   ```bash
   sudo cp deploy/systemd/*.service deploy/systemd/*.timer /etc/systemd/system/
   sudo cp -r deploy/systemd/nse-api.service.d deploy/systemd/nse-nightly.service.d /etc/systemd/system/
   sudo cp deploy/system/zram-generator.conf /etc/systemd/
   sudo cp deploy/system/99-nse-memory.conf /etc/sysctl.d/
   sudo cp deploy/mysql/zz-nse.cnf /etc/mysql/mysql.conf.d/
   sudo systemctl daemon-reload && sudo sysctl --system
   sudo systemctl start systemd-zram-setup@zram0
   sudo systemctl restart mysql
   sudo systemctl enable --now nse-nightly.timer
   ```

4. The API: start it first without enabling it, look at it, then enable it.

   ```bash
   sudo systemctl start nse-api
   curl -s 127.0.0.1:8000/api/health
   python scripts/smoke_api.py http://127.0.0.1:8000
   systemctl show nse-api -p MemoryCurrent -p MemoryPeak
   sudo systemctl enable nse-api
   ```

5. The login (the password is typed at the prompt, never on the command line, in the repository or
   in a chat). Install `apache2-utils` first if `which htpasswd` finds nothing.

   ```bash
   sudo htpasswd -B -c /etc/nginx/.htpasswd-nse <user>
   sudo chgrp www-data /etc/nginx/.htpasswd-nse
   sudo chmod 640 /etc/nginx/.htpasswd-nse
   ```

6. The built app, then nginx (see "Deploy the web app" below for the first command): adapt
   `nginx/site.conf.example`, turn on the gzip lines in `/etc/nginx/nginx.conf`. First keep a copy
   of the old site file (use its real name for `<name>`) **outside** `sites-available`: Ubuntu's
   `nginx.conf` here includes `sites-available/*`, so a `.bak` file in that folder loads as a second
   site and `nginx -t` fails on the duplicate `default_server`. Then edit, test and reload:

   ```bash
   sudo cp /etc/nginx/sites-available/<name> /etc/nginx/<name>.site.bak
   sudo nginx -t && sudo systemctl reload nginx
   ```

   To go back to the old site file: `sudo cp /etc/nginx/<name>.site.bak
   /etc/nginx/sites-available/<name> && sudo nginx -t && sudo systemctl reload nginx`.

## Deploy a merged pull request

Run as `ubuntu` when the nightly job is not running (`systemctl list-units 'nse*'` shows
`nse-nightly.service` only while it runs). Not between 17:55 and 19:00 UTC.

Pull the code, then install requirements when `requirements.txt` changed:

```bash
sudo -u nse git -C /home/nse/nse-screener pull --ff-only origin main
```

To roll back: `git checkout <previous commit>` in the same folder and restart the API.

The API, after that `git pull`:

```bash
free -m
sudo -u nse /home/nse/nse-screener/.venv/bin/pip install -r /home/nse/nse-screener/requirements.txt   # only if it changed
sudo systemctl restart nse-api
python scripts/smoke_api.py http://127.0.0.1:8000
```

The API is down for about 3 s. A scan that was running is lost (the page shows an error and the
user runs it again).

### Deploy the web app

The built app (`web/dist`) comes from CI: the `web` job uploads it as the artifact `web-dist`
(kept 14 days). Node is not installed on the server by design. Find the run of the merged commit
and download its artifact (as `ubuntu`, with `gh` logged in, or on a laptop and copy the folder):

```bash
gh run list --branch main --workflow "Python application" --limit 5
gh run download <run-id> -n web-dist -D /tmp/web-dist
bash scripts/deploy_web.sh --dry-run /tmp/web-dist
sudo bash scripts/deploy_web.sh /tmp/web-dist
```

The script refuses a folder without `index.html` or `assets/`, installs it as a new release,
switches `current` in one atomic step (no nginx reload) and keeps the newest 3 releases. It prints
the previous release and the one-line rollback command: paste that line to go back.

It refuses a symlink inside the input (a symlinked input folder itself is followed to the real one)
and a second deploy at the same time, and it never prunes the live or the previous release. It
needs `flock` (package `util-linux`).

Name a release with `--name` (for example a short commit id you read from the
workflow run: `sudo bash scripts/deploy_web.sh --name 1a2b3c4 /tmp/web-dist`); the default is the
folder or zip name. Set `NSE_WEB_ROOT` to use another folder than `/srv/nse-web`.

A browser tab that stayed open across a web deploy can get a 404 for a lazy chunk (the old hashed
file is gone once a release is pruned) until it is reloaded.

Paste only commands into the terminal, never a copied terminal session: bash runs every pasted line.

## Run a backtest on the server

The backtest pages and routes arrive with a normal deploy (pull the code, restart `nse-api`,
install the web build, see "Deploy a merged pull request"). A backtest itself is run by hand, one
at a time, as the `nse` user. Do not start one between 17:55 and 19:00 UTC (the nightly job, 18:29
UTC) or after 17:30 UTC; check `free -m` first (`available` should be at least 350 MB), and stop if
it is not.

1. **Build the ten-year price file once** (slow; the nightly job does not do this). It reads
   `daily_prices` a batch of stocks at a time and writes `data/processed/backtest_prices.parquet`
   (and `backtest_prices.meta.json`); the build also needs disk for temporary parts about as large
   as the final file. Note the time, the size and the memory peak:

   ```bash
   sudo -u nse bash -c 'cd /home/nse/nse-screener && /usr/bin/time -v .venv/bin/python run_pipeline.py --backtest-prices' 2>&1 | grep -E "Elapsed|Maximum resident|Backtest price file"
   ls -lh /home/nse/nse-screener/data/processed/backtest_prices.parquet
   ```

   "Maximum resident set size" is in kilobytes. If it is above about 450,000 (450 MB), stop and
   report it: the first thing to change is `CACHE_BUILD_BATCH_SYMBOLS`. Run it again after a big
   corporate-action fix.

2. **Run one strategy.** `<id>` is a library file name without `.json` (`swing_momentum_2r`,
   `rsi_momentum_trail`, `swing_volume_atr_trail`) or a path to a strategy file. Options:
   `--start` and `--end` (dates; default from day 253 of the data to the newest day), `--capital`
   (default 500000), `--series EQ,BE` (default every series) and `--stcg`:

   ```bash
   sudo -u nse bash -c 'cd /home/nse/nse-screener && /usr/bin/time -v .venv/bin/python -m src.backtest.cli run swing_momentum_2r' 2>&1 | grep -E "Elapsed|Maximum resident|^run |^period|^trades|^total return|^net profit|^signals|^dividends|^survivorship|^error"
   ```

   Stop and report if the run takes more than 30 minutes or the peak is above 450 MB: the first fix
   is the candidate pass (`src/backtest/candidates.py`), not the portfolio loop. A condition that
   matches almost every stock-day stops by itself with "matches too often".

3. **Look at it.** `python -m src.backtest.cli list` and `show <run id>` print the saved runs (as
   `nse`, in the project folder), and the web app shows them under Backtests. Runs are folders
   under `/home/nse/nse-screener/data/backtests/<run id>/` (`run.json`, `trades.parquet`,
   `equity.parquet`); the API only reads them. To drop a run, delete its folder.

4. **Judge the numbers before anyone relies on them.** Every run is survivorship-biased, so it
   looks better than the real thing would have. Check that the trade count is believable for the
   strategy, that price return and total return differ by about the dividends, that the signals not
   traded (`already_open`, `slots_full`, `heat_limit`, `no_cash`) are not most of the signals, that
   `dividends_unparsed` is small, and open a few trades in the stock drawer to see the entry and
   exit against the chart. Record the time, memory, signal and trade counts in the pull request or
   the roadmap.

## Smoke test

Calls `/api/health`, `/api/meta`, `/api/scans`, `/api/catalog`, `/api/conditions/check`, a library
scan, a stock, an explain and a made-up symbol (404), and prints status, bytes and seconds. It exits
1 on anything unexpected. A 429 (another scan is running) is retried after `Retry-After`, up to 6
times.

```bash
python scripts/smoke_api.py http://127.0.0.1:8000 --symbol RELIANCE
```

On localhost there is no login: run `unset NSE_BASIC_AUTH` first if it is set in that shell, or the
script will expect a 401 from `/api/health` without credentials and fail.

Through nginx (with the login), put the credentials in the environment, never in the command. Type
the password at the prompt:

```bash
read -r -p "user: " U && read -r -s -p "password: " W && echo && export NSE_BASIC_AUTH="$U:$W"
python scripts/smoke_api.py https://scanner.example.com
unset NSE_BASIC_AUTH U W
```

With the login set it also checks that `/api/health` without it answers 401. With a login set the address must be `https://` or on this machine, and a redirect is a failure (the login is never forwarded). A call that gets no answer is listed in the problems at the end instead of a traceback.

## Rotate the password

```bash
sudo htpasswd -B /etc/nginx/.htpasswd-nse <user>
```

It asks twice; nginx reads the file on every request, so no reload is needed. To add a second
person use another `<user>` (without `-c`: `-c` starts a new file and removes everyone else). If you
are locked out, reset it over SSH with the same command.

## Streamlit is removed

The Streamlit page (`nse-dashboard`, `/classic/`) was removed from the repository and the server
([decision 37](../docs/DECISIONS.md)). On a server that still has it, as `ubuntu`, not between 17:55
and 19:00 UTC:

```bash
sudo systemctl disable --now nse-dashboard
sudo rm -rf /etc/systemd/system/nse-dashboard.service /etc/systemd/system/nse-dashboard.service.d
sudo systemctl daemon-reload
```

Then edit `/etc/nginx/sites-available/rush`: delete the `location = /classic` and `location /classic/`
blocks (the new `nginx/site.conf.example` has none), run `sudo nginx -t`, then
`sudo systemctl reload nginx`. Finally, in the project folder, `sudo -u nse git pull --ff-only origin main`
and `sudo -u nse .venv/bin/pip uninstall -y streamlit plotly`.

## Real visitor addresses behind Cloudflare

Behind Cloudflare nginx sees only Cloudflare's addresses, so every visitor shares one rate-limit
counter. `nginx/cloudflare-real-ip.conf` fixes that: nginx reads `CF-Connecting-IP`, and only from
requests that come from Cloudflare's published ranges (anyone else keeps their own address).
On a server behind Cloudflare, as `ubuntu`:

```bash
sudo cp deploy/nginx/cloudflare-real-ip.conf /etc/nginx/cloudflare-real-ip.conf
```

Add this line inside the HTTPS `server` block of `/etc/nginx/sites-available/<name>` (the example
has it, before the login lines), then `sudo nginx -t && sudo systemctl reload nginx`:

```
include /etc/nginx/cloudflare-real-ip.conf;
```

To check it, open the site from your phone's mobile data and from your laptop, and look at the
newest lines of `sudo tail /var/log/nginx/access.log`: each should show its own address, not a
Cloudflare one (`104.x`, `172.x`, `162.x`). Without Cloudflare in front, leave the line out.
The ranges change rarely: compare the file with https://www.cloudflare.com/ips-v4 and
https://www.cloudflare.com/ips-v6 now and then. To go back: delete the `include` line and reload.

## Check the server

```bash
systemctl is-active nse-api mysql nginx nse-nightly.timer   # all "active"
swapon --show && zramctl                                          # zram0 (prio 100) and /swapfile
systemctl show nse-api -p MemoryCurrent -p MemoryPeak
journalctl -u nse-nightly --since yesterday | grep Consumed       # the last run's time and memory peak
```

## Undo a memory setting

Each file says how in its first lines. In short: delete the file, `sudo systemctl daemon-reload`,
and restart the service it belongs to (MySQL: put back the 128M line). zram and sysctl settings
are gone after a reboot once their files are deleted.
