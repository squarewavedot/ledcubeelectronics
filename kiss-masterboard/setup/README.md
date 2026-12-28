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
| `91-cube-iio-sysfs.rules` | `/etc/udev/rules.d/` |

The overlay's `mount-matrix` is not used by libcube 3.2.0.
