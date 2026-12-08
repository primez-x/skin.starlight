#!/usr/bin/env python3
"""Ray-trace the Starlight event horizon and render the cosmic master art.

This is an offline development tool. It needs NumPy and Pillow. The output
is committed master art under ``tools/art`` in each add-on, so the shipped
texture builders stay Pillow-only and byte-deterministic.

Physics, in units of the hole mass (M = 1, horizon r = 2, photon ring b = 3 sqrt 3):
- Light paths follow the Schwarzschild orbit equation u'' = 3u^2 - u (u = 1/r).
  The path depends only on the impact parameter b, so one table of u(b, phi)
  serves every pixel. A pixel's orbital plane holds the line of sight and the
  pixel direction; the disk plane crosses that plane every pi radians.
- The thin disk spans the innermost stable orbit (r = 6) to about r = 17. Each
  crossing adds emission front to back with partial opacity, so the near disk
  covers the shadow and the lensed far disk arches over the top and under the
  bottom. Higher crossings form the photon ring.
- Disk light has the Shakura-Sunyaev profile, sheared turbulence, Doppler
  beaming and gravitational redshift: 1 + z = (1 + r^-1.5 x sin i) / sqrt(1 - 3/r).
- Escaped rays sample a background through the strong-field deflection angle.

Every stage works in linear light. Downsampling averages linear values. The
8-bit encoder adds seeded triangular dither, so dark glows do not band.
"""

import argparse
from functools import lru_cache
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
BC = 3 * math.sqrt(3)          # critical impact parameter
R_IN, R_OUT = 6.0, 21.0        # disk edges
TURBULENCE = (.85, .10, .35, .5)    # streaks, grain, rings, contrast
SPREAD = 0.5                    # flattens the radial profile so the band reaches further
GOLD_RAMP = (                  # warm event-horizon palette, linear RGB
    (0.00, (0.000, 0.000, 0.000)),
    (0.18, (0.180, 0.040, 0.006)),
    (0.42, (0.720, 0.250, 0.050)),
    (0.66, (1.000, 0.560, 0.200)),
    (0.84, (1.000, 0.820, 0.560)),
    (1.00, (1.000, 0.960, 0.900)),
)


# ---------------------------------------------------------------- utilities

def blur(array, sigma):
    """Gaussian blur with reflected padding through the FFT (any dtype, 2-D or 3-D)."""
    if sigma <= 0:
        return array
    pad = int(math.ceil(3.2 * sigma))
    if array.ndim == 3:
        return np.stack([blur(array[..., c], sigma) for c in range(array.shape[2])], -1)
    padded = np.pad(array, pad, mode='reflect').astype(np.float32)
    fy = np.fft.fftfreq(padded.shape[0])[:, None]
    fx = np.fft.rfftfreq(padded.shape[1])[None, :]
    kernel = np.exp(-2 * (math.pi * sigma) ** 2 * (fx * fx + fy * fy)).astype(np.float32)
    result = np.fft.irfft2(np.fft.rfft2(padded) * kernel, s=padded.shape)
    return result[pad:-pad, pad:-pad].astype(np.float32)


def downsample(array, factor):
    """Average factor x factor blocks of linear values."""
    if factor == 1:
        return array
    h, w = array.shape[0] // factor, array.shape[1] // factor
    shape = (h, factor, w, factor) + array.shape[2:]
    return array[:h * factor, :w * factor].reshape(shape).mean(axis=(1, 3)).astype(np.float32)


def fractal_noise(shape, seed, beta=2.0, stretch=(1.0, 1.0), low=1.5):
    """Periodic 1/f^beta noise, normalised to zero mean and unit deviation.

    ``stretch`` (y, x) elongates features along that axis; ``low`` removes the
    largest wavelengths below that many cycles across the field.
    """
    rng = np.random.default_rng(seed)
    white = rng.standard_normal(shape).astype(np.float32)
    fy = np.fft.fftfreq(shape[0])[:, None] * shape[0] * stretch[0]
    fx = np.fft.rfftfreq(shape[1])[None, :] * shape[1] * stretch[1]
    frequency = np.sqrt(fx * fx + fy * fy)
    filter_ = np.where(frequency > 0, (np.maximum(frequency, low)) ** (-beta / 2), 0).astype(np.float32)
    noise = np.fft.irfft2(np.fft.rfft2(white) * filter_, s=shape).astype(np.float32)
    noise -= noise.mean()
    return noise / (noise.std() + 1e-9)


