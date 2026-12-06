# Railway Desktop Pro

Private **Ubuntu 24.04 XFCE desktop** and **Chromium remote browser** templates for Railway. Ubuntu uses a pinned Accetto Ubuntu/noVNC image; Chromium uses a pinned Debian base and its maintained security repository with a small process supervisor compatible with Railway's own PID 1.

Each template has one service and a persistent `/config` home. It generates a unique strong web password, exposes one authenticated HTTP port through Railway HTTPS, and includes daily and weekly volume backup schedules in the template configuration.

## Start

The repository contains `ubuntu/` and `chromium/`. Select the corresponding Railway service Root Directory and use its Dockerfile, without an extra Start Command.

- HTTP target port and `PORT`: `3000`.
- Login: `CUSTOM_USER=admin` and the generated `PASSWORD` from Railway Variables. Minimum 16 characters.
- Resolution: `VNC_RESOLUTION=1440x900`, configurable between 800x600 and 2560x1440.
- Volume: `/config`, used as the unprivileged `headless` user's entire home.
- Ubuntu Railway Healthcheck Path: `/healthz`, with a 600-second timeout. A deployment is ready only when the actual desktop is ready.
- Open the generated HTTPS domain; the noVNC client connects automatically. It supports keyboard, pointer, remote resize and clipboard text.
- Files downloaded or saved to `/config/Downloads` can also be downloaded through the authenticated `/files/` URL.
- Chromium starts with an example page. Its profile, bookmarks and history live in `/config/.config/chromium`.

## Architecture and checks

The supervisor starts TigerVNC, XFCE, noVNC/websockify and nginx. Browser and desktop processes run as `headless` (UID 1001); the initialization/proxy process starts as root. `headless` can use sudo with the generated web password, useful for temporary administration.

Only nginx listens publicly. VNC, its WebSocket relay and the health server bind to loopback. The local VNC hop has no second password; all public desktop, WebSocket, static client and download requests are protected by nginx HTTP Basic authentication with a salted password hash. Do not expose extra VNC/TCP ports.

The anonymous `/healthz` route returns only readiness, and checks the actual X display, required child processes, XFCE session and internal VNC/WebSocket ports. It returns 503 when the desktop is not ready. A stopped required process ends the container so Railway can restart it. SIGTERM is forwarded to process groups to allow profiles to close before redeploy.

Ubuntu checks the private listening sockets through Linux procfs without opening a VNC connection on each health poll. Its CPU-only VNC display explicitly disables DRI3 GPU probing. Notifications and file thumbnails are installed; the image's default XFCE panel excludes missing plugins and the physical battery indicator. These defaults apply to new profiles and never rewrite an existing `/config` profile. Ordinary XFCE notices about unavailable system power-management services can still appear in this container; diagnostic warnings are not globally hidden.

Chromium uses `--disable-dev-shm-usage` for the small container shared-memory filesystem, CPU rendering, and `--no-sandbox` because the container runtime does not provide its normal desktop sandbox prerequisites. This is a private, single-session workstation; do not share access with untrusted users. There is no public browser automation/debugging API.

## Persistence and limits

Only data under `/config` survives a restart or redeploy: files, downloads, desktop settings and browser profile. Applications installed in the container's system filesystem are ephemeral; add permanent packages in the Dockerfile. First startup copies only missing home folders from the image and does not overwrite an existing profile.

This is a desktop container, not a full VM or systemd server. Sessions are shared by clients using the same login. GPU, audio/video conferencing and independent multi-user sessions are not part of these templates. Allow about 1–2 GB RAM for ordinary use; browser tabs can require more. Normal Railway usage and backup billing apply.

Ubuntu shows a diagnostic page when the service has less than 500 MB of RAM, the `/config` volume is missing or read-only, or it has less than 32 MiB free. The service rechecks every 15 seconds and starts the desktop if resources become available. The `/healthz` endpoint reports HTTP 503 while the desktop is unavailable. If the issue persists for 10 minutes, startup fails with exit code 1 so Railway can report the failure and apply its restart policy. A requested shutdown still exits cleanly. Adjust the resources, then restart the deployment in Railway. Logging out of XFCE starts a fresh desktop session inside the same container.

Use the Railway volume backup controls to restore data; changing or deleting the volume discards its files. Review image updates and back up before upgrading. Immutable image digests keep a tested upstream version reproducible; package installation during the build still receives Ubuntu repository updates.

## Sources and license

- [Accetto Ubuntu/XFCE/noVNC source](https://github.com/accetto/ubuntu-vnc-xfce-g3)
- [TigerVNC](https://tigervnc.org/)
- [noVNC](https://github.com/novnc/noVNC)

Community packaging, not affiliated with Canonical, Google, Railway or Accetto. Upstream components retain their respective licenses; this repository's wrapper and documentation are MIT licensed.

## Optional serverless workstations

For an on-demand validation/workstation service, enable Railway Serverless and redeploy so the setting applies to the actual container. For Chromium, also set `SERVERLESS_FRIENDLY=true` to suppress browser housekeeping traffic, component updates and browser-account sync. Normal page loading remains available. This option is off by default and does not change other deployed services.

Close the noVNC tab to allow inactivity. Open pages that make background requests can still prevent sleep. Railway normally sleeps an idle service after 5–10 minutes without outbound traffic; reconnecting wakes it and can involve a cold start. Keep files and profiles under `/config`; save work before leaving an on-demand desktop. Storage and backups remain billable while compute sleeps.

With `SERVERLESS_FRIENDLY=true`, Chromium web push notifications and Google Cloud Messaging are disabled to avoid recurring registration traffic. Normal page browsing remains available; keep this option off if you need push notifications.

The optional serverless mode also disables Chrome Optimization Guide hints and prediction-model downloads, which can otherwise repeatedly fetch models while the browser is idle.
