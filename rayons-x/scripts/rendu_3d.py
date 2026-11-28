# -*- coding: utf-8 -*-
"""
Rendu 3D (volume avec transparence) du scan de reference de la coquille.

Utilisation:
    python rendu_3d.py                 # fenetre interactive avec curseurs
    python rendu_3d.py --sortie f.png [--az 30 --el 15 ...]   # sans fenetre

Dans la fenetre:
  - glisser avec la souris sur l'image pour tourner la coquille
  - curseurs: seuil, largeur, opacite, luminosite, gamma, ombrage, rognage
  - bouton "Haute qualite": rendu a pleine resolution
  - bouton "Sauvegarder": ecrit figures/01_rendu_coquille.png et affiche
    dans le terminal la ligne de commande avec tous les reglages

Figure 2 du rapport (memes reglages de luminosite pour les deux vues):
    L="--seuil 0.0235 --largeur 0.0823 --opacite 0.0262 --lum 2.04
       --gamma 1.56 --ombrage 0.27 --rogne 0.213"
    python rendu_3d.py --sortie ../figures/01_rendu_cote.png
        --az 20 --el 10 --roul 0 $L --pouces 3.3
    python rendu_3d.py --sortie ../figures/01_rendu_dessus.png
        --az 37.3 --el -49.1 --roul -10.4 $L --pouces 4.5

Le rendu: chaque voxel recoit une opacite qui monte de 0 a "opacite" entre
mu = seuil et mu = seuil + largeur (rampe), et une brillance qui suit la meme
rampe (puissance gamma). Les voxels sont composes de l'avant vers l'arriere
(modele emission-absorption). L'ombrage eclaire les surfaces selon le gradient
du volume, ce qui aide a voir le relief.
"""
import argparse
import os
import sys

import numpy as np
from scipy import ndimage as nd

ICI = os.path.dirname(os.path.abspath(__file__))
VOL = os.path.join(ICI, "cache", "vol_Test_3.npy")
FIG = os.path.join(ICI, "..", "figures", "01_rendu_coquille.png")
VOX = 0.25  # mm

DEFAUTS = dict(az=30.0, el=15.0, roul=0.0, seuil=0.06, largeur=0.15,
               opacite=0.15, lum=1.4, gamma=0.8, ombrage=0.6, rogne=0.0,
               zbas=-40.0, zhaut=10.0, fond="noir")


def charge(zbas, zhaut):
    """Volume (z, y, x) limite en hauteur et au cylindre reconstruit."""
    v = np.load(VOL)
    z = np.arange(-42, 14.01, VOX)
    v = v[(z >= zbas) & (z <= zhaut)]
    n = v.shape[1]
    yy, xx = np.indices((n, n))
    cyl = np.hypot(yy - (n - 1) / 2, xx - (n - 1) / 2) < n / 2 - 6
    return np.where(cyl, v, 0).astype(np.float32)


def matrice(az, el, roul):
    """Rotation (axes z, y, x du tableau). az autour de z (vertical),
    el autour de y (bascule vers l'observateur), roul autour de x (vue)."""
    a, e, r = np.radians([az, el, roul])
    Rz = np.array([[1, 0, 0],
                   [0, np.cos(a), -np.sin(a)],
                   [0, np.sin(a), np.cos(a)]])
    Ry = np.array([[np.cos(e), 0, np.sin(e)],
                   [0, 1, 0],
                   [-np.sin(e), 0, np.cos(e)]])
    Rx = np.array([[np.cos(r), -np.sin(r), 0],
                   [np.sin(r), np.cos(r), 0],
                   [0, 0, 1]])
    return Rx @ Ry @ Rz


def tourne(v, az, el, roul):
    R = matrice(az, el, roul)
    c_in = (np.array(v.shape) - 1) / 2
    n = int(np.ceil(np.linalg.norm(v.shape)))
    shape = (n, n, n)
    c_out = (np.array(shape) - 1) / 2
    # coordonnee d'entree = R^T (sortie - c_out) + c_in
    Rt = R.T
    off = c_in - Rt @ c_out
    return nd.affine_transform(v, Rt, offset=off, output_shape=shape,
                               order=1, cval=0.0, prefilter=False)