def sample(image, x, y, wrap_x=False, wrap_y=False):
    """Bilinear sampling of a 2-D or 3-D array at fractional pixel coordinates."""
    h, w = image.shape[:2]
    x0, y0 = np.floor(x), np.floor(y)
    fx, fy = (x - x0).astype(np.float32), (y - y0).astype(np.float32)
    x0, y0 = x0.astype(np.int64), y0.astype(np.int64)

    def index(values, size, wrap):
        return np.mod(values, size) if wrap else np.clip(values, 0, size - 1)

    xa, xb = index(x0, w, wrap_x), index(x0 + 1, w, wrap_x)
    ya, yb = index(y0, h, wrap_y), index(y0 + 1, h, wrap_y)
    if image.ndim == 3:
        fx, fy = fx[..., None], fy[..., None]
    top = image[ya, xa] * (1 - fx) + image[ya, xb] * fx
    bottom = image[yb, xa] * (1 - fx) + image[yb, xb] * fx
    return (top * (1 - fy) + bottom * fy).astype(np.float32)


def smoothstep(low, high, value):
    t = np.clip((value - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


def ramp(value, stops=GOLD_RAMP):
    """Map 0..1 values through a linear colour ramp."""
    value = np.clip(value, 0, 1)
    positions = np.array([s[0] for s in stops], np.float32)
    colours = np.array([s[1] for s in stops], np.float32)
    return np.stack([np.interp(value, positions, colours[:, c]) for c in range(3)], -1).astype(np.float32)


def tonemap(linear, exposure=1.0):
    """Filmic shoulder: keeps highlights smooth and lets hot cores reach white."""
    x = np.maximum(linear * exposure, 0)
    return (1 - np.exp(-x)).astype(np.float32)


def encode(value, seed):
    """Display values 0..1 to 8-bit with seeded triangular dither."""
    rng = np.random.default_rng(seed)
    noise = (rng.random(value.shape, np.float32) - rng.random(value.shape, np.float32))
    return np.clip(np.round(value * 255 + noise), 0, 255).astype(np.uint8)


def to_display(linear):
    """Linear light to the sRGB transfer curve."""
    x = np.clip(linear, 0, 1)
    return np.where(x <= .0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - .055).astype(np.float32)


def rgb_image(linear, seed):
    return Image.fromarray(encode(to_display(linear), seed), 'RGB')


def mask_image(coverage, seed, grey=None):
    """White (or grey) RGB with luminance in alpha, ready for Kodi colordiffuse."""
    alpha = encode(np.clip(coverage, 0, 1), seed)
    if grey is None:
        colour = np.full(alpha.shape, 255, np.uint8)
    else:
        colour = encode(np.clip(grey, 0, 1), seed + 1)
    return Image.fromarray(np.dstack([colour, colour, colour, alpha]), 'RGBA')


# ------------------------------------------------------------ light paths

class Geodesics:
    """u(b, phi) for photons arriving from a distant observer."""

    def __init__(self, count=8192, width=2e-3, b_max=80.0, phi_max=3.2 * math.pi, step=0.002, keep=2):
        self.width = width
        self.t0 = math.asinh((1e-3 - BC) / width)
        self.t1 = math.asinh((b_max - BC) / width)
        t = np.linspace(self.t0, self.t1, count)
        self.dt = (self.t1 - self.t0) / (count - 1)
        b = BC + width * np.sinh(t)
        self.b = b
        self.dphi = step * keep
        columns = int(phi_max / self.dphi) + 2
        table = np.empty((count, columns), np.float32)
        escape = np.full(count, np.nan)
        u = np.zeros(count)
        v = 1 / b
        state = np.zeros(count, np.int8)      # 0 travelling, 1 captured, 2 escaped

        def force(u_):
            return 3 * u_ * u_ - u_

        table[:, 0] = 0
        phi = 0.0
        for column in range(1, columns):
            for _ in range(keep):
                live = state == 0
                k1u, k1v = v, force(u)
                k2u, k2v = v + .5 * step * k1v, force(u + .5 * step * k1u)
                k3u, k3v = v + .5 * step * k2v, force(u + .5 * step * k2u)
                k4u, k4v = v + step * k3v, force(u + step * k3u)
                nu = u + step / 6 * (k1u + 2 * k2u + 2 * k3u + k4u)
                nv = v + step / 6 * (k1v + 2 * k2v + 2 * k3v + k4v)
                out = live & (nu <= 0) & (phi > 0)
                escape[out] = phi + step * u[out] / np.maximum(u[out] - nu[out], 1e-12)
                state[out] = 2
                state[live & (nu >= .5)] = 1
                u = np.where(live, nu, u)
                v = np.where(live, nv, v)
                phi += step
            table[:, column] = np.where(state == 0, u, np.where(state == 1, 1.0, -1.0))
        self.table = table
        self.escape = escape
        self.columns = columns

    def index(self, b):
        return (np.arcsinh((b - BC) / self.width) - self.t0) / self.dt

    def u(self, b_index, phi):
        return sample(self.table, phi / self.dphi, b_index)

    def escape_angle(self, b_index):
        values = np.nan_to_num(self.escape, nan=-1.0).astype(np.float32)
        return np.interp(b_index, np.arange(values.size), values).astype(np.float32)


@lru_cache(maxsize=1)
def geodesics():
    return Geodesics()


# ------------------------------------------------------------ disk texture

@lru_cache(maxsize=4)
def disk_texture(seed=7, turbulence=TURBULENCE):
    """Turbulence in (log radius, azimuth): long sheared streaks with fine grain."""
    shape = (512, 4096)
    streaks = fractal_noise(shape, seed, beta=2.4, stretch=(1.0, 1 / 14), low=2)
    grain = fractal_noise(shape, seed + 1, beta=1.6, stretch=(1.0, 1 / 5), low=6)
    rings = fractal_noise((shape[0], 8), seed + 2, beta=1.2, stretch=(1, 1), low=3)
    rings = np.repeat(rings.mean(axis=1, keepdims=True), shape[1], axis=1)
    field = turbulence[0] * streaks + turbulence[1] * grain + turbulence[2] * rings
    return np.exp(turbulence[3] * field).astype(np.float32)


def disk_emission(r, theta, time=0.0, detail=1.0, seed=7, turbulence=TURBULENCE):
    """Rest-frame disk light at radius r and azimuth theta (radians)."""
    flux = np.where(r > R_IN, (1 - np.sqrt(R_IN / np.maximum(r, R_IN))) / r ** 3, 0)
    flux = flux / 2.63e-4 * np.power(np.maximum(r, R_IN) / R_IN, SPREAD)
    edge = smoothstep(R_IN, R_IN + 0.8, r) * (1 - smoothstep(R_OUT - 6.5, R_OUT, r))
    texture = disk_texture(seed, turbulence)
    rho = (np.log(np.maximum(r, R_IN)) - math.log(R_IN)) / math.log(R_OUT / R_IN)
    omega = np.power(np.maximum(r, R_IN), -1.5)
    # Keplerian shear winds the pattern into trailing spirals as time passes.
    phase = theta + omega * time + 2.2 * np.log(np.maximum(r, R_IN) / R_IN)
    tx = np.mod(phase / (2 * math.pi), 1) * texture.shape[1]
    ty = rho * (texture.shape[0] - 1)
    turbulence = sample(texture, tx, ty, wrap_x=True)
    turbulence = 1 + detail * (turbulence - 1)
    return (flux * edge * turbulence).astype(np.float32), edge.astype(np.float32)


# ------------------------------------------------------------ black hole

def trace(width, height, scale, centre=None, elevation=10.0, roll=8.0, beaming=1.2,
          times=(0.0,), details=(1.0,), lens_strength=16.0, hotspot=None, front=2.0, ring=1.4, chunk=256,
          turbulence=TURBULENCE):
    """Trace one view. Lengths are in hole masses; ``scale`` is pixels per mass.

    Returns a dict of linear float arrays:
      ``emission[k]``  disk light for (times[k], details[k]),
      ``temperature``  Doppler and gravity shift g (for colour),
      ``transmit``     fraction of background light reaching the camera,
      ``shadow``       1 where the ray falls into the hole,
      ``sky_x/sky_y``  background sample positions in pixels for escaped rays.
    """
    table = geodesics()
    cx, cy = centre if centre else ((width - 1) / 2, (height - 1) / 2)
    elev = math.radians(elevation)
    sin_i = math.cos(elev)
    cr, sr = math.cos(math.radians(roll)), math.sin(math.radians(roll))
    out = {key: np.zeros((height, width), np.float32)
           for key in ('temperature', 'transmit', 'shadow', 'sky_x', 'sky_y', 'weight')}
    out['emission'] = [np.zeros((height, width), np.float32) for _ in times]
    xs = np.arange(width, dtype=np.float32)
    for top in range(0, height, chunk):
        rows = np.arange(top, min(height, top + chunk), dtype=np.float32)
        X, Y = np.meshgrid(xs, rows)
        # Screen to disk-aligned image axes (alpha right, beta up), in masses.
        dx, dy = (X - cx) / scale, (cy - Y) / scale
        alpha = cr * dx + sr * dy
        beta = -sr * dx + cr * dy
        b = np.hypot(alpha, beta) + 1e-6
        psi = np.arctan2(beta, alpha)
        bi = table.index(b)
        # Observer o = (0, sin e, cos e); image x = (1, 0, 0); image y = (0, cos e, -sin e).
        A = math.sin(elev) * np.ones_like(b)
        B = np.sin(psi) * math.cos(elev)
        first = np.mod(np.arctan2(B, A) + math.pi / 2, math.pi)
        transmit = np.ones_like(b)
        temperature = np.zeros_like(b)
        weight = np.zeros_like(b)
        emission = [np.zeros_like(b) for _ in times]
        for order in range(3):
            phi = first + order * math.pi
            u = table.u(bi, phi)
            valid = (u > 1 / (R_OUT + 1)) & (u < 1 / (R_IN - .5))
            r = np.where(valid, 1 / np.maximum(u, 1e-6), 0)
            # Crossing point P = r (cos phi o + sin phi d); disk azimuth from x toward o.
            cos_p, sin_p = np.cos(phi), np.sin(phi)
            px = r * sin_p * np.cos(psi)
            pz = r * (cos_p * math.cos(elev) - sin_p * np.sin(psi) * math.sin(elev))
            theta = np.arctan2(pz, px)
            shift = (1 + np.power(np.maximum(r, R_IN), -1.5) * alpha * sin_i) / np.sqrt(np.maximum(1 - 3 / np.maximum(r, R_IN), 1e-3))
            g = 1 / np.maximum(shift, 1e-3)
            boost = np.power(g, beaming)
            for k, (time, detail) in enumerate(zip(times, details)):
                light, edge = disk_emission(np.where(valid, r, R_IN), theta, time, detail, turbulence=turbulence)
                if hotspot is not None:
                    spot_r, spot_theta, spot_size, spot_gain = hotspot
                    d_theta = np.angle(np.exp(1j * (theta - spot_theta)))
                    spot = np.exp(-((r - spot_r) ** 2 + (spot_r * d_theta) ** 2) / (2 * spot_size ** 2))
                    light = light + spot_gain * spot * edge
                light = np.where(valid, light * boost, 0)
                if k == 0:
                    opacity = np.where(valid, np.clip(edge * (.55 + .4 * smoothstep(0, 1.2, light / np.maximum(boost, 1e-3))), 0, .96), 0)
                emission[k] += transmit * light * (front if order == 0 else ring)
            contribution = transmit * opacity
            # Local disk temperature (Shakura-Sunyaev), shifted by g, peaks near 1.
            rr = np.maximum(r, R_IN + 1e-3)
            local = np.power(rr / R_IN, -.75) * np.power(1 - np.sqrt(R_IN / rr), .25) / .488
            temperature += contribution * g * local
            weight += contribution
            transmit = transmit * (1 - opacity)
        captured = np.isnan(table.escape_angle(bi)) | (table.escape_angle(bi) < 0)
        shadow = captured.astype(np.float32)
        deflection = np.where(captured, 0, table.escape_angle(bi) - math.pi)
        # Thin-lens placement of the background: beta = theta - D * alpha(theta).
        source_b = (b - lens_strength * deflection) * scale
        sx = cx + source_b * np.cos(psi) * cr - source_b * np.sin(psi) * sr
        sy = cy - (source_b * np.cos(psi) * sr + source_b * np.sin(psi) * cr)
        sl = slice(top, top + len(rows))
        out['transmit'][sl] = transmit * (1 - shadow)
        out['shadow'][sl] = shadow
        out['temperature'][sl] = np.where(weight > 0, temperature / np.maximum(weight, 1e-6), 1)
        out['weight'][sl] = weight
        out['sky_x'][sl], out['sky_y'][sl] = sx, sy
        for k in range(len(times)):
            out['emission'][k][sl] = emission[k]
    return out


def bloom(linear, scale, strength=1.0):
    """Wide optical glow around bright light, scaled to the drawing size."""
    return (linear + strength * (.10 * blur(linear, scale * .35)
                                 + .06 * blur(linear, scale * 1.4)
                                 + .045 * blur(linear, scale * 4.0))).astype(np.float32)


# ------------------------------------------------------------ sky

def star_colours(rng, count):
    """Main-sequence colour mix: mostly white and warm, some blue, few deep orange."""
    temperature = rng.choice([0, 1, 2, 3, 4], size=count, p=[.10, .30, .32, .20, .08])
    palette = np.array([(0.62, 0.74, 1.00), (0.86, 0.91, 1.00), (1.00, 0.98, 0.95),
                        (1.00, 0.88, 0.70), (1.00, 0.70, 0.45)], np.float32)
    return palette[temperature]


def starfield(width, height, seed, density=1.0, brightness=1.0, avoid=None, super_=2):
    """Point stars in linear RGB with a sub-pixel PSF, halos and faint diffraction spikes.

    ``avoid`` is (x, y, radius) to keep a region clear.
    """
    rng = np.random.default_rng(seed)
    W, H = width * super_, height * super_
    area = width * height / (1920 * 1080)
    count = int(30000 * density * area)
    x = rng.uniform(0, width, count)
    y = rng.uniform(0, height, count)
    if avoid is not None:
        keep = (x - avoid[0]) ** 2 + (y - avoid[1]) ** 2 > avoid[2] ** 2
        x, y = x[keep], y[keep]
    n = x.size
    # Magnitude distribution: many faint, few bright (dN ~ 10^(0.30 m)) down to the grain of the band.
    m = 8.0 - np.log10(1 + rng.random(n) * (10 ** (.30 * 8.0) - 1)) / .30
    flux = (10 ** (-.4 * (m - 1.0))).astype(np.float32) * brightness
    colour = star_colours(rng, n)
    field = np.zeros((H, W, 3), np.float32)
    # Bilinear splat at super resolution, then one shared PSF blur.
    sx, sy = x * super_, y * super_
    x0, y0 = np.floor(sx).astype(int), np.floor(sy).astype(int)
    fx, fy = (sx - x0)[:, None], (sy - y0)[:, None]
    light = colour * flux[:, None]
    for ox, oy, w in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)),
                      (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        xi, yi = np.clip(x0 + ox, 0, W - 1), np.clip(y0 + oy, 0, H - 1)
        np.add.at(field, (yi, xi), light * w)
    core = blur(field, .55 * super_)
    halo = blur(field, 2.6 * super_) * .05
    result = core + halo
    bright = np.argsort(flux)[-max(3, int(n * .0012)):]
    canvas = np.zeros((H, W), np.float32)
    spike_field = np.zeros((H, W, 3), np.float32)
    for index in bright:
        length = 12 * super_ * math.sqrt(flux[index] / flux[bright].max()) + 4 * super_
        cx, cy = sx[index], sy[index]
        canvas[:] = 0
        span = np.arange(-length, length + 1)
        fade = np.exp(-np.abs(span) / (length * .38)).astype(np.float32)
        for horizontal in (True, False):
            xx = np.clip(np.round(cx + (span if horizontal else 0)).astype(int), 0, W - 1)
            yy = np.clip(np.round(cy + (0 if horizontal else span)).astype(int), 0, H - 1)
            np.add.at(canvas, (yy, xx), fade)
        x_lo, x_hi = int(max(0, cx - length - 4)), int(min(W, cx + length + 5))
        y_lo, y_hi = int(max(0, cy - length - 4)), int(min(H, cy + length + 5))
        patch = blur(canvas[y_lo:y_hi, x_lo:x_hi], .6 * super_)
        spike_field[y_lo:y_hi, x_lo:x_hi] += patch[..., None] * colour[index] * flux[index] * .035
    result += spike_field
    return downsample(result, super_)


def nebula(width, height, seed, centre, radius, filaments=1.0):
    """Soft emission cloud coverage: domain-warped smooth noise with faint ridged filaments."""
    side = 1024
    k = side / max(width, height)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32) * k
    warp_x = fractal_noise((side, side), seed, beta=3.2, low=1.5)
    warp_y = fractal_noise((side, side), seed + 1, beta=3.2, low=1.5)
    base = fractal_noise((side, side), seed + 2, beta=3.0, low=2)
    fine = fractal_noise((side, side), seed + 3, beta=2.4, low=4)
    shift = side * .07
    wx = xx + shift * sample(warp_x, xx, yy, True, True)
    wy = yy + shift * sample(warp_y, xx, yy, True, True)
    cloud = sample(base, wx, wy, True, True) + .30 * sample(fine, wx * 1.3, wy * 1.3, True, True)
    ridge = np.exp(-(sample(fine, wx, wy, True, True) ** 2) * 6) * filaments
    dx = (xx / k - centre[0] * width) / (radius[0] * width)
    dy = (yy / k - centre[1] * height) / (radius[1] * height)
    envelope = np.exp(-(dx * dx + dy * dy) * 1.6)
    body = .5 + .5 * np.tanh(.75 * cloud - .2)
    value = (body ** 2 * (1 + .45 * ridge)) * envelope
    value = blur(value.astype(np.float32), max(width, height) / 700)
    return value / max(float(value.max()), 1e-6)


