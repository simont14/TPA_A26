"""Analyse du laboratoire laser CO2 (parties A, B et C, seance du 3 decembre 2026).

Lit les mesures de data/, calcule l'efficacite, l'admittance, V_inf, le courant
de seuil, E/N et une estimation du gain et de l'inversion, puis genere les
figures du rapport dans figures/.
"""
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

ICI = Path(__file__).resolve().parent
DATA = ICI.parent / "data"
FIG = ICI.parent / "figures"
FIG.mkdir(exist_ok=True)

plt.rcParams.update({
    "font.size": 11,
    "axes.labelsize": 12,
    "legend.fontsize": 10,
    "xtick.direction": "in",
    "ytick.direction": "in",
    "xtick.top": True,
    "ytick.right": True,
    "axes.grid": False,
    "savefig.dpi": 300,
})

# Incertitudes (voir rapport)
DP = 0.5      # mbar, demi-graduation du manometre
DI = 0.1      # mA, resolution de l'affichage de la source
DPL = 0.3     # W, ecart entre mesures repetees au meme reglage
R_BALLAST = 50.0  # kOhm

A = pd.read_csv(DATA / "partie_A_pression_35mA.csv", comment="#")
B = pd.read_csv(DATA / "partie_B_courant.csv", comment="#")
C = pd.read_csv(DATA / "partie_C_pression.csv", comment="#")

# --------------------------------------------------------------------------
# Incertitude sur V_D: ecart entre V_D mesure par la sonde et V_S - R I
# --------------------------------------------------------------------------
tous = pd.concat([
    A.assign(I_mA=35.0)[["I_mA", "VS_kV", "VD_kV"]],
    B[["I_mA", "VS_kV", "VD_kV"]],
]).dropna()
ecart = tous.VD_kV - (tous.VS_kV - R_BALLAST * tous.I_mA / 1000)
print(f"V_D - (V_S - R I): moyenne {ecart.mean():.3f} kV, ecart-type {ecart.std():.3f} kV, "
      f"max |.| {ecart.abs().max():.3f} kV, N = {len(ecart)}")
DVD = 0.05  # kV, arrondi de l'ecart-type ci-dessus

# Repetabilite: memes reglages mesures dans deux parties
print("Repetabilite (A contre B, 35 mA):")
for p in (15, 28, 40):
    a = A[A.p_mbar == p].iloc[0]
    b = B[(B.p_mbar == p) & (B.I_mA == 35)].iloc[0]
    print(f"  p = {p}: PL {a.PL_W} / {b.PL_W} W, VD {a.VD_kV} / {b.VD_kV} kV")

# --------------------------------------------------------------------------
# Efficacite
# --------------------------------------------------------------------------
def efficacite(PL, VD, I):
    PD = VD * I  # kV * mA = W
    eta = PL / PD
    deta = eta * np.sqrt((DPL / PL) ** 2 + (DVD / VD) ** 2 + (DI / I) ** 2)
    return PD, eta, deta

B["PD_W"], B["eta"], B["deta"] = efficacite(B.PL_W, B.VD_kV, B.I_mA)
A["PD_W"], A["eta"], A["deta"] = efficacite(A.PL_W, A.VD_kV, 35.0)
C["PD_W"], C["eta"], C["deta"] = efficacite(C.PL_W, C.VD_kV, C.I_mA)

print("\nEfficacite maximale par pression (partie B):")
for p, g in B.groupby("p_mbar"):
    g = g[g.PL_W > 0]
    k = g.eta.idxmax()
    print(f"  p = {p}: eta max = {100*g.eta[k]:.2f} +- {100*g.deta[k]:.2f} % a I = {g.I_mA[k]} mA "
          f"(PL = {g.PL_W[k]} W, PD = {g.PD_W[k]:.0f} W); PL max = {g.PL_W.max()} W")
print(B[["p_mbar", "I_mA", "PL_W", "PD_W", "eta"]].assign(eta=lambda d: 100*d.eta).round(2).to_string())

# --------------------------------------------------------------------------
# Admittance et V_inf (regime de resistance negative, I >= 10 mA)
# --------------------------------------------------------------------------
print("\nAdmittance Y = I/V_D, ajustement lineaire pour I >= 10 mA:")
vinf = {}
for p, g in B.groupby("p_mbar"):
    g = g[g.I_mA >= 10]
    Y = g.I_mA / g.VD_kV  # mA/kV = uS
    (a, b), cov = np.polyfit(g.I_mA, Y, 1, cov=True)
    da = np.sqrt(cov[0, 0])
    V = 1 / a
    dV = da / a ** 2
    R2 = 1 - np.sum((Y - (a * g.I_mA + b)) ** 2) / np.sum((Y - Y.mean()) ** 2)
    vinf[p] = (V, dV, a, b)
    print(f"  p = {p}: pente {a:.4f} +- {da:.4f} /kV, ordonnee {b:.3f} mA/kV, "
          f"V_inf = {V:.2f} +- {dV:.2f} kV, V_inf/p = {V/p:.3f} kV/mbar, R2 = {R2:.4f}, N = {len(g)}")

