"""Analytic black-hole relations (Schwarzschild, plus Kerr radii).

Internal units are geometrized: G = c = M = 1, so m = GM/c^2 = 1 and every
length or time is a multiple of m.  SI values are derived only for reporting.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

G_SI = 6.67430e-11
C_SI = 299792458.0
M_SUN_KG = 1.98847e30

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_config(path=None) -> dict:
    with open(path or PROJECT_ROOT / "config.json", encoding="utf-8") as fh:
        return json.load(fh)


@dataclass(frozen=True)
class SchwarzschildBlackHole:
    m: float = 1.0
    mass_solar: float = 1.0

    @property
    def horizon(self):            # rs = 2GM/c^2
        return 2.0 * self.m

    @property
    def photon_sphere(self):      # rph = 3GM/c^2
        return 3.0 * self.m

    @property
    def isco(self):               # rISCO = 6GM/c^2
        return 6.0 * self.m

    @property
    def critical_impact(self):    # b_c = 3 sqrt(3) m
        return 3.0 * np.sqrt(3.0) * self.m

    # --- metric and circular orbits -------------------------------------
    def lapse(self, r):
        """sqrt(1 - rs/r): static-emitter redshift to infinity."""
        return np.sqrt(1.0 - 2.0 * self.m / np.asarray(r, float))

    def omega(self, r):
        """dphi/dt in Schwarzschild coordinate time (exactly Keplerian)."""
        return np.sqrt(self.m / np.asarray(r, float) ** 3)

    def beta_local(self, r):
        """Orbital speed measured by a static local observer.

        r*Omega/lapse = sqrt(m/(r-2m)); NOT the Newtonian sqrt(m/r).
        """
        r = np.asarray(r, float)
        return np.sqrt(self.m / (r - 2.0 * self.m))

    def u_t(self, r):
        """dt/dtau on a circular geodesic."""
        return 1.0 / np.sqrt(1.0 - 3.0 * self.m / np.asarray(r, float))

    def orbital_energy(self, r):
        r = np.asarray(r, float)
        return (1 - 2 * self.m / r) / np.sqrt(1 - 3 * self.m / r)

    def orbital_period(self, r):
        return 2.0 * np.pi / self.omega(r)

    # --- camera ----------------------------------------------------------
    def impact_parameter(self, r_obs, psi):
        """b = L/E for a ray at angle psi from the radial direction, as
        measured by a static observer at r_obs."""
        return r_obs * np.sin(psi) / self.lapse(r_obs)

    def shadow_angle(self, r_obs):
        """Angular radius of the shadow for a static observer (Synge 1966)."""
        return np.arcsin(self.critical_impact * self.lapse(r_obs) / r_obs)

    # --- SI reporting ----------------------------------------------------
    @property
    def length_unit_m(self):
        return G_SI * self.mass_solar * M_SUN_KG / C_SI ** 2

    @property
    def time_unit_s(self):
        return self.length_unit_m / C_SI


# ---------------------------------------------------------------------------
# Kerr radii (Bardeen, Press & Teukolsky 1972); a = Jc/(GM^2), M = 1
# ---------------------------------------------------------------------------
def kerr_horizon(a):
    return 1.0 + np.sqrt(1.0 - a * a)


def kerr_isco(a, prograde=True):
    z1 = 1 + np.cbrt(1 - a * a) * (np.cbrt(1 + a) + np.cbrt(1 - a))
    z2 = np.sqrt(3 * a * a + z1 * z1)
    s = -1.0 if prograde else 1.0
    return 3 + z2 + s * np.sqrt((3 - z1) * (3 + z1 + 2 * z2))


def kerr_photon_orbit(a, prograde=True):
    return 2 * (1 + np.cos(2 / 3 * np.arccos(-a if prograde else a)))


def kerr_critical_impact(a, prograde=True):
    """|Lz/E| of the equatorial circular photon orbit."""
    r = kerr_photon_orbit(a, prograde)
    s = 1.0 if prograde else -1.0
    return abs((r * r - 2 * s * a * np.sqrt(r) + a * a)
               / (np.sqrt(r) * (r - 2) + s * a))


def kerr_frame_dragging(r, a):
    """Equatorial zero-angular-momentum angular velocity -g_tphi/g_phiphi."""
    return 2 * a / (r ** 3 + a * a * r + 2 * a * a)