# ------------------------------------------------------------ assets

def normalise(light, target=2.2, percentile=99.6):
    """Scale so bright disk light lands on the tone curve shoulder, not past it."""
    lit = light[light > 1e-4]
    peak = np.percentile(lit, percentile) if lit.size else 1.0
    return (light * (target / max(peak, 1e-6))).astype(np.float32)


def black_hole_light(out, time_index=0):
    """Disk light as linear gold RGB: colour follows the shifted disk temperature."""
    light = normalise(out['emission'][time_index])
    heat = np.clip(.34 + .62 * (out['temperature'] - .35) + .12 * np.log1p(light), 0, 1)
    return (ramp(heat) * light[..., None]).astype(np.float32)


def background_rgb(width, height, seed, deep_blue=True, stars=420, centre=(.5, .45)):
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    radial = np.exp(-(((xx / width - centre[0]) / .55) ** 2 + ((yy / height - centre[1]) / .6) ** 2) * 1.4)
    void = np.array((0.0007, 0.0010, 0.0022), np.float32)
    blue = np.array((0.0045, 0.0085, 0.026), np.float32) if deep_blue else np.array((0.004, 0.004, 0.005), np.float32)
    sky = void + radial[..., None] * (blue - void)
    cloud = nebula(width, height, seed + 40, (.30, .26), (.6, .5), .8)
    sky += cloud[..., None] * np.array((0.0030, 0.0036, 0.0090), np.float32)
    sky += starfield(width, height, seed, density=stars / 30000 * (1920 * 1080) / (width * height),
                     brightness=1.4)
    return sky.astype(np.float32)


