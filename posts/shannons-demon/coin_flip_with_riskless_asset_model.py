from dataclasses import dataclass
import warnings
from numpy.typing import NDArray

import numpy as np
import scipy.optimize as opt


@dataclass(frozen=True)
class CoinFlipWithRisklessAssetModel:

    '''
    A dataclass to hold the parameters of a two-asset portfolio, containing
    one riskless asset and one risky asset, which is modeled as a coin flip.
    The risky asset has two possible gross returns, gamma_heads and gamma_tails,
    which occur with probabilities p and 1 - p, respectively. The riskless asset
    has a gross return of r.

    The tails gross return is given either directly, as gamma_tails, or through
    alpha = gamma_heads * gamma_tails, the gross return of a single
    heads-then-tails round trip: alpha = 1 is the "fair" coin (the risky asset
    has zero geometric drift when p = 1/2), and larger alpha is a more
    favourable risky asset. Give one or the other (both only if they agree);
    with neither, alpha = 1. After construction both are set. We require
    0 < gamma_tails < gamma_heads, i.e. 0 < alpha < gamma_heads**2.

    We consider the random variable
    X = (gross_return_of_riskless_asset, gross_return_of_risky_asset). The portfolio
    gross return Y is given by the dot product of the weights vector [1 - f, f]
    and the returns vector [r, gamma_heads] if heads occurs, and by the dot
    product of the weights vector [1 - f, f] and the returns vector
    [r, gamma_tails] if tails occurs. In other words, Y = CRP . X.

    NB: The probability vector and the CRP are ordered such that the first element
    corresponds to tails and the second element corresponds to heads.
    '''

    gamma_heads: float # gross returns of heads
    p: float # probability of heads
    alpha: float | None = None # round trip gamma_heads*gamma_tails; give this or gamma_tails (neither: 1.0)
    r: float=1.0 # gross returns of riskless asset
    gamma_tails: float | None = None # gross returns of tails; give this or alpha

    def __post_init__(self):

        if not self.gamma_heads > 0:
            raise ValueError(f"gamma_heads must be greater than 0, but got {self.gamma_heads}.")
        # Fill in whichever of alpha and gamma_tails was not given. The dataclass
        # is frozen, hence object.__setattr__.
        if self.gamma_tails is None:
            alpha = 1.0 if self.alpha is None else self.alpha
            object.__setattr__(self, "alpha", alpha)
            object.__setattr__(self, "gamma_tails", alpha/self.gamma_heads)
        elif self.alpha is None:
            object.__setattr__(self, "alpha", self.gamma_heads*self.gamma_tails)
        elif not np.isclose(self.alpha, self.gamma_heads*self.gamma_tails):
            raise ValueError(f"alpha ({self.alpha}) and gamma_tails ({self.gamma_tails}) disagree: alpha must equal gamma_heads*gamma_tails = {self.gamma_heads*self.gamma_tails}. Give one or the other.")
        if not self.gamma_heads > 1:
            warnings.warn(f"gamma_heads is {self.gamma_heads}, which is not greater than 1. Typically, gamma_heads should be greater than 1. Are you sure you want to proceed?")
        if not 0 <= self.p <= 1:
            raise ValueError(f"p must be in the interval [0, 1], but got {self.p}.")
        if not self.alpha > 0:
            raise ValueError(f"alpha must be greater than 0, but got {self.alpha}.")
        if not self.alpha < self.gamma_heads**2:
            raise ValueError(f"alpha is {self.alpha}, which is not less than (gamma_heads)^2 = {self.gamma_heads**2}. alpha should be less than (gamma_heads)^2 in order for gamma_heads > gamma_tails.")
        if not self.r > 0:
            raise ValueError(f"r must be greater than 0, but got {self.r}.")
        # The E[risky] > r check only concerns a genuine coin (both outcomes
        # possible), and the 0 < p < 1 guard also avoids dividing by p or by
        # (1 - p) below when p hits an endpoint.
        if 0 < self.p < 1 and self.gamma_heads < self.r/self.p:
            min_alpha_for_favourable_risky = self.gamma_heads*(self.r - self.p*self.gamma_heads)/(1 - self.p)
            if self.alpha <= min_alpha_for_favourable_risky:
                warnings.warn(f"When gamma_heads < r/p, alpha must be greater than {min_alpha_for_favourable_risky} for the expected gross return of the risky asset to be greater than r, but got {self.alpha}. Are you sure you want to proceed?")

    @property
    def probabilities_vector(self) -> NDArray[np.float64]:
        '''Returns [1 - p, p].'''
        return np.array([1 - self.p, self.p])
    @property
    def expected_gross_return_of_risky_asset(self) -> float:
        '''Returns p*gamma_heads + (1 - p)*gamma_tails.'''
        return self.p*self.gamma_heads + (1 - self.p)*self.gamma_tails
    @property
    def gross_returns_vector_if_heads(self) -> NDArray[np.float64]:
        '''Returns X when X = [r, gamma_heads].'''
        return np.array([self.r, self.gamma_heads])
    @property
    def gross_returns_vector_if_tails(self) -> NDArray[np.float64]:
        '''Returns X when X = [r, gamma_tails].'''
        return np.array([self.r, self.gamma_tails])
    @property
    def expected_gross_returns_vector(self) -> NDArray[np.float64]:
        '''Returns mu, which is the mean of the gross returns vector, given by p*[r, gamma_heads] + (1 - p)*[r, gamma_tails].'''
        return self.p*self.gross_returns_vector_if_heads + (1 - self.p)*self.gross_returns_vector_if_tails

    def expected_gross_return_of_portfolio(self, CRP: NDArray[np.float64]) -> float:
        '''Returns E[Y] = E[CRP . X] = CRP dot E[X].'''
        return (CRP @ self.expected_gross_returns_vector).item()

    def portfolio_gross_return_if_heads(self, CRP: NDArray[np.float64]) -> float:
        '''Returns the dot product of the CRP and the returns vector [r, gamma_heads].'''
        return (CRP @ self.gross_returns_vector_if_heads).item()

    def portfolio_gross_return_if_tails(self, CRP: NDArray[np.float64]) -> float:
        '''Returns the dot product of the CRP and the returns vector [r, gamma_tails].'''
        return (CRP @ self.gross_returns_vector_if_tails).item()

    def log_portfolio_gross_returns(self, CRP: NDArray[np.float64]) -> NDArray[np.float64]:
        '''Returns the log of the portfolio gross returns for tails and heads, which is a length-2 vector.'''
        t = self.portfolio_gross_return_if_tails(CRP)
        h = self.portfolio_gross_return_if_heads(CRP)
        return np.log(np.array([t, h]))

    def expected_log_portfolio_gross_return(self, CRP: NDArray[np.float64]) -> float:
        '''Returns E[log(Y)] = E[log(CRP . X)]'''
        return (self.probabilities_vector @ self.log_portfolio_gross_returns(CRP)).item()

    def growth_rate(self, CRP: NDArray[np.float64]) -> float:
        '''An alias for expected_log_portfolio_gross_return.'''
        return self.expected_log_portfolio_gross_return(CRP)

    def arithmetic_portfolio_gross_return(self, CRP: NDArray[np.float64]) -> float:
        '''An alias for expected_gross_return_of_portfolio.'''
        return self.expected_gross_return_of_portfolio(CRP)

    def geometric_portfolio_gross_return(self, CRP: NDArray[np.float64]) -> float:
        '''Returns exp(E[log(Y)])'''
        return float(np.exp(self.growth_rate(CRP)))

    @property
    def growth_optimal_allocation(self) -> float:
        '''
        The growth-optimal fraction f* to hold in the risky asset, in closed form.

        Maximizing the growth rate
            W(f) = p*log(r + f*(gamma_heads - r)) + (1 - p)*log(r - f*(r - gamma_tails))
        over f, its unique interior critical point is
            f* = r*(E[gamma] - r) / ((gamma_heads - r)*(r - gamma_tails)),
        where E[gamma] = p*gamma_heads + (1 - p)*gamma_tails is the risky asset's
        expected gross return. W is strictly concave when gamma_tails < r < gamma_heads,
        so this critical point is the unique unconstrained maximizer.

        This is the UNCONSTRAINED optimum, so it may fall outside [0, 1] -- a levered
        (f > 1) or short (f < 0) position. It equals
        solve_growth_rate_maximization_problem().x exactly when it lies in [0, 1];
        outside that interval, the bounded solver clips to the nearer endpoint while
        this value does not.

        Raises
        ------
        ValueError
            If gamma_tails >= r or r >= gamma_heads, so the risky asset does not
            straddle the risk-free return. W is then monotonic in f rather than
            interior-peaked, its optimum sits at a boundary, and this interior
            formula does not apply.
        '''
        risky_edge_on_heads = self.gamma_heads - self.r  # gamma_h - r
        riskfree_edge_on_tails = self.r - self.gamma_tails  # r - gamma_t
        if risky_edge_on_heads <= 0 or riskfree_edge_on_tails <= 0:
            raise ValueError(
                f"The closed-form growth-optimal allocation requires "
                f"gamma_tails < r < gamma_heads (got gamma_tails={self.gamma_tails}, "
                f"r={self.r}, gamma_heads={self.gamma_heads}); otherwise the growth "
                f"rate is monotonic in f and its optimum is at a boundary."
            )
        numerator = self.r*(self.expected_gross_return_of_risky_asset - self.r)
        return numerator/(risky_edge_on_heads*riskfree_edge_on_tails)

    def solve_growth_rate_maximization_problem(self) -> opt.OptimizeResult:
        # Bounds f to [0, 1]: the optimal Kelly fraction is sought with no
        # leverage (f <= 1) and no shorting of either asset (f >= 0).
        # For the unconstrained closed form (equal to this when the optimum
        # lies in [0, 1]), see the growth_optimal_allocation property above.
        return opt.minimize_scalar(
            lambda f: -self.growth_rate(np.array([1 - f, f])),
            bounds=(0.0, 1.0),
            method='bounded'
            )     # type: ignore

    def generate_random_gross_returns(self, rng: np.random.Generator, num_periods: int, num_paths: int=1) -> NDArray[np.float64]:
        '''
        Generates a 3D array of shape (num_paths, 2, num_periods) containing random gross returns for the riskless and risky
        assets. The gross returns for the risky asset are generated according to the coin flip model, while the gross returns
        for the riskless asset are constant and equal to r. The gross return at position (i, j, k) corresponds to the gross
        return of asset j in path i at time k. This method works by essentially pasting two matrices of shape
        (num_paths, num_periods) together along a new axis: one matrix contains the gross returns of the riskless asset, and the
        other matrix contains the gross returns of the risky asset, which are generated according to the coin flip model.
        '''
        random_coin_flip_gross_returns = rng.choice([self.gamma_tails, self.gamma_heads], size=(num_paths, num_periods), p=self.probabilities_vector)
        riskless_asset_gross_returns = np.full((num_paths, num_periods), self.r)
        return np.stack((riskless_asset_gross_returns, random_coin_flip_gross_returns), axis=1)