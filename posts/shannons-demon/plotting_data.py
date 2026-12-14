
import numpy as np
import pandas as pd
import scipy.stats as ss

from coin_flip_with_riskless_asset_model import CoinFlipWithRisklessAssetModel




def generate_arithmetic_vs_geometric_data(
    coin_flip_model: CoinFlipWithRisklessAssetModel,
    num_points: int = 1001,
) -> pd.DataFrame:
    """The ladder of growth rates under W(f), across the allocation f.

    For each fraction f in [0, 1] placed in the risky asset (the rest in the
    riskless asset), tabulates the four rungs of the post's ledger, from the
    bottom up, all in nats per period:

    Chord:               (1 - f) W(0) + f W(1), the straight line between
                         the two assets' own growth rates
    Buy-and-Hold:        W_bh = max(W(0), W(1)), the growth rate of a
                         buy-and-hold strategy (the same at every f)
    Growth Rate:         W(f) = E[ln Y(f)]
    Mirage Growth Rate:  ln E[Y(f)], the growth rate of expected wealth

    and the gap from each rung to the next:

    phi_select:  W_bh - chord(f) >= 0
    phi_demon:   W(f) - W_bh, the one gap that changes sign: positive at f*,
                 negative where W falls below the buy-and-hold rate
    phi_mirage:  ln E[Y(f)] - W(f) >= 0, the drag

    so that chord(f) + phi_select + phi_demon + phi_mirage = ln E[Y(f)].

    Returns a tidy frame, one row per f, indexed by f.
    """
    f = np.linspace(0.0, 1.0, num_points)
    rows = []
    for fi in f:
        weights = np.array([1 - fi, fi])
        arithmetic = coin_flip_model.arithmetic_portfolio_gross_return(weights)  # E[Y]
        growth_rate = coin_flip_model.expected_log_portfolio_gross_return(weights)  # E[ln Y]
        rows.append((np.log(arithmetic), growth_rate))

    df = pd.DataFrame(rows, columns=["Mirage Growth Rate", "Growth Rate"])
    df.insert(0, "f", f)
    W_0, W_1 = df["Growth Rate"].iloc[0], df["Growth Rate"].iloc[-1]   # cash alone, the risky asset alone
    df["Buy-and-Hold"] = max(W_0, W_1)
    df["Chord"] = (1 - f) * W_0 + f * W_1
    df["phi_select"] = df["Buy-and-Hold"] - df["Chord"]
    df["phi_demon"] = df["Growth Rate"] - df["Buy-and-Hold"]
    df["phi_mirage"] = df["Mirage Growth Rate"] - df["Growth Rate"]
    return df.set_index("f")


def generate_no_loss_probability_data(
    coin_flip_model: CoinFlipWithRisklessAssetModel,
    num_periods: int,
) -> pd.DataFrame:
    """P(no loss) = P(S_n >= 1) over n = 1..num_periods, exact and bounded.

    The path avoids a loss iff the number of heads k in n flips is at least
    ``ceil(cut * n)``, where ``cut`` is the critical fraction of heads needed
    for a non-negative growth rate (the post's ``c``). Two series, indexed by
    period n:

    Exact:           the exact tail probability P(k >= ceil(cut * n)) via the
                     binomial survival function.
    Chernoff bound:  the large-deviation upper bound exp(-n * D_KL) -- the
                     dominant (exponential) factor of Sanov's bound, without
                     the loose (n+1)^2 prefactor. This is the Chernoff bound
                     for a binomial tail; it upper-bounds the exact probability
                     for every n while decaying at the same rate Sanov captures.

    D_KL is evaluated at the exact break-even fraction ``cut`` rather than at
    the integer-corrected ``ceil(cut*n)/n``: the no-loss event is {k/n >= cut},
    so exp(-n * D(cut || p)) is a valid bound at every n with a single rate --
    a straight line in log space -- at the price of being very slightly weaker
    than the per-n integer bound. Matches the value quoted in the post.
    """
    p = coin_flip_model.p
    cut = -np.log(coin_flip_model.gamma_tails) / (
        np.log(coin_flip_model.gamma_heads) - np.log(coin_flip_model.gamma_tails)
    )
    n = np.arange(1, num_periods + 1)
    heads_needed = np.ceil(cut * n)
    exact = ss.binom.sf(heads_needed - 1, n, p)   # P(k >= heads_needed)

    D_KL = cut * np.log(cut / p) + (1 - cut) * np.log((1 - cut) / (1 - p))
    chernoff = np.exp(-n * D_KL)

    return pd.DataFrame(
        {"Exact": exact, "Chernoff bound": chernoff},
        index=pd.RangeIndex(1, num_periods + 1, name="period"),
    )