# --------------------------------------------------------------------------
# Courant de seuil: droite sur les points 0 < PL <= 1,7 W
# --------------------------------------------------------------------------
print("\nCourant de seuil:")
seuil = {}
for p, g in B.groupby("p_mbar"):
    g = g[(g.PL_W > 0) & (g.PL_W <= 1.7)]
    if len(g) < 3:
        print(f"  p = {p}: pas assez de points pres du seuil")
        continue
    (a, b), cov = np.polyfit(g.I_mA, g.PL_W, 1, cov=True)
    Ith = -b / a
    # derivees partielles de Ith = -b/a
    J = np.array([b / a ** 2, -1 / a])
    dIth = np.sqrt(J @ cov @ J)
    seuil[p] = (Ith, dIth, a, b)
    print(f"  p = {p}: pente {a:.3f} W/mA, I_seuil = {Ith:.2f} +- {dIth:.2f} mA, N = {len(g)}")

# --------------------------------------------------------------------------
# Pression optimale et V_D/p au maximum, pour chaque courant
# --------------------------------------------------------------------------
print("\nMaximum de puissance en fonction de la pression:")
series_p = {35: A, 25: C[C.I_mA == 25], 15: C[C.I_mA == 15]}
for I, g in series_p.items():
    k = g.PL_W.idxmax()
    pmax = g.p_mbar[g.PL_W == g.PL_W.max()]
    print(f"  I = {I} mA: PL max = {g.PL_W[k]} W a p = {list(pmax)} mbar, "
          f"VD/p = {(g.VD_kV/g.p_mbar)[g.PL_W == g.PL_W.max()].round(3).tolist()} kV/mbar")

# E/N au maximum (35 mA, 28 mbar), T = 400 K
T = 400.0
p, VD, l = 28.0, 6.82, 87.0
E = VD * 1000 / l                       # V/cm
n = 7.25e18 * p / T                     # cm^-3
print(f"\nE = {E:.1f} V/cm, n = {n:.3e} cm^-3, E/N = {E/n:.2e} V cm^2 = {E/n*1e17:.1f} Td")

# Elargissement Doppler et par pression (P(20), T = 400 K)
kB, c, amu = 1.380649e-23, 2.998e8, 1.6605e-27
nu0 = c / 10.591e-6
dnu_D = 2 * nu0 / c * np.sqrt(2 * kB * T * np.log(2) / (44 * amu))
coef = 7.58 * (0.12 + 0.733 * 0.12 + 0.64 * 0.76) * np.sqrt(300 / T)  # MHz/Torr
print(f"Doppler: {dnu_D/1e6:.0f} MHz; pression: {coef:.2f} MHz/Torr = {coef*0.750:.2f} MHz/mbar; "
      f"egalite a p = {dnu_D/1e6/(coef*0.750):.1f} mbar; a 28 mbar: {coef*0.750*28:.0f} MHz")

# Population thermique du niveau bas et J le plus peuple
hc_k = 1.4388  # cm K
for TT in (300, 400, 500, 600):
    print(f"  T = {TT} K: exp(-1388/kT) = {np.exp(-1388*hc_k/TT):.4f}, "
          f"exp(-667/kT) = {np.exp(-667*hc_k/TT):.3f}, J_max = {np.sqrt(TT/(2*0.39*hc_k)) - 0.5:.1f}")

# Brewster
nKCl = 1.49
thB = np.arctan(nKCl)
tht = np.pi / 2 - thB
Rs = (np.sin(thB - tht) / np.sin(thB + tht)) ** 2
print(f"\nBrewster: {np.degrees(thB):.1f} deg, R_s = {Rs:.3f} par surface, "
      f"T_s aller-retour (8 surfaces) = {(1-Rs)**8:.2f}")

# Nombre de Fresnel
a_tube, lam, Lcav = 0.85, 10.6e-4, 120.0
print(f"Nombre de Fresnel = {a_tube**2/(lam*Lcav):.1f}")

# Gain et inversion au maximum de puissance
Tc, l, PL = 0.10, 87.0, 8.8
for mode, Ps in (("TEM12/TEM20", 12.7), ("TEM22", 17.8)):
    g = (Tc + PL / Ps) / l
    N = g / 2e-18
    nCO2 = 0.12 * 7.25e18 * 28.5 / 400
    print(f"  {mode}: g = {g:.2e} cm^-1, N = {N:.2e} cm^-3, n_CO2 = {nCO2:.2e}, fraction = {100*N/nCO2:.1f} %")

# --------------------------------------------------------------------------
# Figures
# --------------------------------------------------------------------------
STY = {  # une serie = marqueur + style de ligne, lisible en noir et blanc
    0: dict(marker="o", mfc="k", mec="k", color="k", ls="-"),
    1: dict(marker="s", mfc="white", mec="k", color="k", ls="--"),
    2: dict(marker="^", mfc="0.6", mec="k", color="k", ls=":"),
}
TAILLE = (4.6, 3.5)


