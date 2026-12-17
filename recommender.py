"""Лека препоръчваща система: content-based kNN върху характеристиките на дестинациите.

Идеята стъпка по стъпка:
1. Всяка дестинация от избраното летище става вектор от числа (features):
   разстояние, регион, море/град, брой компании, дял нискотарифни, дял сезонни,
   честота и (ако има събрани цени) медианна цена на 100 км.
2. Числата се стандартизират (StandardScaler), за да тежат еднакво.
3. „Профилът“ на потребителя е средното на векторите на харесаните дестинации
   или вектор, построен от плъзгачите с предпочитания.
4. NearestNeighbors с косинусово разстояние връща най-близките до профила дестинации.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import StandardScaler

LOWCOST = {"Ryanair", "Wizz Air", "easyJet", "Transavia", "Volotea", "Pegasus", "Jet2.com", "flydubai", "Norwegian"}

# Думи за обяснението „защо е препоръчано“: (когато профилът е над средното, когато е под средното)
WORDS = {
    "log_km": ("далечно", "близко"), "sea": ("море", "град"), "n_airlines": ("много компании", "малко компании"),
    "lowcost": ("нискотарифни", "класически компании"), "seasonal": ("сезонна линия", "целогодишна линия"),
    "log_freq": ("много полети", "малко полети"), "price100": ("скъпо на км", "евтино на км"),
    "reg_eu": ("Европа", None), "reg_me": ("Турция и Близкия изток", None), "reg_af": ("Африка", None), "reg_as": ("Азия", None),
}
# Имената на колоните на български (за таблицата с признаците)
LABELS = {
    "log_km": "разстояние", "sea": "море", "n_airlines": "брой компании", "lowcost": "нискотарифни",
    "seasonal": "сезонност", "log_freq": "честота", "price100": "цена на 100 км",
    "reg_eu": "Европа", "reg_me": "Турция и Близкия изток", "reg_af": "Африка", "reg_as": "Азия",
}


def features(routes: pd.DataFrame, links: pd.DataFrame, prices: pd.DataFrame | None = None) -> pd.DataFrame:
    """Таблица признаци, индексирана по IATA код. routes/links са от common.build("scheduled")."""
    lk = links.assign(lowcost=links["airline"].isin(LOWCOST))
    agg = lk.groupby("iata").agg(lowcost=("lowcost", "mean"), seasonal=("seasonal", "mean"))
    X = routes.set_index("iata")[["distance_km", "kind", "region", "n_airlines", "weekly_flights"]].join(agg)

    F = pd.DataFrame(index=X.index)
    F["log_km"] = np.log1p(X["distance_km"])
    F["sea"] = (X["kind"] == "sea").astype(float)
    F["n_airlines"] = X["n_airlines"].astype(float)
    F["lowcost"] = X["lowcost"].fillna(0)
    F["seasonal"] = X["seasonal"].fillna(1)
    freq = X["weekly_flights"].astype(float)
    F["log_freq"] = np.log1p(freq.fillna(freq.median() if freq.notna().any() else 2))
    for r in ["eu", "me", "af", "as"]:
        F[f"reg_{r}"] = (X["region"] == r).astype(float)

    if prices is not None and not prices.empty:
        p = prices.merge(routes[["iata", "distance_km"]], on="iata")
        p100 = (p["price"] / p["distance_km"] * 100).groupby(p["iata"]).median()
        if p100.notna().sum() >= 5:  # иначе признакът е само шум
            F["price100"] = p100.reindex(F.index).fillna(p100.median())
    # признак, който е еднакъв за всички (напр. само Европа от Пловдив), не носи информация
    return F.loc[:, F.std() > 0]


def fit(F: pd.DataFrame) -> tuple[StandardScaler, NearestNeighbors, np.ndarray]:
    scaler = StandardScaler().fit(F.values)
    Z = scaler.transform(F.values)
    nn = NearestNeighbors(metric="cosine").fit(Z)
    return scaler, nn, Z


def recommend(F: pd.DataFrame, profile: np.ndarray, k: int = 8, exclude: set[str] | None = None,
              weights: dict[str, float] | None = None) -> pd.DataFrame:
    """profile е в стандартизираното пространство. weights усилва/отслабва признаци (по подразбиране 1)."""
    scaler, _, Z = fit(F)
    w = np.array([(weights or {}).get(c, 1.0) for c in F.columns])
    Zw, pw = Z * w, profile * w
    nn = NearestNeighbors(metric="cosine").fit(Zw)
    dist, idx = nn.kneighbors(pw.reshape(1, -1), n_neighbors=len(F))
    out = pd.DataFrame({"iata": F.index[idx[0]], "similarity": 1 - dist[0]})
    if exclude:
        out = out[~out["iata"].isin(exclude)]
    out = out.head(k).reset_index(drop=True)
    out["why"] = [explain(Zw[F.index.get_loc(c)], pw, F.columns) for c in out["iata"]]
    return out


def explain(z: np.ndarray, profile: np.ndarray, cols) -> str:
    """Признаците, по които дестинацията е най-близо до профила и профилът е изразен (|стойност| е голяма)."""
    score = np.abs(profile) - np.abs(z - profile)
    words = []
    for i in np.argsort(-score):
        if len(words) == 3 or abs(profile[i]) <= 0.3:
            continue
        pos, neg = WORDS.get(cols[i], (cols[i], None))
        w = pos if profile[i] > 0 else neg
        if w:
            words.append(w)
    return ", ".join(words) or "общо сходство"


def profile_from_liked(F: pd.DataFrame, liked: list[str]) -> np.ndarray:
    scaler, _, Z = fit(F)
    return Z[[F.index.get_loc(c) for c in liked]].mean(axis=0)


def profile_from_prefs(F: pd.DataFrame, *, km: float, sea: float, lowcost: float, yearround: float,
                       busy: float, cheap: float, region: str | None) -> np.ndarray:
    """Строи „идеална“ дестинация от предпочитанията (стойности 0..1 от плъзгачите) и я стандартизира."""
    scaler, _, _ = fit(F)
    lo, hi = F.min(), F.max()
    ideal = {
        "log_km": np.log1p(km),
        "sea": sea,
        "n_airlines": lo["n_airlines"] + busy * (hi["n_airlines"] - lo["n_airlines"]),
        "lowcost": lowcost,
        "seasonal": 1 - yearround,
        "log_freq": lo["log_freq"] + busy * (hi["log_freq"] - lo["log_freq"]),
    }
    for r in ["eu", "me", "af", "as"]:
        if f"reg_{r}" in F:
            ideal[f"reg_{r}"] = F[f"reg_{r}"].mean() if region is None else float(r == region)
    if "price100" in F:
        ideal["price100"] = hi["price100"] - cheap * (hi["price100"] - lo["price100"])
    v = np.array([[ideal[c] for c in F.columns]])
    return scaler.transform(v)[0]
