# Homelab Docker Deployment Guide

Run Clash Rekt Bot headless alongside a containerized Android instance on a Linux homelab host. Both ADB (`5555`) and the web dashboard (`8765`) bind strictly to `127.0.0.1` on the host and are accessed remotely over SSH tunnels.

---

## 1. Host Prerequisites (`binder_linux` Kernel Module)

ReDroid requires kernel Binder support (`binder_linux`) and DRI/GPU access (`/dev/dri`).

On Debian/Ubuntu hosts, install the kernel extra modules package if `binder_linux` is not already present, then load it:

```bash
sudo apt-get update && sudo apt-get install -y "linux-modules-extra-$(uname -r)"
sudo modprobe binder_linux devices="binder,hwbinder,vndbinder"
```

Persist across reboots:

```bash
echo "binder_linux" | sudo tee /etc/modules-load.d/redroid.conf
echo 'options binder_linux devices="binder,hwbinder,vndbinder"' | sudo tee /etc/modprobe.d/redroid.conf
```

Verify the devices exist:

```bash
ls -l /dev/binder /dev/hwbinder /dev/vndbinder /dev/dri
```

---

## 2. ReDroid Image Notes (`libhoudini` + GApps)

Clash of Clans requires:
- **ARM translation (`libhoudini`)** on `x86_64` hosts (the Android APK ships ARM native libraries).
- **Google Play Services / Play Store (`GApps`)** so Clash of Clans can install/update and sign in via Supercell ID / Google Play.

Stock `redroid/redroid` tags do not include `libhoudini` or `GApps`. Build or select a pinned ReDroid image that layers both, then set `REDROID_IMAGE` in `docker/.env`.

The Compose file passes the bot's required `1600x900` reference geometry to ReDroid:

- `androidboot.redroid_width=1600`
- `androidboot.redroid_height=900`
- `androidboot.redroid_dpi=300`
- `androidboot.redroid_gpu_mode=host`

---

## 3. Configure and Start the Stack

1. Copy the example environment file and set your pinned `REDROID_IMAGE`:

   ```bash
   cp docker/.env.example docker/.env
   ```

2. Create the persistent host directories and assign ownership to UID `1000` (the non-root `bot` user in `docker/Dockerfile.bot`):

   ```bash
   mkdir -p docker/data/redroid docker/data/bot/profiles docker/data/bot/logs
   sudo chown -R 1000:1000 docker/data/bot
   ```

3. Seed `docker/data/bot/profiles/config.json` before first launch (or edit it and restart `crb-bot`):

   ```json
   {
     "EMULATOR_IP": "redroid",
     "EMULATOR_PORT": "5555",
     "SMART_WEB_LAN": true,
     "SMART_WEB_PASSWORD": "change-this-to-a-strong-password"
   }
   ```

   > **Why `SMART_WEB_LAN` is `true`:** Inside the `bot` container, `webdash.py` binds to `127.0.0.1` by default, which is unreachable across Docker's container network bridge. Setting `SMART_WEB_LAN: true` with a non-empty `SMART_WEB_PASSWORD` makes `webdash.py` listen on `0.0.0.0:8765` inside the container while `docker/docker-compose.homelab.yml` keeps the host port mapped strictly to `127.0.0.1:8765`.

4. Build and start both containers:

   ```bash
   docker compose -f docker/docker-compose.homelab.yml up -d --build
   ```

---

## 4. Verify Android Frame Rendering (`adb exec-out screencap -p`)

Confirm on the host that ReDroid boots, responds over ADB, and renders a non-black `1600x900` frame:

```bash
adb connect 127.0.0.1:5555
adb -s 127.0.0.1:5555 exec-out screencap -p > /tmp/screen.png
python3 -c '
from PIL import Image, ImageStat
im = Image.open("/tmp/screen.png").convert("RGB")
assert im.size == (1600, 900), f"unexpected size: {im.size}"
mean = sum(ImageStat.Stat(im).mean) / 3.0
assert mean > 5.0, f"frame looks black (mean={mean:.2f})"
print(f"OK: {im.size}, mean_luma={mean:.2f}")
'
```