def virgule(ax):
    """Virgule decimale sur les axes (rapport en francais)."""
    from matplotlib.ticker import FuncFormatter
    for axe in (ax.xaxis, ax.yaxis):
        fmt = axe.get_major_formatter()
        axe.set_major_formatter(FuncFormatter(
            lambda x, pos, f=fmt: f(x, pos).replace(".", ",")))


def sauver(fig, nom):
    for ax in fig.axes:
        fig.canvas.draw()
        virgule(ax)
    fig.tight_layout()
    fig.savefig(FIG / f"{nom}.png")
    plt.close(fig)


# 1a: puissance en fonction de la pression
fig, ax = plt.subplots(figsize=TAILLE)
for k, (I, g) in enumerate(series_p.items()):
    ax.errorbar(g.p_mbar, g.PL_W, yerr=DPL, capsize=2, ms=5, lw=1,
                label=f"$I$ = {I} mA", **STY[k])
ax.set_xlabel("Pression $p$ [mbar]")
ax.set_ylabel("Puissance laser $P_L$ [W]")
ax.set_ylim(0, 10)
ax.legend(frameon=False, loc="upper left")
sauver(fig, "01a_puissance_pression")

# 1b: puissance en fonction de V_D/p
fig, ax = plt.subplots(figsize=TAILLE)
for k, (I, g) in enumerate(series_p.items()):
    ax.errorbar(g.VD_kV / g.p_mbar, g.PL_W, yerr=DPL, capsize=2, ms=5, lw=1,
                label=f"$I$ = {I} mA", **STY[k])
ax.set_xlabel("$V_D/p$ [kV/mbar]")
ax.set_ylabel("Puissance laser $P_L$ [W]")
ax.set_ylim(0, 10)
ax.legend(frameon=False, loc="upper right")
sauver(fig, "01b_puissance_VDp")

# 2a: tension de decharge en fonction du courant
pressions = [15, 28, 40]
fig, ax = plt.subplots(figsize=TAILLE)
for k, p in enumerate(pressions):
    g = B[B.p_mbar == p].sort_values("I_mA")
    ax.plot(g.I_mA, g.VD_kV, ms=5, lw=1, label=f"$p$ = {p} mbar", **STY[k])
    V = vinf[p][0]
    ax.axhline(V, color="0.5", lw=0.8, ls=STY[k]["ls"])
    ax.text(39.5, V + 0.08, rf"$V_\infty$", va="bottom", ha="right", fontsize=9, color="0.3")
ax.set_xlabel("Courant $I$ [mA]")
ax.set_ylabel("Tension de décharge $V_D$ [kV]")
ax.set_xlim(0, 40)
ax.set_ylim(4, 11.8)
ax.legend(frameon=False, loc="upper right")
sauver(fig, "02a_tension_courant")

# 2b: admittance et ajustements
fig, ax = plt.subplots(figsize=TAILLE)
xx = np.linspace(8, 37, 50)
for k, p in enumerate(pressions):
    g = B[B.p_mbar == p].sort_values("I_mA")
    st = dict(STY[k]); st.pop("ls")
    ax.plot(g.I_mA, g.I_mA / g.VD_kV, ls="none", ms=5, label=f"$p$ = {p} mbar", **st)
    V, dV, a, b = vinf[p]
    ax.plot(xx, a * xx + b, color="k", lw=1, ls=STY[k]["ls"])
ax.set_xlabel("Courant $I$ [mA]")
ax.set_ylabel(r"Admittance $Y = I/V_D$ [$\mu$S]")
ax.set_xlim(0, 40)
ax.set_ylim(0, 8)
ax.legend(frameon=False, loc="upper left")
sauver(fig, "02b_admittance")

# 3a: puissance en fonction du courant
fig, ax = plt.subplots(figsize=TAILLE)
for k, p in enumerate(pressions):
    g = B[B.p_mbar == p].sort_values("I_mA")
    ax.errorbar(g.I_mA, g.PL_W, yerr=DPL, capsize=2, ms=5, lw=1,
                label=f"$p$ = {p} mbar", **STY[k])
ax.set_xlabel("Courant $I$ [mA]")
ax.set_ylabel("Puissance laser $P_L$ [W]")
ax.set_xlim(0, 37)
ax.set_ylim(0, 10)
ax.legend(frameon=False, loc="upper left")
sauver(fig, "03a_puissance_courant")

# 3b: efficacite en fonction du courant
fig, ax = plt.subplots(figsize=TAILLE)
for k, p in enumerate(pressions):
    g = B[(B.p_mbar == p) & (B.PL_W >= 0.5)].sort_values("I_mA")
    ax.errorbar(g.I_mA, 100 * g.eta, yerr=100 * g.deta, capsize=2, ms=5, lw=1,
                label=f"$p$ = {p} mbar", **STY[k])
ax.set_xlabel("Courant $I$ [mA]")
ax.set_ylabel(r"Efficacité $\eta = P_L/P_D$ [%]")
ax.set_xlim(0, 37)
ax.set_ylim(0, 5)
ax.legend(frameon=False, loc="lower right")
sauver(fig, "03b_efficacite_courant")

print("\nFigures ecrites dans", FIG)
