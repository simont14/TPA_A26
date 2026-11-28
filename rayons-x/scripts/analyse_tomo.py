# -*- coding: utf-8 -*-
"""
Analyse des scans de tomographie de la coquille (labo rayons X).

1. Taille du pixel sur l'ecran (rondelle collee sur l'ecran).
2. Rapports de grossissement entre les quatre positions de l'objet.
3. Reconstruction FDK du scan de reference (seance 1) et du scan avec champ
   plat (seance 2), avec la geometrie mesuree a la regle. Mesure de la boite.
4. Contraste sur bruit d'une coupe en fonction de la tension et du courant.
5. Figures du rapport (dossier figures/).

Les volumes et coupes reconstruits sont gardes dans scripts/cache/ (pas dans
git) pour ne pas tout recalculer a chaque fois. Effacer le dossier pour
repartir de zero.
"""
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image
from scipy import ndimage as nd
from scipy.signal import fftconvolve

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tomo_commun as tc  # noqa: E402

CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache")
os.makedirs(CACHE, exist_ok=True)
os.makedirs(tc.FIG, exist_ok=True)

plt.rcParams.update({"font.size": 10, "font.family": "serif",
                     "axes.formatter.use_locale": False})

# grille de reconstruction des volumes [mm]
VOX = 0.25
NXY = 260
Z = np.arange(-42, 14.01, VOX)
# position de l'axe de rotation trouvee avec tc.trouve_axe (lignes 150, 250,
# 350): colonne a la ligne 250 et pente
AXES = {"Test_3": (251.33, 0.020), "Coquille": (250.17, 0.0275)}


def virgule(x, n=2):
    return f"{x:.{n}f}".replace(".", ",")


# ------------------------------------------------------------ 1. pixel
def etape_pixel():
    p, dp, ni, ne, Mr = tc.taille_pixel()
    print(f"Rondelle: D_int = {ni:.2f} px, D_ext = {ne:.2f} px, M_r = {Mr:.4f}")
    print(f"  pixel seul int: {tc.RONDELLE_DINT * Mr / ni:.4f}, "
          f"ext: {tc.RONDELLE_DEXT * Mr / ne:.4f} mm/px")
    print(f"  pixel = {p:.4f} +- {dp:.4f} mm/px")
    return p, dp


# ---------------------------------------------------- 2. grossissements
def etape_grossissement():
    def bords(a):
        a = nd.gaussian_filter(a, 1.5)
        return np.hypot(nd.sobel(a, 0), nd.sobel(a, 1))

    def lire(t, k):
        return np.asarray(Image.open(os.path.join(
            tc.dossier_projections(t), f"Projection{k}.png")), dtype=float)

    def echelle(ref, cible, s0):
        c = cible[110:390, 110:390]
        c = (c - c.mean()) / c.std()
        meilleur = None
        for s in np.arange(s0 - 0.04, s0 + 0.04001, 0.002):
            z = nd.zoom(ref, s, order=1)
            z = (z - z.mean()) / z.std()
            v = fftconvolve(z, c[::-1, ::-1], mode="valid").max()
            if meilleur is None or v > meilleur[0]:
                meilleur = (v, s)
        return meilleur[1]

    res = {}
    for t, s0 in [("Test_16", 0.835), ("Test_18", 1.165), ("Test_17", 1.27)]:
        r = [echelle(bords(lire("Test_3", k)), bords(lire(t, k)), s0)
             for k in (0, 90, 180, 270)]
        res[t] = (float(np.mean(r)), float(max(np.std(r, ddof=1), 0.002)))
        print(f"Grossissement {t}/Test_3 = {res[t][0]:.3f} +- {res[t][1]:.3f}")
    return res


# ------------------------------------------------------ 3. volumes
def volume(test, dde, p):
    f = os.path.join(CACHE, f"vol_{test}.npy")
    if os.path.exists(f):
        return np.load(f)
    ang, pile = tc.lire_projections(test)
    plat = None
    if test == "Coquille":       # deja corrige par le champ plat
        plat = np.percentile(pile - tc.niveaux(pile), 99.5)
    sino = tc.sinogramme(pile, plat=plat).transpose(0, 2, 1).copy()
    c, b = AXES[test]
    v = tc.fdk(sino, ang, p, tc.DSD, tc.DSD - dde, c, 250.0, VOX, NXY, Z,
               pente=b)
    np.save(f, v)
    return v


