# Cube setup for the KiSS masterboard

## IMU mounting

The LSM6DS3 sits turned on this board (45° around the cube's vertical axis). Needs libcube 3.2.0 or newer, which reads the mounting from `/etc/cube/system.toml`:

```toml
[imu]
xy_rotation_deg = -90.0
xz_rotation_deg = 0.0
yz_rotation_deg = 315.0
```

Apply it on the cube with `./set-imu-mounting`, then restart the running apps. Check with the IMU Test app: the green dot stays at the bottom, and the bubble moves towards the edge you lift.

## Sensor setup

| File | Goes to |
|---|---|
| `cube-lsm6ds3.dts` | compile with `dtc -@` to `/boot/firmware/overlays/cube-lsm6ds3.dtbo`, `dtoverlay=cube-lsm6ds3` in `config.txt` |
| `91-cube-iio-sysfs.rules` | `/etc/udev/rules.d/` for the legacy sysfs reader |

The overlay's `mount-matrix` is not used by libcube 3.2.0.

## Buffered IMU sampling

The LSM6DS3 exposes two IIO devices, one for acceleration and one for angular
velocity. Reading their `*_raw` sysfs attributes powers up the sensor and waits
3–4 sample periods for each axis. At a 416 Hz output data rate on the cube, the
legacy path took a median of 36.5 ms for acceleration and 73.8 ms for all six
axes. Buffered mode keeps both sensors enabled and reads each three-axis vector
in a single transfer.

Install SDK builds with buffered IMU support first. The C++ apps load the updated
`libcube2` shared library when restarted. Rebuild Rust apps and `python3-ledcube`
against the updated cubekit. For a development build with sibling checkouts,
add this override to the consuming project's `Cargo.toml` in the build tree
before packaging:

```toml
[patch.crates-io]
cubekit = { path = "../cubekit" }
```

The sampler uses Python 3 and the kernel's
`iio-trig-hrtimer` module, both available on Raspberry Pi OS on the tested cube.
From this directory on the cube, run:

```sh
sudo install -D -m 0755 cube-imu-sampler /usr/local/libexec/cube-imu-sampler
sudo install -D -m 0644 cube-imu.service /etc/systemd/system/cube-imu.service
sudo systemctl daemon-reload
sudo systemctl enable --now cube-imu.service
sudo -u cube-app cat /run/cube-imu/latest
```

The service selects both channels from the same LSM6DS3, configures the sensor
output data rate to 416 Hz, and sets up a shared 220 Hz software trigger. The
software trigger works with the existing overlay. The SDKs take the latest
sample at the app's own frame rate. With the I²C bus at 100 kHz, the test cube
delivered 208 paired snapshots per second with a median sample age of 2.4 ms
(4.0 ms at the 95th percentile). The median C++ acceleration-plus-gyro lookup
took 0.11 ms.

The snapshot is atomically replaced and contains one line of space-separated
ASCII values:

```text
unix_timestamp_ns accel_x accel_y accel_z gyro_x gyro_y gyro_z
```

The timestamp is the older of the paired IIO scan timestamps. Acceleration is
specific force in m/s² and gyro is in rad/s, both in sensor axes. The SDKs reject
snapshots older than 100 ms and apply the existing `[imu]` mounting correction.

Use `journalctl -u cube-imu.service -b` to check startup and sampling errors. For
programs that need direct `*_raw` access, stop the sampler with
`sudo systemctl stop cube-imu.service`. Linux reserves those channels for the
buffers while the service runs. Stopping it releases both buffers and removes
the snapshot. To revert after reboot as well, use
`sudo systemctl disable --now cube-imu.service`.