def lensed(sky, out):
    """Sample the background through the traced deflection."""
    picture = sample(sky, out['sky_x'], out['sky_y'], True, True)
    return picture * out['transmit'][..., None]


def emblem_rgb(size, scale, super_=2, sky_seed=3, **view):
    """Full-colour emblem on its lensed deep-blue sky (installed icons stay gold)."""
    S = size * super_
    out = trace(S, S, scale * super_, **view)
    sky = background_rgb(S, S, sky_seed, stars=90)
    direct = black_hole_light(out)
    glow = bloom(direct, scale * super_) - direct
    # The shadow stays pure black: glow never fills the hole, but the near band still crosses it.
    glow *= (1 - .95 * blur(out['shadow'], scale * super_ * .10))[..., None]
    picture = lensed(sky, out) + direct + glow
    return downsample(picture, super_)


def rounded_icon(linear, radius_fraction=.22, seed=11, exposure=1.3):
    size = linear.shape[0]
    image = rgb_image(tonemap(linear, exposure), seed).convert('RGBA')
    big = Image.new('L', (size * 4, size * 4))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, size * 4 - 1, size * 4 - 1),
                                          radius=round(size * 4 * radius_fraction), fill=255)
    image.putalpha(big.resize((size, size), Image.Resampling.LANCZOS))
    return image