---

## 5. One-Time Play Store & Supercell ID Login via `scrcpy` SSH Tunnel

From your workstation (where `adb` and `scrcpy` are installed), forward ADB over SSH without exposing port `5555` to the network:

```bash
ssh -N -L 5555:127.0.0.1:5555 user@homelab-host
```

In a second terminal on your workstation:

```bash
adb connect 127.0.0.1:5555
scrcpy -s 127.0.0.1:5555
```

Use the `scrcpy` window to sign in to Google Play Store, install/launch Clash of Clans, complete initial game asset downloads, and log in with Supercell ID. Close `scrcpy` and the SSH tunnel once the village loads cleanly.

---

## 6. Access the Headless Web Dashboard Over SSH

Forward port `8765` from your workstation:

```bash
ssh -N -L 8765:127.0.0.1:8765 user@homelab-host
```

Then open in your local browser:

```text
http://127.0.0.1:8765/?t=<SMART_WEB_PASSWORD>
```

---

## 7. Backup & Rollback

In-app self-updates are disabled in Docker (`CRB_DISABLE_UPDATER=1`), so upgrades and rollbacks are driven entirely through container rebuilds and volume snapshots.

### Backup

Stop the stack first so Android `/data` and bot profile files are quiescent:

```bash
docker compose -f docker/docker-compose.homelab.yml down
tar -czf "crb-homelab-backup-$(date +%F).tar.gz" \
  docker/data/redroid \
  docker/data/bot/profiles \
  docker/.env
docker compose -f docker/docker-compose.homelab.yml up -d
```

### Rollback

1. Stop the stack: `docker compose -f docker/docker-compose.homelab.yml down`
2. Restore the snapshot: `tar -xzf crb-homelab-backup-YYYY-MM-DD.tar.gz`
3. Check out the previous known-good git commit or re-tag the previous `clash-rekt-bot` image, then rebuild and start:
   ```bash
   docker compose -f docker/docker-compose.homelab.yml up -d --build
   ```

---

## 8. KVM Fallback (`budtmo/docker-android`)

If your homelab kernel cannot load `binder_linux` or ReDroid fails to render Clash of Clans on your GPU, you can swap the `redroid` service for a KVM-backed Android emulator using `budtmo/docker-android` (requires hardware virtualization and `/dev/kvm`):

1. Verify `/dev/kvm` is available on the host:

   ```bash
   ls -l /dev/kvm
   ```

2. Replace the `redroid` service in a local override file (e.g. `docker/docker-compose.kvm.yml`) and point `CRB_EMULATOR_HOST=android-kvm`:

   ```yaml
   services:
     android-kvm:
       image: budtmo/docker-android:emulator_13.0
       container_name: crb-android-kvm
       restart: unless-stopped
       privileged: true
       mem_limit: 4g
       devices:
         - /dev/kvm:/dev/kvm
       ports:
         - "127.0.0.1:5555:5555"
       environment:
         EMULATOR_DEVICE: "Samsung Galaxy S10"
         WEB_VNC: "false"
         APPIUM: "false"
         EMULATOR_ARGS: "-no-window -gpu swiftshader_indirect -skin 1600x900"
       volumes:
         - ./data/android-kvm:/home/androidusr
       networks:
         - botnet

     bot:
       depends_on:
         - android-kvm
       environment:
         CRB_EMULATOR_HOST: android-kvm
         CRB_EMULATOR_PORT: "5555"
   ```

   After starting with `docker compose -f docker/docker-compose.homelab.yml -f docker/docker-compose.kvm.yml up -d`, verify `1600x900` rendering with `adb exec-out screencap -p` as shown in Section 4.
