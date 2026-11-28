# -*- coding: utf-8 -*-
"""
Code commun pour l'analyse des scans de tomographie (rayons X, coquille).

- lecture des projections PNG 16 bits exportees par le logiciel
- geometrie reelle du montage (distances mesurees a la regle, pixel mesure
  avec la rondelle)
- reconstruction FDK (retroprojection filtree en faisceau conique) en numpy
- lecture des volumes .ct3d du logiciel (460^3 float32)
"""
import glob
import os
import re

import numpy as np
from PIL import Image
from scipy import ndimage as nd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "data")
FIG = os.path.join(BASE, "figures")
S1 = os.path.join(DATA, "DataSesh1")
S2 = os.path.join(DATA, "DataSesh2")

# ------------------------------------------------------------- geometrie
DSD = 391.5          # source - ecran [mm], mesure a la regle
DDE_S1 = {1: 170.0, 2: 132.5, 3: 217.0, 4: 202.0}   # axe - ecran [mm]
DDE_S2 = 140.0
D_REGLE = 3.0        # incertitude sur une distance a la regle [mm]

# rondelle collee sur l'ecran (seance 2)
RONDELLE_DINT = 17.35    # [mm]
RONDELLE_DEXT = 44.55    # [mm]
RONDELLE_EP = 3.1        # [mm]

# cercle de l'ecran fluorescent dans les images (ligne, colonne) et rayon
# utile [px] (le bord est a ~237 px)
ECRAN_CENTRE = (249.8, 251.1)
ECRAN_RAYON = 228.0

# boite (pied a coulisse, seance 2)
BOITE_COTE = 53.5        # exterieur [mm]
BOITE_PAROI = 1.2        # [mm]

# reglages de chaque test de la seance 1 (35 kV, 1 mA, 800 ms, position 1
# sauf indication contraire)
TESTS_U = {"Test_4": 10, "Test_5": 15, "Test_6": 20, "Test_7": 25,
           "Test_8": 30, "Test_3": 35}
TESTS_I = {"Test_15": 0.01, "Test_14": 0.05, "Test_13": 0.1, "Test_10": 0.25,
           "Test_11": 0.5, "Test_12": 0.75, "Test_3": 1.0}
TESTS_POS = {"Test_3": 1, "Test_16": 2, "Test_17": 3, "Test_18": 4}


def dossier_projections(test):
    """Dossier des projections d'un test (Test_x ou 'Coquille')."""
    if test == "Coquille":
        return os.path.join(S2, "Coquille", "Projections", "Coquille")
    if test == "Washer_1":
        return os.path.join(S2, "Washer", "Projections", "Washer_1")
    return os.path.join(S1, "Projections", test)


def lire_projections(test):
    """Retourne (angles en degres, pile de projections float [n, 500, 500])."""
    fichiers = glob.glob(os.path.join(dossier_projections(test), "Projection*.png"))
    angles = np.array([int(re.findall(r"(\d+)\.png$", f)[0]) for f in fichiers])
    ordre = np.argsort(angles)
    pile = np.stack([np.asarray(Image.open(fichiers[i]), dtype=np.float32)
                     for i in ordre])
    return angles[ordre].astype(float), pile


def lire_volume_logiciel(chemin, n=460):
    """Volume .ct3d du logiciel: n^3 float32, axe 0 = vertical."""
    return np.fromfile(chemin, dtype="<f4").reshape(n, n, n)


# --------------------------------------------------------- pixel (rondelle)
def bord_cercle(img, centre, rmin, rmax, niveau, n_angles=720):
    """Points du bord (passage au niveau donne) le long de rayons partant du centre."""
    pts = []
    rs = np.arange(rmin, rmax, 0.1)
    for th in np.linspace(0, 2 * np.pi, n_angles, endpoint=False):
        ys = centre[0] + rs * np.sin(th)
        xs = centre[1] + rs * np.cos(th)
        v = nd.map_coordinates(img, [ys, xs], order=1)
        s = np.sign(v - niveau)
        i = np.where(np.diff(s) != 0)[0]
        if len(i) == 0:
            continue
        i = i[0]
        r0 = rs[i] + (niveau - v[i]) / (v[i + 1] - v[i]) * 0.1
        pts.append((centre[0] + r0 * np.sin(th), centre[1] + r0 * np.cos(th)))
    return np.array(pts)


def ajuste_cercle(pts):
    """Cercle par moindres carres: (y0, x0, rayon, ecart-type des residus)."""
    y, x = pts[:, 0], pts[:, 1]
    A = np.c_[2 * x, 2 * y, np.ones_like(x)]
    X0, Y0, K = np.linalg.lstsq(A, x ** 2 + y ** 2, rcond=None)[0]
    r = np.sqrt(K + X0 ** 2 + Y0 ** 2)
    return Y0, X0, r, np.std(np.hypot(x - X0, y - Y0) - r)