def icon(size=512):
    return rounded_icon(emblem_rgb(size, size / 1024 * 23.0))


def mask_layers(width, height, scale, times=(0.0,), super_=2, centre=None, hotspot=None,
                glow=1.0, exposure=1.3, calm=.45, factor=None, **view):
    """Tint-ready layers for Kodi colordiffuse.

    ``base``  (light, shadow): the calm disk, its glow and the opaque shadow. The
              base never fades, so overlays cannot reveal stars behind the hole.
    ``flowK`` turbulence highlights for each time phase in ``times``.
    ``core``  the white-hot share of the gold render, drawn untinted over the tint.
    """
    S = (width * super_, height * super_)
    c = None if centre is None else (centre[0] * super_, centre[1] * super_)
    out = trace(S[0], S[1], scale * super_, centre=c, times=(times[0],) + tuple(times),
                details=(calm,) + (1.0,) * len(times), hotspot=hotspot, **view)
    lit = out['emission'][0]
    if factor is None:
        factor = 2.2 / max(np.percentile(lit[lit > 1e-4], 99.6), 1e-6)
    halo = (1 - .95 * blur(out['shadow'], scale * super_ * .10))

    def colour(light):
        heat = np.clip(.34 + .62 * (out['temperature'] - .35) + .12 * np.log1p(light), 0, 1)
        rgb = ramp(heat) * light[..., None]
        return rgb + (bloom(rgb, scale * super_, glow) - rgb) * halo[..., None]

    base = downsample(colour(lit * factor), super_)
    shade = downsample(out['shadow'], super_)
    gold = tonemap(base, exposure)
    layers = {'base': (tonemap(base, exposure * .8).max(axis=2), shade), 'core': gold[..., 2] ** 2.2}
    for k in range(len(times)):
        flow = tonemap(downsample(colour(out['emission'][k + 1] * factor), super_), exposure).max(axis=2)
        layers[f'flow{k}'] = np.clip(flow - layers['base'][0], 0, 1) * 1.6
    layers['gold'] = gold
    layers['factor'] = factor
    return layers


