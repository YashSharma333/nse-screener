# Server deployment

The production server is an Oracle Cloud free VM: Ubuntu 26.04, 2 vCPU, **1 GB RAM**, a 4 GB
swapfile on a network block volume. Everything here is a copy of what runs there, so the server can
be rebuilt from the repository. Why it is set up this way:
[decisions 22 to 24 and 32](../docs/DECISIONS.md#32-the-server-is-tuned-for-1-gb-of-ram).

| File in `deploy/` | Goes to | What it does |
|---|---|---|
| `systemd/nse-dashboard.service` | `/etc/systemd/system/` | The scanner page (Streamlit on 127.0.0.1:8501, user `nse`). |
| `systemd/nse-dashboard.service.d/override.conf` | `/etc/systemd/system/nse-dashboard.service.d/` | 10 s stop limit (shorter restarts); memory: protected up to 150 MB, slowed above 400 MB, restarted at 650 MB. |
| `systemd/nse-nightly.service`, `nse-nightly.timer` | `/etc/systemd/system/` | `scripts/nightly_update.sh` at 23:59 IST. |
| `systemd/nse-nightly.service.d/override.conf` | `/etc/systemd/system/nse-nightly.service.d/` | Lower CPU and disk priority than the page; no memory cap (it peaks near 700 MB). |
| `system/zram-generator.conf` | `/etc/systemd/zram-generator.conf` | 475 MB of compressed swap in RAM (lz4, about 4:1), used before the swapfile. |
| `system/99-nse-memory.conf` | `/etc/sysctl.d/` | Swap settings that suit zram. |
| `mysql/zz-nse.cnf` | `/etc/mysql/mysql.conf.d/` | 64 MB buffer pool, no binary log, 20 connections, 10-minute `net_write_timeout`. |
| `nginx/site.conf.example` | `/etc/nginx/sites-available/` (edit first) | HTTPS proxy to the page; the gzip lines for `nginx.conf`. |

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
   sudo cp -r deploy/systemd/nse-dashboard.service.d deploy/systemd/nse-nightly.service.d /etc/systemd/system/
   sudo cp deploy/system/zram-generator.conf /etc/systemd/
   sudo cp deploy/system/99-nse-memory.conf /etc/sysctl.d/
   sudo cp deploy/mysql/zz-nse.cnf /etc/mysql/mysql.conf.d/
   sudo systemctl daemon-reload && sudo sysctl --system
   sudo systemctl start systemd-zram-setup@zram0
   sudo systemctl restart mysql
   sudo systemctl enable --now nse-dashboard nse-nightly.timer
   ```

4. nginx: adapt `nginx/site.conf.example`, turn on the gzip lines in `/etc/nginx/nginx.conf`, then
   `sudo nginx -t && sudo systemctl reload nginx`.

## Deploy a merged pull request

Run as `ubuntu` when the nightly job is not running (`systemctl list-units 'nse*'` shows
`nse-nightly.service` only while it runs):

```bash
sudo -u nse git -C /home/nse/nse-screener pull --ff-only origin main
sudo systemctl restart nse-dashboard
```

The page is down for about 15 s while Streamlit restarts. Run `pip install -r requirements.txt` in
the venv first when `requirements.txt` changed. To roll back: `git checkout <previous commit>` in the
same folder and restart. Paste only commands into the terminal, never a copied terminal session: bash
runs every pasted line.

## Check the server

```bash
systemctl is-active nse-dashboard mysql nginx nse-nightly.timer   # all "active"
swapon --show && zramctl                                          # zram0 (prio 100) and /swapfile
systemctl show nse-dashboard -p MemoryCurrent -p MemoryPeak
journalctl -u nse-nightly --since yesterday | grep Consumed       # the last run's time and memory peak
```

## Undo a memory setting

Each file says how in its first lines. In short: delete the file, `sudo systemctl daemon-reload`,
and restart the service it belongs to (MySQL: put back the 128M line). zram and sysctl settings
are gone after a reboot once their files are deleted.