def taille_pixel():
    """Taille du pixel dans le plan de l'ecran, a partir de la rondelle.

    Le flou deplace les deux bords de la meme quantite vers le metal, donc
    la somme des deux diametres n'en depend pas:
        p * (N_ext + N_int) = (D_ext + D_int) / M_r
    ou M_r est le petit grossissement de la rondelle (son milieu est a
    ep/2 devant l'ecran, plus ~1 mm jusqu'a la couche qui eclaire).
    Retourne (p, dp, N_int, N_ext, M_r) en mm/px.
    """
    _, pile = lire_projections("Washer_1")
    img = pile[0]
    noir = img < 20000
    lab, _ = nd.label(noir)
    k = lab[245, 200]
    cy, cx = nd.center_of_mass(lab == k)
    sombre = np.median(img[lab == k])
    clair = np.median(img[150:350, 150:350][img[150:350, 150:350] > 40000])
    niveau = (sombre + clair) / 2
    d = {}
    for nom, (a, b) in {"int": (5, 40), "ext": (50, 110)}.items():
        _, _, r, _ = ajuste_cercle(bord_cercle(img, (cy, cx), a, b, niveau))
        d[nom] = 2 * r
    ecart = RONDELLE_EP / 2 + 1.0        # [mm] jusqu'au plan de l'image
    M_r = DSD / (DSD - ecart)
    p = (RONDELLE_DEXT + RONDELLE_DINT) * M_r / (d["ext"] + d["int"])
    # incertitudes: pied a coulisse 0,02 mm par diametre, bord 0,1 px par
    # diametre, ecart rondelle-image +- 1 mm
    dM = DSD / (DSD - ecart) ** 2 * 1.0
    dp = p * np.sqrt((0.02 * np.sqrt(2) / (RONDELLE_DEXT + RONDELLE_DINT)) ** 2
                     + (0.1 * np.sqrt(2) / (d["ext"] + d["int"])) ** 2
                     + (dM / M_r) ** 2)
    return p, dp, d["int"], d["ext"], M_r


# ---------------------------------------------------------- reconstruction
def niveaux(pile):
    """Niveau du noir: mediane des pixels derriere le poteau d'acier du
    goniometre, qui ne laisse passer aucun rayon X (les coins de l'image
    sont mis a 0 par le logiciel et ne servent pas)."""
    return float(np.median(pile[:, 254:268, 400:470]))


def sinogramme(pile, plat=None):
    """Projections -> -ln(I/I0). plat=None: I0 estime sur la pile elle-meme."""
    noir = niveaux(pile)
    I = np.clip(pile - noir, 1.0, None)
    if plat is None:
        # I0 lisse: maximum de chaque pixel sur toutes les rotations
        I0 = nd.gaussian_filter(np.percentile(I, 99, axis=0), 8)
    else:
        I0 = plat
    p = -np.log(np.clip(I / I0, 1e-4, 1.0))
    # hors du cercle de l'ecran fluorescent, l'image est noire: on met la
    # projection a zero (rayons qui ne traversent rien d'utile)
    yy, xx = np.indices(p.shape[1:])
    hors = np.hypot(yy - ECRAN_CENTRE[0], xx - ECRAN_CENTRE[1]) > ECRAN_RAYON
    p[:, hors] = 0.0
    return p


def filtre_rampe(sino, pas):
    """Filtre rampe (Ram-Lak avec fenetre de Hann) le long des colonnes."""
    n = sino.shape[-1]
    N = int(2 ** np.ceil(np.log2(2 * n)))
    f = np.fft.fftfreq(N, d=pas)
    H = np.abs(f) * (0.5 + 0.5 * np.cos(np.pi * f / f.max()))
    S = np.fft.fft(sino, n=N, axis=-1)
    return np.real(np.fft.ifft(S * H, axis=-1))[..., :n]