def mesure_boite(v, zmin, zmax):
    """Distance moyenne entre les centres des parois, sur les coupes sans
    coquille entre zmin et zmax [mm]."""
    d = []
    for iz in np.where((Z >= zmin) & (Z <= zmax))[0][::2]:
        _, dist = tc.parois_boite(v[iz], VOX, angles=np.arange(0, 90, 0.5))
        d += dist
    d = np.array(d)
    d = d[np.abs(d - np.median(d)) < 1.0]   # paroi mal reperee (coquille)
    return float(np.mean(d)), float(np.std(d, ddof=1)), len(d)


# ------------------------------------------------ 4. tension et courant
def coupes_UI(p):
    f = os.path.join(CACHE, "coupes_UI.npz")
    if os.path.exists(f):
        return dict(np.load(f))
    tests = sorted(set(tc.TESTS_U) | set(tc.TESTS_I) | {"Test_9"})
    c, b = AXES["Test_3"]
    out = {}
    for t in tests:
        ang, pile = tc.lire_projections(t)
        sino = tc.sinogramme(pile).transpose(0, 2, 1)
        out[t] = tc.fdk(sino, ang, p, tc.DSD, tc.DSD - tc.DDE_S1[1], c, 250.0,
                        0.2, 300, [0.0], pente=b)[0]
        print("  coupe", t)
    np.savez(f, **out)
    return out


def contraste_bruit(coupes):
    """Contraste sur bruit: (mu coquille - mu fond) / ecart-type du fond.
    Masque de la coquille pris sur la moyenne des deux scans de reference."""
    ref = nd.gaussian_filter((coupes["Test_3"] + coupes["Test_9"]) / 2, 1)
    n = ref.shape[0]
    yy, xx = np.indices(ref.shape)
    disque = np.hypot(yy - (n - 1) / 2, xx - (n - 1) / 2) < 120
    coq = (ref > 0.5 * np.percentile(ref[disque], 99.5)) & disque
    fond = disque & ~nd.binary_dilation(coq, iterations=6)
    res = {}
    for t, s in coupes.items():
        S, B, sig = s[coq].mean(), s[fond].mean(), s[fond].std()
        res[t] = {"mu": float(S), "fond": float(B), "sigma": float(sig),
                  "cnr": float((S - B) / sig)}
    return res


def lineaire_camera():
    """Signal derriere la boite (sans coquille) et derriere la coquille,
    noir soustrait, pour chaque courant (4 premieres projections)."""
    res = {}
    for t, I in sorted(tc.TESTS_I.items(), key=lambda x: x[1]):
        _, pile = tc.lire_projections(t)
        D = tc.niveaux(pile)
        a = pile[:4].mean(0)
        fond = a[160:200, 60:110].mean() - D
        coq = a[255:285, 170:230].mean() - D
        res[t] = {"I": I, "fond": float(fond), "T": float(coq / fond)}
        print(f"  {I:5.2f} mA: fond {fond:7.0f}, fond/I {fond / I:8.0f}, "
              f"T = {coq / fond:.3f}")
    return res


# ------------------------------------------------------- resolution
def flou_rondelle():
    """Largeur a mi-hauteur de la derivee du bord de la rondelle [mm sur
    l'ecran], profil radial moyen sur 360 directions."""
    _, pile = tc.lire_projections("Washer_1")
    a = pile[0]
    cy, cx = 243.95, 252.89
    r = np.arange(10, 110, 0.1)
    P = np.mean([nd.map_coordinates(a, [cy + r * np.sin(t), cx + r * np.cos(t)],
                                    order=1)
                 for t in np.linspace(0, 2 * np.pi, 360, endpoint=False)], 0)
    d = np.abs(np.gradient(P, 0.1))
    out = []
    for sel in ((r > 20) & (r < 40), (r > 60) & (r < 90)):
        dd, rr = d[sel], r[sel]
        w = rr[dd > dd.max() / 2]
        out.append(w.max() - w.min())
    return float(np.mean(out))          # [px]


