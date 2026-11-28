# -*- coding: utf-8 -*-
"""
Coupe choisie avec coupe_oblique.py (cache/coupe_oblique.json), reconstruite
pour tous les scans de tension et de courant. Compare le contraste sur bruit
avec celui de la coupe actuelle et fait la figure de comparaison.
"""
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import ndimage as nd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyse_tomo as at  # noqa: E402
import coupe_oblique as co  # noqa: E402
import tomo_commun as tc  # noqa: E402

VOXC, NC = 0.2, 300          # grille des coupes (comme coupes_UI)


def reglages():
    with open(co.SORTIE + ".json") as f:
        q = json.load(f)
    assert abs(q["incl"]) < 1e-6, "seulement les coupes horizontales ici"
    u, v, n = co.base(q["incl"], q["azim"], q["rot"])
    c = np.array(q["centre_zyx"]) + q["decal"] / co.VOX * n
    z_mm = co.Z0 + c[0] * co.VOX
    return q, z_mm, c, u, v


def coupes(z_mm, p):
    f = os.path.join(at.CACHE, f"coupes_UI_z{z_mm:.2f}.npz")
    if os.path.exists(f):
        return dict(np.load(f))
    tests = sorted(set(tc.TESTS_U) | set(tc.TESTS_I) | {"Test_9"})
    c, b = at.AXES["Test_3"]
    out = {}
    for t in tests:
        ang, pile = tc.lire_projections(t)
        sino = tc.sinogramme(pile).transpose(0, 2, 1)
        out[t] = tc.fdk(sino, ang, p, tc.DSD, tc.DSD - tc.DDE_S1[1], c, 250.0,
                        VOXC, NC, [z_mm], pente=b)[0]
        print("  coupe", t, flush=True)
    np.savez(f, **out)
    return out


def cadre(s, q, c, u, v):
    """Meme cadrage que coupe_oblique.py, sur la grille de 0,2 mm."""
    k = co.VOX / VOXC
    m = int(round(q["taille"] / co.VOX))
    a = (np.arange(m) - (m - 1) / 2)
    S, T = np.meshgrid(a, a)
    # centre: indices de la grille 0,25 mm (260) -> grille 0,2 mm (300)
    cy = (NC - 1) / 2 + (c[1] - 129.5) * k
    cx = (NC - 1) / 2 + (c[2] - 129.5) * k
    yy = cy + k * (S * u[1] + T * v[1])
    xx = cx + k * (S * u[2] + T * v[2])
    img = nd.map_coordinates(s, [yy, xx], order=1)
    # hors du champ reconstruit (rayon ~31 mm): noir
    r = np.hypot(yy - (NC - 1) / 2, xx - (NC - 1) / 2) * VOXC
    img[r > 31.0] = np.nan
    return img[::-1]                                         # haut en haut


def figure(cps, q, c, u, v, chemin):
    choix = [("Test_4", "$U$ = 10 kV"), ("Test_6", "$U$ = 20 kV"),
             ("Test_3", "$U$ = 35 kV"), ("Test_15", "$I_t$ = 0,01 mA"),
             ("Test_13", "$I_t$ = 0,1 mA"), ("Test_12", "$I_t$ = 0,75 mA")]
    fig, axs = plt.subplots(2, 3, figsize=(6.3, 4.6))
    for ax, (t, lab) in zip(axs.ravel(), choix):
        a = cadre(cps[t], q, c, u, v)
        lo, hi = np.nanpercentile(a, 1), np.nanpercentile(a, 99.7)
        ax.imshow(np.nan_to_num(at.gris(a, lo, hi), nan=0.0), cmap="gray")
        ax.set_xticks([]); ax.set_yticks([])
        ax.text(0.5, 1.02, lab, transform=ax.transAxes, va="bottom",
                ha="center", fontsize=9)
    m = a.shape[0]
    L = 10 / co.VOX
    axs[1, 2].plot([m - 8 - L, m - 8], [m - 10, m - 10], color="white", lw=2)
    axs[1, 2].text(m - 8 - L / 2, m - 16, "10 mm", color="white",
                   ha="center", fontsize=8)
    fig.tight_layout(pad=0.3)
    fig.savefig(chemin, dpi=250)
    plt.close(fig)


def main():
    q, z_mm, c, u, v = reglages()
    print(f"Coupe a z = {z_mm:.2f} mm", flush=True)
    p, _ = at.etape_pixel()
    cps = coupes(z_mm, p)
    nouv = at.contraste_bruit(cps)
    anc = at.contraste_bruit(at.coupes_UI(p))
    print(f"{'test':8s} {'U':>4s} {'I':>5s}  CNR anc  CNR nouv   mu anc  mu nouv"
          "  sig anc  sig nouv")
    for t in sorted(nouv, key=lambda x: (tc.TESTS_U.get(x, 0),
                                         tc.TESTS_I.get(x, 0))):
        print(f"{t:8s} {tc.TESTS_U.get(t, 35):4d} {tc.TESTS_I.get(t, 1.0):5.2f}"
              f"  {anc[t]['cnr']:7.2f}  {nouv[t]['cnr']:8.2f}"
              f"  {anc[t]['mu']:7.3f}  {nouv[t]['mu']:7.3f}"
              f"  {anc[t]['sigma']:7.4f}  {nouv[t]['sigma']:8.4f}")
    figure(cps, q, c, u, v, os.path.join(tc.FIG, "02_coupes_choisie.png"))
    json.dump(nouv, open(os.path.join(at.CACHE, "cnr_coupe_choisie.json"),
                         "w"), indent=1)


if __name__ == "__main__":
    main()