def base_image(base, shade, seed):
    """Non-premultiplied grey-and-alpha texture: light L over opaque black shadow s."""
    alpha = 1 - (1 - base) * (1 - shade)
    grey = np.where(alpha > 1e-4, base / np.maximum(alpha, 1e-4), 1)
    return mask_image(alpha, seed, grey)


# ------------------------------------------------------------ text and sprites

def text_mask(text, size, font_size, tracking=0.0, weight='light', anchor=(.5, .5), super_=4):
    """Supersampled Manrope text as a 0..1 coverage array."""
    face = ImageFont.truetype(str(ROOT / f'fonts/manrope-{weight}.ttf'), font_size * super_)
    canvas = Image.new('L', (size[0] * super_, size[1] * super_))
    draw = ImageDraw.Draw(canvas)
    widths = [draw.textlength(c, font=face) for c in text]
    total = sum(widths) + tracking * font_size * super_ * (len(text) - 1)
    x = anchor[0] * canvas.width - anchor[0] * total
    top, bottom = face.getbbox('H')[1], face.getbbox('H')[3]
    y = anchor[1] * canvas.height - (top + bottom) / 2
    for character, width in zip(text, widths):
        draw.text((x, y), character, font=face, fill=255)
        x += width + tracking * font_size * super_
    return np.asarray(canvas.resize(size, Image.Resampling.LANCZOS), np.float32) / 255