def rendu(v, az, el, roul, seuil, largeur, opacite, lum, gamma, ombrage,
          rogne, **_):
    """Image 2D (lignes = vertical, colonnes = horizontal), valeurs 0-1."""
    if rogne > 0:
        k = int(round(rogne / VOX))
        v = v.copy()
        v[:, :k] = 0; v[:, -k:] = 0; v[:, :, :k] = 0; v[:, :, -k:] = 0
    w = tourne(v, az, el, roul)
    t = np.clip((w - seuil) / max(largeur, 1e-6), 0, 1)
    # on garde seulement les plans en profondeur (axe 2) qui touchent l'objet
    utile = np.nonzero(t.max(axis=(0, 1)) > 0)[0]
    if len(utile) == 0:
        return np.zeros(w.shape[:2])
    t = t[:, :, utile[0]:utile[-1] + 1]
    alpha = opacite * t
    coul = t ** gamma
    if ombrage > 0:
        ws = nd.gaussian_filter(w[:, :, utile[0]:utile[-1] + 1], 1.0)
        gz, gy, gx = np.gradient(ws)
        g = np.sqrt(gz ** 2 + gy ** 2 + gx ** 2) + 1e-6
        # lumiere venant de l'observateur, un peu d'en haut a gauche
        L = np.array([-0.35, -0.35, -0.87])
        L /= np.linalg.norm(L)
        diff = np.abs(gz * L[0] + gy * L[1] + gx * L[2]) / g
        coul = coul * ((1 - ombrage) + ombrage * diff)
    # composition de l'avant (indice 0) vers l'arriere
    T = np.cumprod(1 - alpha, axis=2)
    T = np.concatenate([np.ones_like(T[:, :, :1]), T[:, :, :-1]], axis=2)
    img = (coul * alpha * T).sum(axis=2)
    return np.clip(lum * img, 0, 1)


def recadre(img, marge=4):
    # seuil relatif: la lueur tres faible autour de la coquille ne compte pas
    m = img > 0.12 * img.max()
    if not m.any():
        return img
    rr = np.nonzero(m.any(1))[0]
    cc = np.nonzero(m.any(0))[0]
    r0, r1 = max(rr[0] - marge, 0), min(rr[-1] + marge, img.shape[0] - 1)
    c0, c1 = max(cc[0] - marge, 0), min(cc[-1] + marge, img.shape[1] - 1)
    return img[r0:r1 + 1, c0:c1 + 1]


def sauve(img, chemin, fond, vox=VOX, pouces=4.5):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    img = recadre(img)
    if fond == "blanc":
        img = 1 - img
        cbar = "black"
    else:
        cbar = "white"
    L = 10 / vox  # barre de 10 mm
    h, w = img.shape
    # barre dans le coin du bas le plus vide, sinon on ajoute une bande
    hb = int(0.13 * h)
    zg = img[h - hb:, :int(L + 0.1 * w)]
    zd = img[h - hb:, w - int(L + 0.1 * w):]
    fondv = 1.0 if fond == "blanc" else 0.0
    if min(np.abs(zg - fondv).max(), np.abs(zd - fondv).max()) > 0.1:
        img = np.vstack([img, np.full((hb, w), fondv)])
        h += hb
        droite = True
    else:
        droite = np.abs(zd - fondv).max() <= np.abs(zg - fondv).max()
    fig = plt.figure(figsize=(pouces, pouces * h / w))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.imshow(img, cmap="gray", vmin=0, vmax=1, interpolation="bilinear")
    ax.set_axis_off()
    x0 = w - L - 0.04 * w if droite else 0.04 * w
    y0 = h - 0.04 * h
    ax.plot([x0, x0 + L], [y0, y0], color=cbar, lw=2)
    ax.text(x0 + L / 2, y0 - 0.025 * h, "10 mm", color=cbar, ha="center",
            va="bottom", fontsize=9, family="serif")
    fig.savefig(chemin, dpi=300)
    plt.close(fig)


def commande(p):
    return ("python rendu_3d.py --sortie ../figures/01_rendu_coquille.png "
            + " ".join(f"--{k} {p[k]:.3g}" if isinstance(p[k], float)
                       else f"--{k} {p[k]}" for k in DEFAUTS))