def fdk(sino, angles_deg, p, dsd, dso, c_axe, r_centre, vox, nxy, z_mm,
        sens=-1.0, pente=0.0):
    """Reconstruction FDK sur une grille cubique.

    sino: [n_angles, lignes, colonnes] (deja en -ln(I/I0))
    p: pixel dans le plan de l'ecran [mm]; c_axe: colonne de l'axe de
    rotation; r_centre: ligne du rayon central; vox: voxel [mm];
    nxy: taille de la grille en x et y; z_mm: hauteurs des coupes [mm]
    (positif vers le bas de l'image).
    pente: inclinaison de l'axe dans l'image (colonne de l'axe =
    c_axe + pente * (ligne - r_centre)).
    Retourne un volume [nz, nxy, nxy] en mm^-1.
    """
    M = dsd / dso
    pa = p / M                                  # pixel ramene a l'axe
    nr, nc = sino.shape[1:]
    u = (np.arange(nc) - c_axe) * pa
    v = (np.arange(nr) - r_centre) * pa
    W = dso / np.sqrt(dso ** 2 + u[None, :] ** 2 + v[:, None] ** 2)
    filt = filtre_rampe(sino * W[None], pa)
    x = (np.arange(nxy) - (nxy - 1) / 2) * vox
    X, Y = np.meshgrid(x, x)                    # [y, x]
    z = np.asarray(z_mm, dtype=float)
    vol = np.zeros((len(z), nxy, nxy), dtype=np.float32)
    dth = 2 * np.pi / len(angles_deg)
    for k, a in enumerate(np.deg2rad(angles_deg) * sens):
        s = X * np.cos(a) + Y * np.sin(a)
        t = -X * np.sin(a) + Y * np.cos(a)
        U = dso / (dso - s)
        ut = U * t / pa
        proj = filt[k]
        for iz, zz in enumerate(z):
            row = r_centre + U * zz / pa
            col = c_axe + pente * (row - r_centre) + ut
            c0 = np.floor(col).astype(int)
            wc = col - c0
            ok = (c0 >= 0) & (c0 < nc - 1)
            c0 = np.clip(c0, 0, nc - 2)
            r0 = np.floor(row).astype(int)
            wr = row - r0
            okz = ok & (r0 >= 0) & (r0 < nr - 1)
            r0 = np.clip(r0, 0, nr - 2)
            val = ((1 - wr) * ((1 - wc) * proj[r0, c0] + wc * proj[r0, c0 + 1])
                   + wr * ((1 - wc) * proj[r0 + 1, c0] + wc * proj[r0 + 1, c0 + 1]))
            vol[iz] += np.where(okz, U ** 2 * val, 0.0)
    return vol * dth / 2


def nettete(img):
    """Mesure de nettete d'une coupe: variance du gradient."""
    n = img.shape[0]
    yy, xx = np.indices(img.shape)
    disque = np.hypot(yy - (n - 1) / 2, xx - (n - 1) / 2) < 0.42 * n
    g = np.hypot(nd.sobel(img, 0), nd.sobel(img, 1))
    return float(np.mean(g[disque] ** 2))


def trouve_axe(sino, angles, p, dso, lignes, c_init, plage=4.0, pas=0.5,
               vox=0.25, nxy=240):
    """Position de l'axe de rotation dans l'image.

    Pour quelques lignes, on cherche la colonne qui donne la coupe la plus
    nette (pas de doubles contours), puis une droite colonne = a + b*ligne.
    Retourne (colonne a la ligne 250, pente, colonnes trouvees).
    """
    trouvees = []
    for ligne in lignes:
        cs = np.arange(c_init - plage, c_init + plage + 1e-9, pas)
        z = [(ligne - 250.0) * p * dso / DSD]
        sc = [nettete(fdk(sino, angles, p, DSD, dso, c, 250.0, vox, nxy,
                          z)[0]) for c in cs]
        trouvees.append(cs[int(np.argmax(sc))])
    b, a = np.polyfit(lignes, trouvees, 1)
    return a + b * 250.0, b, np.array(trouvees)


# ------------------------------------------------------------- boite
def parois_boite(coupe, vox, angles=np.arange(0, 90, 0.25), marge=15):
    """Distance entre les parois opposees de la boite dans une coupe.

    On tourne la coupe jusqu'a ce que les parois soient alignees avec les
    axes, puis la somme des lignes et des colonnes donne un pic par paroi.
    Retourne (angle, [distance x, distance y] en mm) entre les centres des
    parois.
    """
    n = coupe.shape[0]
    yy, xx = np.indices(coupe.shape)
    disque = np.hypot(yy - (n - 1) / 2, xx - (n - 1) / 2) < 0.48 * n
    c = np.where(disque, coupe, 0)
    meilleur = None
    for ang in angles:
        r = nd.rotate(c, ang, reshape=False, order=1)
        dist, score = [], 0.0
        for prof in (r.sum(0), r.sum(1)):
            hp = prof - nd.uniform_filter1d(prof, marge)
            g = int(np.argmax(hp[marge:n // 2 - 5])) + marge
            d = int(np.argmax(hp[n // 2 + 5:n - marge])) + n // 2 + 5

            def fin(i):
                y0, y1, y2 = hp[i - 1], hp[i], hp[i + 1]
                den = y0 - 2 * y1 + y2
                return i + (0.5 * (y0 - y2) / den if den != 0 else 0.0)
            dist.append((fin(d) - fin(g)) * vox)
            score += hp[g] + hp[d]
        if meilleur is None or score > meilleur[0]:
            meilleur = (score, ang, dist)
    return meilleur[1], meilleur[2]
