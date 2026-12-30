"""Thin-disk model: radial temperature, blackbody colour, orbital motion."""
from __future__ import annotations

import numpy as np

# x = sqrt(r_in/r): f = x^1.5 (1-x)^0.25 peaks at x = 6/7, r = (49/36) r_in
PEAK_RADIUS_RATIO = 49.0 / 36.0
PROFILE_PEAK = (6 / 7) ** 1.5 * (1 / 7) ** 0.25

H, C, KB = 6.62607015e-34, 299792458.0, 1.380649e-23


def temperature_profile(r, r_in=6.0):
    """Shakura-Sunyaev T(r)/T_peak: r^-3/4 (1 - sqrt(r_in/r))^1/4."""
    r = np.asarray(r, float)
    q = np.clip(r_in / r, 0, 1)
    return q ** 0.75 * (1 - np.sqrt(q)) ** 0.25 / PROFILE_PEAK


def orbital_angle(theta0, r, t):
    """theta(r,t) = theta0 + Omega(r) t, t in units of m."""
    return theta0 + np.asarray(r, float) ** -1.5 * t


def planck(nu, T):
    return 2 * H * nu ** 3 / C ** 2 / np.expm1(H * nu / (KB * T))


def _cmf(l):
    """CIE 1931 colour matching, multi-lobe fit of Wyman et al. (2013); nm."""
    g = lambda a, m, s1, s2: a * np.exp(-0.5 * ((l - m) * np.where(l < m, s1, s2)) ** 2)
    return np.array([
        g(1.056, 599.8, .0264, .0323) + g(.362, 442.0, .0624, .0374) - g(.065, 501.1, .0490, .0382),
        g(.821, 568.8, .0213, .0247) + g(.286, 530.9, .0613, .0322),
        g(1.217, 437.0, .0845, .0278) + g(.681, 459.0, .0385, .0725)])


_XYZ2RGB = np.array([[3.2406, -1.5372, -.4986], [-.9689, 1.8758, .0415],
                     [.0557, -.2040, 1.0570]])


def blackbody_rgb(T):
    """Linear Rec.709 colour of a Planck spectrum, normalised to max = 1.
    Out-of-gamut (deep red) values are clipped at 0."""
    T = np.atleast_1d(np.asarray(T, float))
    l = np.linspace(380, 780, 201)
    lm = l[None] * 1e-9
    B = 1 / lm ** 5 / np.expm1(H * C / (lm * KB * T[:, None]))
    rgb = np.clip((B @ _cmf(l).T) @ _XYZ2RGB.T, 0, None)
    return rgb / rgb.max(1, keepdims=True)


def colour_lut(n=24, t_min=1000.0, t_max=16000.0):
    """Blackbody colours at n log-spaced temperatures (embedded in the shader)."""
    return blackbody_rgb(np.geomspace(t_min, t_max, n))


def display_temperature(t_obs, peak_K=7000.0, exponent=1.25):
    """ARTISTIC: map T_obs/T_peak to a colour temperature in the visible."""
    return peak_K * np.asarray(t_obs, float) ** exponent