def epaisseur_parois(v):
    """Largeur a mi-hauteur des parois de la coquille dans les coupes
    horizontales (profils dans 18 directions). Les parois coupees de facon
    perpendiculaire donnent les plus petites largeurs."""
    from scipy.signal import find_peaks
    fw = []
    for iz in np.where((Z > -26) & (Z < -4))[0][::4]:
        for ang in range(0, 180, 10):
            r = nd.rotate(v[iz], ang, reshape=False, order=1)
            for row in range(70, 190, 6):
                p = r[row, 40:220]
                pk, _ = find_peaks(p, height=0.06, distance=8, prominence=0.04)
                for k in pk:
                    h = p[k] / 2
                    g = k
                    while g > 0 and p[g] > h:
                        g -= 1
                    d = k
                    while d < len(p) - 1 and p[d] > h:
                        d += 1
                    if g == 0 or d == len(p) - 1:
                        continue
                    G = g + (h - p[g]) / (p[g + 1] - p[g])
                    D = d - 1 + (p[d - 1] - h) / (p[d - 1] - p[d])
                    fw.append((D - G) * VOX)
    return np.array(fw)


def figure_reconstruction(v):
    """Coupe horizontale et coupe verticale du scan de reference."""
    iz = int(np.argmin(np.abs(Z + 12)))
    hor = v[iz][10:250, 10:250]
    yy, xx = np.indices(hor.shape)
    disque = np.hypot(yy - 119.5, xx - 119.5) < 118
    k = (Z >= -38) & (Z <= 8)
    ver = v[k][:, 130, 10:250]
    lo, hi = -0.02, 0.9 * np.percentile(hor, 99.7)
    fig, (a1, a2) = plt.subplots(
        1, 2, figsize=(6.3, 2.75),
        gridspec_kw={"width_ratios": [1.0, 240 / ver.shape[0]]})
    a1.imshow(np.where(disque, gris(hor, lo, hi), 0), cmap="gray")
    a2.imshow(gris(ver, lo, hi), cmap="gray", aspect="equal")
    for a, lab in ((a1, "(a)"), (a2, "(b)")):
        a.set_xticks([]); a.set_yticks([])
        a.text(0.03, 0.97, lab, transform=a.transAxes, va="top", color="white")
    # barres d'echelle de 10 mm (voxel 0,25 mm)
    a1.plot([185, 225], [228, 228], color="white", lw=2)
    a1.text(205, 221, "10 mm", color="white", ha="center", fontsize=8)
    n = ver.shape[0]
    a2.plot([185, 225], [n - 10, n - 10], color="white", lw=2)
    a2.text(205, n - 17, "10 mm", color="white", ha="center", fontsize=8)
    fig.tight_layout(pad=0.3)
    fig.savefig(os.path.join(tc.FIG, "01_reconstruction.png"), dpi=250)
    plt.close(fig)


# ------------------------------------------------------------ figures
def gris(a, lo, hi):
    return np.clip((a - lo) / (hi - lo), 0, 1)


def figure_coupes_UI(coupes):
    choix = [("Test_4", "$U$ = 10 kV"), ("Test_6", "$U$ = 20 kV"),
             ("Test_3", "$U$ = 35 kV"), ("Test_15", "$I_t$ = 0,01 mA"),
             ("Test_13", "$I_t$ = 0,1 mA"), ("Test_12", "$I_t$ = 0,75 mA")]
    fig, axs = plt.subplots(2, 3, figsize=(6.3, 4.4))
    n = 300
    yy, xx = np.indices((n, n))
    disque = np.hypot(yy - 149.5, xx - 149.5) < 125
    for ax, (t, lab) in zip(axs.ravel(), choix):
        a = coupes[t][25:275, 25:275]
        d = disque[25:275, 25:275]
        lo, hi = np.percentile(a[d], 1), np.percentile(a[d], 99.7)
        ax.imshow(np.where(d, gris(a, lo, hi), 0), cmap="gray")
        ax.set_xticks([]); ax.set_yticks([])
        ax.text(0.03, 0.97, lab, transform=ax.transAxes, va="top",
                color="white", fontsize=9)
    # barre d'echelle 10 mm (voxel 0,2 mm)
    axs[1, 2].plot([180, 230], [235, 235], color="white", lw=2)
    axs[1, 2].text(205, 228, "10 mm", color="white", ha="center", fontsize=8)
    fig.tight_layout(pad=0.3)
    fig.savefig(os.path.join(tc.FIG, "02_coupes_tension_courant.png"), dpi=250)
    plt.close(fig)