def interactif(p):
    import matplotlib
    matplotlib.use("Qt5Agg")
    import matplotlib.pyplot as plt
    from matplotlib.widgets import Button, RadioButtons, Slider

    print("Chargement du volume...", flush=True)
    v_plein = charge(p["zbas"], p["zhaut"])
    v_bas = nd.zoom(v_plein, 0.5, order=1)  # aperçu rapide

    fig = plt.figure(figsize=(11, 8))
    ax = fig.add_axes([0.02, 0.30, 0.62, 0.68])
    ax.set_axis_off()
    im = ax.imshow(np.zeros((10, 10)), cmap="gray", vmin=0, vmax=1)

    curseurs = {}
    specs = [("seuil", -0.05, 0.4), ("largeur", 0.005, 0.5),
             ("opacite", 0.005, 1.0), ("lum", 0.1, 6.0), ("gamma", 0.2, 3.0),
             ("ombrage", 0.0, 1.0), ("rogne", 0.0, 15.0),
             ("az", -180.0, 180.0), ("el", -90.0, 90.0), ("roul", -180.0, 180.0)]
    noms = {"seuil": "seuil mu [1/mm]", "largeur": "largeur rampe [1/mm]",
            "opacite": "opacite", "lum": "luminosite", "gamma": "gamma",
            "ombrage": "ombrage", "rogne": "rognage bords [mm]",
            "az": "azimut [deg]", "el": "elevation [deg]",
            "roul": "roulis [deg]"}
    for i, (k, lo, hi) in enumerate(specs):
        a = fig.add_axes([0.70, 0.93 - i * 0.06, 0.22, 0.03])
        curseurs[k] = Slider(a, noms[k], lo, hi, valinit=p[k])
        curseurs[k].label.set_position((-0.02, 0.5))
        curseurs[k].label.set_horizontalalignment("right")
        curseurs[k].label.set_fontsize(8)

    a_fond = fig.add_axes([0.70, 0.22, 0.10, 0.08])
    radio = RadioButtons(a_fond, ("noir", "blanc"),
                         active=0 if p["fond"] == "noir" else 1)
    b_hq = Button(fig.add_axes([0.70, 0.12, 0.12, 0.05]), "Haute qualite")
    b_sv = Button(fig.add_axes([0.84, 0.12, 0.12, 0.05]), "Sauvegarder")
    info = fig.text(0.02, 0.02, "", fontsize=8, family="monospace", wrap=True)

    etat = {"img": None, "drag": None}

    def params():
        q = {k: float(s.val) for k, s in curseurs.items()}
        q["zbas"], q["zhaut"] = p["zbas"], p["zhaut"]
        q["fond"] = radio.value_selected
        return q

    def affiche(img, q):
        etat["img"] = img
        im.set_data(1 - img if q["fond"] == "blanc" else img)
        im.set_extent((0, img.shape[1], img.shape[0], 0))
        ax.set_xlim(0, img.shape[1]); ax.set_ylim(img.shape[0], 0)
        info.set_text(commande(q))
        fig.canvas.draw_idle()

    def maj(_=None):
        q = params()
        q2 = dict(q, rogne=q["rogne"])
        img = rendu(v_bas, **q2)
        affiche(img, q)

    def haute(_=None):
        q = params()
        info.set_text("Rendu haute qualite en cours...")
        fig.canvas.draw(); fig.canvas.flush_events()
        affiche(rendu(v_plein, **q), q)

    def sauver(_=None):
        q = params()
        print("Rendu haute qualite et sauvegarde...", flush=True)
        img = rendu(v_plein, **q)
        sauve(img, FIG, q["fond"])
        print("Ecrit:", os.path.normpath(FIG), flush=True)
        print("Reglages:", flush=True)
        print("  " + commande(q), flush=True)
        affiche(img, q)

    # tourner avec la souris
    def press(ev):
        if ev.inaxes is ax:
            etat["drag"] = (ev.x, ev.y, curseurs["az"].val, curseurs["el"].val)

    def release(ev):
        if etat["drag"] is not None:
            etat["drag"] = None
            maj()

    def motion(ev):
        if etat["drag"] is None:
            return
        x0, y0, az0, el0 = etat["drag"]
        az = ((az0 + 0.4 * (ev.x - x0) + 180) % 360) - 180
        el = float(np.clip(el0 + 0.4 * (ev.y - y0), -90, 90))
        for k, val in (("az", az), ("el", el)):
            curseurs[k].eventson = False
            curseurs[k].set_val(val)
            curseurs[k].eventson = True

    for s in curseurs.values():
        s.on_changed(maj)
    radio.on_clicked(maj)
    b_hq.on_clicked(haute)
    b_sv.on_clicked(sauver)
    fig.canvas.mpl_connect("button_press_event", press)
    fig.canvas.mpl_connect("button_release_event", release)
    fig.canvas.mpl_connect("motion_notify_event", motion)
    maj()
    plt.show()


def main():
    ap = argparse.ArgumentParser()
    for k, d in DEFAUTS.items():
        ap.add_argument(f"--{k}", type=type(d), default=d)
    ap.add_argument("--sortie", default=None)
    ap.add_argument("--pouces", type=float, default=4.5,
                    help="largeur de la figure (taille du texte)")
    ap.add_argument("--rapide", action="store_true",
                    help="demi-resolution (essais)")
    p = vars(ap.parse_args())
    if p["sortie"] is None:
        interactif(p)
        return
    v = charge(p["zbas"], p["zhaut"])
    if p["rapide"]:
        v = nd.zoom(v, 0.5, order=1)
    img = rendu(v, **p)
    sauve(img, p["sortie"], p["fond"], VOX * (2 if p["rapide"] else 1), p["pouces"])
    print("Ecrit:", p["sortie"], flush=True)


if __name__ == "__main__":
    main()
