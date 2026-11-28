# -*- coding: utf-8 -*-
"""
Choisir une coupe (plan quelconque) dans le volume du scan de reference.

Utilisation:
    python coupe_oblique.py

La coupe passe par le centre de la coquille. Dans la fenetre:
  - glisser avec la souris sur l'image: change l'inclinaison et l'azimut
  - inclinaison: 0 = coupe horizontale, 90 = coupe verticale
  - azimut: direction dans laquelle le plan penche (ou tourne, si vertical)
  - rotation: tourne l'image dans son plan
  - decalage: deplace le plan le long de sa normale (0 = centre)
  - min / max: contraste de l'affichage
  - bouton "Sauvegarder": ecrit cache/coupe_oblique.json et
    cache/coupe_oblique.png, et affiche les reglages dans le terminal
"""
import json
import os

import numpy as np
from scipy import ndimage as nd

ICI = os.path.dirname(os.path.abspath(__file__))
VOL = os.path.join(ICI, "cache", "vol_Test_3.npy")
SORTIE = os.path.join(ICI, "cache", "coupe_oblique")
VOX = 0.25                       # mm
Z0 = -42.0                       # hauteur de la premiere coupe du volume [mm]
# centre de la coquille dans le volume (indices z, y, x), trouve sur les
# projections du maximum: z de -32 a 5 mm, x et y de 60 a 200 px
CENTRE = np.array([(-13.5 - Z0) / VOX, 127.0, 124.0])

DEFAUTS = dict(incl=0.0, azim=0.0, rot=0.0, decal=0.0, taille=55.0,
               vmin=-0.02, vmax=0.25)


def base(incl, azim, rot):
    """Vecteurs u (colonnes), v (lignes, vers le haut) et normale, en
    coordonnees d'indices (z, y, x) du volume. z du volume va vers le bas."""
    a, i, r = np.radians([azim, incl, rot])
    Rz = lambda t: np.array([[np.cos(t), -np.sin(t), 0],
                             [np.sin(t), np.cos(t), 0], [0, 0, 1]])
    Rx = np.array([[1, 0, 0], [0, np.cos(i), -np.sin(i)],
                   [0, np.sin(i), np.cos(i)]])
    R = Rz(a) @ Rx @ Rz(r)                   # repere physique x, y, haut
    u, v, n = R[:, 0], R[:, 1], R[:, 2]

    def idx(w):                              # (x, y, haut) -> (z, y, x)
        return np.array([-w[2], w[1], w[0]])
    return idx(u), idx(v), idx(n)


def coupe(vol, incl, azim, rot, decal, taille, **_):
    u, v, n = base(incl, azim, rot)
    m = int(round(taille / VOX))
    s = (np.arange(m) - (m - 1) / 2)
    S, T = np.meshgrid(s, s)                 # T: lignes (vers le haut)
    c = CENTRE + decal / VOX * n
    pts = (c[:, None, None] + S[None] * u[:, None, None]
           + T[None] * v[:, None, None])
    return nd.map_coordinates(vol, pts, order=1, cval=0.0)


def commande(q):
    return ("python coupe_oblique.py "
            + " ".join(f"--{k} {q[k]:.4g}" for k in DEFAUTS))


def main():
    import matplotlib
    matplotlib.use("Qt5Agg")
    import matplotlib.pyplot as plt
    from matplotlib.widgets import Button, Slider

    print("Chargement du volume...", flush=True)
    vol = np.load(VOL)

    fig = plt.figure(figsize=(11, 7.5))
    ax = fig.add_axes([0.02, 0.06, 0.6, 0.9])
    ax.set_axis_off()
    p = dict(DEFAUTS)
    im = ax.imshow(coupe(vol, **p), cmap="gray", origin="lower",
                   vmin=p["vmin"], vmax=p["vmax"], interpolation="bilinear")
    # barre de 10 mm
    m = int(round(p["taille"] / VOX))
    barre, = ax.plot([m - 50, m - 10], [12, 12], color="white", lw=2)
    txt = ax.text(m - 30, 16, "10 mm", color="white", ha="center",
                  va="bottom", fontsize=9)

    specs = [("incl", 0, 90), ("azim", -180, 180), ("rot", -180, 180),
             ("decal", -20, 20), ("taille", 30, 70),
             ("vmin", -0.1, 0.2), ("vmax", 0.02, 0.6)]
    noms = {"incl": "inclinaison [deg]", "azim": "azimut [deg]",
            "rot": "rotation [deg]", "decal": "decalage [mm]",
            "taille": "largeur [mm]", "vmin": "noir (mu)",
            "vmax": "blanc (mu)"}
    cur = {}
    for k_, (k, lo, hi) in enumerate(specs):
        a = fig.add_axes([0.75, 0.90 - k_ * 0.08, 0.2, 0.035])
        cur[k] = Slider(a, noms[k], lo, hi, valinit=p[k])
        cur[k].label.set_fontsize(8)
    b_sv = Button(fig.add_axes([0.75, 0.25, 0.2, 0.06]), "Sauvegarder")
    info = fig.text(0.02, 0.01, commande(p), fontsize=8, family="monospace")
    etat = {"drag": None}

    def params():
        return {k: float(s.val) for k, s in cur.items()}

    def maj(_=None):
        q = params()
        img = coupe(vol, **q)
        im.set_data(img)
        im.set_clim(q["vmin"], q["vmax"])
        n = img.shape[0]
        im.set_extent((-0.5, n - 0.5, -0.5, n - 0.5))
        ax.set_xlim(-0.5, n - 0.5); ax.set_ylim(-0.5, n - 0.5)
        barre.set_data([n - 50, n - 10], [12, 12])
        txt.set_position((n - 30, 16))
        info.set_text(commande(q))
        fig.canvas.draw_idle()

    def sauver(_=None):
        q = params()
        img = coupe(vol, **q)
        with open(SORTIE + ".json", "w") as f:
            json.dump(dict(q, centre_zyx=CENTRE.tolist()), f, indent=1)
        plt.imsave(SORTIE + ".png", np.clip((img - q["vmin"])
                   / (q["vmax"] - q["vmin"]), 0, 1)[::-1], cmap="gray")
        print("Ecrit:", SORTIE + ".json et .png", flush=True)
        print("Reglages:", flush=True)
        print("  " + commande(q), flush=True)

    def press(ev):
        if ev.inaxes is ax:
            etat["drag"] = (ev.x, ev.y, cur["azim"].val, cur["incl"].val)

    def release(ev):
        etat["drag"] = None

    def motion(ev):
        if etat["drag"] is None:
            return
        x0, y0, a0, i0 = etat["drag"]
        az = ((a0 + 0.4 * (ev.x - x0) + 180) % 360) - 180
        inc = float(np.clip(i0 + 0.3 * (ev.y - y0), 0, 90))
        cur["azim"].set_val(az)
        cur["incl"].set_val(inc)

    for s in cur.values():
        s.on_changed(maj)
    b_sv.on_clicked(sauver)
    fig.canvas.mpl_connect("button_press_event", press)
    fig.canvas.mpl_connect("button_release_event", release)
    fig.canvas.mpl_connect("motion_notify_event", motion)
    plt.show()


if __name__ == "__main__":
    main()