# ------------------------------------------------------------ skin art

def emblem_masks(width, height, scale, super_=2, **kwargs):
    layers = mask_layers(width, height, scale, super_=super_, **kwargs)
    base, shade = layers['base']
    return base_image(base, shade, 5), mask_image(layers['core'], 6), layers


def skin_art(root):
    art = root / 'tools/art'
    base, core, _ = emblem_masks(960, 720, 19.0)
    save(base, art / 'emblem.png')
    save(core, art / 'emblem_core.png')
    save(emblem_masks(720, 720, 15.0)[0], art / 'emblem_square.png')
    still, _, layers = emblem_masks(96, 96, 2.05, super_=4)
    save(still, art / 'busy_horizon.png')
    # A hot spot orbits in the disk: in front of the shadow, then lensed over its top.
    for frame in range(24):
        spot = (8.0, math.pi - 2 * math.pi * frame / 24, 1.5, 10.0)
        save(emblem_masks(96, 96, 2.05, super_=4, hotspot=spot, factor=layers['factor'])[0],
             art / f'busy/frame_{frame:02d}.png')
    stars = starfield(1920, 1080, 11, density=.012, brightness=2.2, avoid=(960, 480, 380))
    save(mask_image(tonemap(stars.max(axis=2), 2.4), 12), art / 'splash_stars.png')
    neutral = emblem_scene(1920, 1080, 22.0, (1290, 520), sky_seed=7, neutral=True)
    words = text_mask('STARLIGHT', (1920, 1080), 76, tracking=.32, anchor=(.105, .44))
    save(rgb_image_display(with_wordmark(neutral, words), 13), root / 'fanart.jpg')
    save(icon(512), root / 'icon.png')


def rgb_image_display(display, seed):
    """8-bit image from values already on the display curve."""
    return Image.fromarray(encode(np.clip(display, 0, 1), seed), 'RGB')


def with_wordmark(linear, words, exposure=1.3):
    """Tone-map the scene and lay the wordmark over it on the display curve."""
    display = to_display(tonemap(linear, exposure))
    return display * (1 - words[..., None]) + words[..., None] * .96


def emblem_scene(width, height, scale, centre, sky_seed, neutral=False, super_=2):
    """The emblem on a wide starfield, for fanart."""
    W, H = width * super_, height * super_
    out = trace(W, H, scale * super_, centre=(centre[0] * super_, centre[1] * super_))
    sky = background_rgb(W, H, sky_seed, deep_blue=not neutral, stars=260, centre=(centre[0] / width, centre[1] / height))
    direct = black_hole_light(out)
    if neutral:
        direct = np.repeat(direct.max(axis=2, keepdims=True), 3, axis=2)
        sky = np.repeat(sky.mean(axis=2, keepdims=True), 3, axis=2)
    glow = (bloom(direct, scale * super_) - direct) * (1 - .95 * blur(out['shadow'], scale * super_ * .1))[..., None]
    return downsample(lensed(sky, out) + direct + glow, super_)


def script_icon(path, size=512):
    """The helper add-on: the emblem with a lensed hot spot on its orbit."""
    S = size * 2
    scale = size / 1024 * 23.0 * 2
    out = trace(S, S, scale, hotspot=(8.5, 1.15, 1.3, 16.0))
    sky = background_rgb(S, S, 5, stars=90)
    direct = black_hole_light(out)
    glow = (bloom(direct, scale) - direct) * (1 - .95 * blur(out['shadow'], scale * .1))[..., None]
    save(rounded_icon(downsample(lensed(sky, out) + direct + glow, 2)), path)


