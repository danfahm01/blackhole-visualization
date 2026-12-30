"""Frequency shift and intensity transformation for a Keplerian disk."""
from __future__ import annotations

import numpy as np


def g_static(r, m=1.0):
    """Emitter at rest, observer at infinity: sqrt(1 - rs/r)."""
    return np.sqrt(1 - 2 * m / np.asarray(r, float))


def g_local(r, cos_alpha, m=1.0):
    """g = sqrt(1-2m/r) / [gamma (1 - beta cos(alpha))].

    beta is the speed seen by the static local observer, sqrt(m/(r-2m));
    alpha is measured in that observer's frame.
    """
    r = np.asarray(r, float)
    beta = np.sqrt(m / (r - 2 * m))
    gamma = 1 / np.sqrt(1 - beta ** 2)
    return g_static(r, m) / (gamma * (1 - beta * cos_alpha))


def g_covariant(r, lz, m=1.0, r_obs=np.inf):
    """Same factor from g = (k.u)_obs/(k.u)_em with lz = Lz/E of the photon.
    This is the form the shader evaluates."""
    r = np.asarray(r, float)
    g = np.sqrt(1 - 3 * m / r) / (1 - np.sqrt(m / r ** 3) * lz)
    return g if np.isinf(r_obs) else g / g_static(r_obs, m)


def cos_alpha_from_lz(r, lz, m=1.0):
    """Local-frame angle between orbital motion and emission: L/(E r) * lapse."""
    return lz * g_static(r, m) / np.asarray(r, float)


def specific_intensity(i_nu_emitted, g):
    """I_nu,obs(nu_obs) = g^3 I_nu,em(nu_obs/g)."""
    return g ** 3 * i_nu_emitted


def bolometric_intensity(i_emitted, g):
    """I_obs = g^4 I_em (frequency-integrated)."""
    return g ** 4 * i_emitted