def figure_cnr(cb):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(6.3, 2.6))
    U = sorted(tc.TESTS_U.items(), key=lambda x: x[1])
    a1.plot([u for _, u in U], [cb[t]["cnr"] for t, _ in U], "ko-", ms=5)
    a1.set_xlabel("Tension $U$ (kV)")
    a1.set_ylabel("Contraste sur bruit")
    I = sorted(tc.TESTS_I.items(), key=lambda x: x[1])
    a2.semilogx([i for _, i in I], [cb[t]["cnr"] for t, _ in I], "ks-",
                ms=5, mfc="white")
    a2.set_xlabel("Courant $I_t$ (mA)")
    a2.set_xticks([0.01, 0.1, 1])
    a2.set_xticklabels(["0,01", "0,1", "1"])
    for a in (a1, a2):
        a.grid(alpha=0.3)
        a.set_ylim(0, 11)
    fig.tight_layout(pad=0.3)
    fig.savefig(os.path.join(tc.FIG, "03_contraste_bruit.png"), dpi=250)
    plt.close(fig)


def main():
    p, dp = etape_pixel()
    gros = etape_grossissement()

    print("Volumes")
    v1 = volume("Test_3", tc.DDE_S1[1], p)
    v2 = volume("Coquille", tc.DDE_S2, p)
    b1 = mesure_boite(v1, 1.0, 6.0)
    b2 = mesure_boite(v2, 2.0, 6.0)
    attendu = tc.BOITE_COTE - tc.BOITE_PAROI
    for nom, b, dde in [("seance 1", b1, tc.DDE_S1[1]), ("seance 2", b2, tc.DDE_S2)]:
        M = tc.DSD / (tc.DSD - dde)
        Mv = M * b[0] / attendu
        print(f"Boite {nom}: {b[0]:.2f} +- {b[1]:.2f} mm (n={b[2]}), attendu "
              f"{attendu:.1f} -> M regle {M:.3f}, M boite {Mv:.3f}, "
              f"D_OE boite {tc.DSD - tc.DSD / Mv:.1f} mm")

    flou = flou_rondelle()
    print(f"Flou du bord de la rondelle: {flou:.2f} px = {flou * p:.3f} mm "
          f"sur l'ecran, {flou * p * (tc.DSD - tc.DDE_S1[1]) / tc.DSD:.3f} mm a l'objet")
    fw = epaisseur_parois(v1)
    print(f"Largeur des parois: n={len(fw)}, percentiles 5/10/50 = "
          f"{np.percentile(fw, [5, 10, 50]).round(2)} mm")
    figure_reconstruction(v1)

    print("Tension et courant")
    coupes = coupes_UI(p)
    cb = contraste_bruit(coupes)
    for t in sorted(cb, key=lambda x: (tc.TESTS_U.get(x, 0), tc.TESTS_I.get(x, 0))):
        print(f"  {t}: mu {cb[t]['mu']:.4f}, sigma {cb[t]['sigma']:.4f}, "
              f"CNR {cb[t]['cnr']:.1f}")
    lin = lineaire_camera()

    figure_coupes_UI(coupes)
    figure_cnr(cb)
    json.dump({"pixel": [p, dp], "grossissement": gros, "boite_s1": b1,
               "flou_px": flou, "parois_p10": float(np.percentile(fw, 10)),
               "boite_s2": b2, "cnr": cb, "camera": lin},
              open(os.path.join(CACHE, "resultats.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