# ------------------------------------------------------------ screensaver art

def lensed_jet(width, height, scale, elevation=10.0, roll=18.0, steps=900, reach=19.0):
    """The base of both polar jets, ray-traced through the same light paths as the disk.

    Each pixel's photon path P(phi) = r (cos phi o + sin phi d) is marched from the
    observer until it escapes or falls in, and collects emission from a narrow
    cone along the disk axis (y). The counter-jet bends round the shadow and both
    roots close to the hole are lensed into arcs. Emission behind a disk crossing
    is dimmed, because the disk is mostly opaque there. ``reach`` (in masses)
    fades the beam out where the flat outer jet sprite takes over.
    """
    table = geodesics()
    cx, cy = (width - 1) / 2, (height - 1) / 2
    elev = math.radians(elevation)
    cr, sr = math.cos(math.radians(roll)), math.sin(math.radians(roll))
    X, Y = np.meshgrid(np.arange(width, dtype=np.float32), np.arange(height, dtype=np.float32))
    dx, dy = (X - cx) / scale, (cy - Y) / scale
    alpha = cr * dx + sr * dy
    beta = -sr * dx + cr * dy
    b = np.hypot(alpha, beta) + 1e-6
    psi = np.arctan2(beta, alpha)
    bi = table.index(b)
    first = np.mod(np.arctan2(np.sin(psi) * math.cos(elev), math.sin(elev)) + math.pi / 2, math.pi)
    light = np.zeros_like(b)
    behind = np.ones_like(b)
    previous = None
    phis = np.linspace(0, 3.1 * math.pi, steps, dtype=np.float32)
    for phi in phis:
        u = table.u(bi, phi)
        alive = u > 1e-4
        r = np.where(alive, 1 / np.maximum(u, 1e-4), 0)
        point = np.stack([r * math.sin(phi) * np.cos(psi),
                          r * (math.cos(phi) * math.sin(elev) + math.sin(phi) * np.sin(psi) * math.cos(elev)),
                          r * (math.cos(phi) * math.cos(elev) - math.sin(phi) * np.sin(psi) * math.sin(elev))])
        if previous is not None:
            ds = np.where(alive & (u < .5), np.linalg.norm(point - previous, axis=0), 0)
            along = point[1]
            perp2 = point[0] ** 2 + point[2] ** 2
            width_ = .2 + .02 * np.abs(along)
            core = np.exp(-perp2 / (2 * width_ ** 2)) / width_
            launch = smoothstep(2.2, 4.5, np.abs(along)) * (1 - smoothstep(reach * .6, reach, np.abs(along)))
            beaming = np.where(along > 0, 1.0, .55)        # the upper jet leans toward us
            light += behind * core * launch * beaming * np.minimum(ds, 2.0)
        # Past each crossing of the disk annulus, most light is blocked.
        for order in range(3):
            crossing = (phi >= first + order * math.pi) & (phi - (phis[1] - phis[0]) < first + order * math.pi)
            ring = crossing & (r > R_IN) & (r < R_OUT)
            behind = np.where(ring, behind * .35, behind)
        previous = point
    return light.astype(np.float32)


def screensaver_art(root):
    """Icon and fanart. The add-on renders the scene in real time; ``tools/bake.py`` there bakes the data."""
    save(icon(512), root / 'icon.png')
    scene = emblem_scene(1280, 720, 15.0, (880, 330), sky_seed=7)
    words = text_mask('STARLIGHT', (1280, 720), 50, tracking=.28, anchor=(.11, .47))
    save(rgb_image_display(with_wordmark(scene, words), 114), root / 'fanart.jpg')


# ------------------------------------------------------------ CLI

def save(image, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == '.jpg':
        image.convert('RGB').save(path, quality=95, subsampling=0)
    else:
        image.save(path, optimize=True)
    print('wrote', path, image.size)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--skin', type=Path, help='skin.starlight checkout')
    parser.add_argument('--screensaver', type=Path, help='screensaver.starlight checkout')
    parser.add_argument('--script', type=Path, help='script.starlight checkout')
    parser.add_argument('--visualization', type=Path, help='visualization.starlight checkout')
    args = parser.parse_args()
    if args.skin:
        skin_art(args.skin)
    if args.screensaver:
        screensaver_art(args.screensaver)
    if args.script:
        script_icon(args.script / 'resources/icon.png')
    if args.visualization:
        save(icon(512), args.visualization / 'resources/icon.png')


if __name__ == '__main__':
    main()
