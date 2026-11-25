---
title: Mean-reverting residuals and the s-score
subtitle: "A formulalens example: the statistical arbitrage model of Avellaneda and Lee (2010)"
date: 2026-11-25
---

```macros
\DeclareMathOperator{\Var}{Var}
```

**Source.** Marco Avellaneda and Jeong-Hyun Lee, *Statistical arbitrage in the U.S. equities
market*, Quantitative Finance 10(7), 761--782, 2010; working paper
[SSRN 1153505](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1153505), 2008. The model,
its estimation and the parameter values on this page are theirs. The text is ours, and the
notation is adapted where the paper uses one letter for two things. The numbers on the right of
equations are the paper's equation numbers, and "paper §" points to its sections, both as in
the working paper's version of June 15, 2009.

## 1. Factors

The universe is the $N$ U.S. stocks with a market capitalisation above USD 1 billion on the
trade date. For stock $i$, $S_{i,k}$ is the dividend-adjusted close $k$ trading days before the
trade date and $R_{i,k}$ the return from that close to the next, over a window of $M = 252$
days (paper §2.1):

$$
R_{i,k} = \frac{S_{i,k-1} - S_{i,k}}{S_{i,k}}, \qquad k = 1, \dots, M.
$$

Standardising puts every stock on the same scale,

$$
Y_{i,k} = \frac{R_{i,k} - \bar R_i}{\bar\sigma_i}, \qquad
\bar R_i = \frac{1}{M} \sum_{k=1}^{M} R_{i,k}, \qquad
\bar\sigma_i^2 = \frac{1}{M-1} \sum_{k=1}^{M} \big(R_{i,k} - \bar R_i\big)^2,
$$

and the empirical correlation matrix of the standardised returns is

$$
\rho_{i,l} = \frac{1}{M-1} \sum_{k=1}^{M} Y_{i,k}\, Y_{l,k}.
$$ (8)

Its eigenvalues in decreasing order are $N \ge \lambda_1 > \lambda_2 \ge \dots \ge \lambda_N \ge 0$
(the trace of $\rho$ is $N$), with unit eigenvectors
$v^{(j)} = \big(v^{(j)}_1, \dots, v^{(j)}_N\big)$. Eigenportfolio $j$ holds

$$
Q^{(j)}_i = \frac{v^{(j)}_i}{\bar\sigma_i}
$$

dollars of stock $i$, and its daily return is the factor return

$$
F_{j,k} = \sum_{i=1}^{N} Q^{(j)}_i R_{i,k}, \qquad j = 1, \dots, J.
$$ (9)

The paper keeps $J = 15$ factors or, in a variant, the smallest $J$ whose eigenvalues explain
55% of the variance: $\lambda_1 + \dots + \lambda_J \ge 0.55\, N$ (paper §5.4). Its other choice
of factors is one sector ETF per stock, out of 15 sector ETFs; then $J = 1$ and $F$ is the
return of the stock's sector ETF (paper §2.3).

## 2. Residuals

In continuous time, each stock's return is a drift, its exposure to the factors and a residual
$X_i(t)$ (paper §3):

$$
\frac{\mathrm{d}S_i(t)}{S_i(t)} = \alpha_i\, \mathrm{d}t
  + \sum_{j=1}^{J} \beta_{i,j}\, \frac{\mathrm{d}I_j(t)}{I_j(t)} + \mathrm{d}X_i(t),
$$ (10)

where $I_j(t)$ is the value of factor portfolio $j$.[^limit] The residual is an
Ornstein--Uhlenbeck process,

$$
\mathrm{d}X_i(t) = \kappa_i \big(m_i - X_i(t)\big)\, \mathrm{d}t + \sigma_i\, \mathrm{d}W_i(t),
\qquad \kappa_i > 0,
$$ (12)

pulled back to its mean $m_i$ at speed $\kappa_i$, over a time scale $\tau_i = 1/\kappa_i$ in
years. In equilibrium $X_i(t)$ is normal with mean $m_i$ and standard deviation
$\sigma_{eq,i} = \sigma_i / \sqrt{2\kappa_i}$ (paper eq. 14 and §4.1).

[^limit]: The working paper's (10) runs this sum to $N$, the number of stocks; it runs over
    the factors.

**Estimation** (paper appendix). Every day, each stock's returns over the last 60 trading days
are regressed on the factor returns,

$$
R_{i,n} = \beta_{0,i} + \sum_{j=1}^{J} \beta_{i,j} F_{j,n} + \epsilon_{i,n}, \qquad n = 1, \dots, 60,
$$

with the days of this window numbered in date order, so that $n = 60$ is the trade date. The
intercept gives the drift, $\alpha_i = 252\, \beta_{0,i}$, and the residuals add up to a
discrete version of $X_i(t)$:

$$
X_{i,n} = \sum_{n'=1}^{n} \epsilon_{i,n'}, \qquad X_{i,60} = 0,
$$

the last because the residuals of a regression with an intercept sum to zero. A regression of
each day's value on the day before's then fits the process. One day is $1/252$ of a year, so in

$$
X_{i,n+1} = a_i + b_i X_{i,n} + \zeta_{i,n+1}, \qquad n = 1, \dots, 59,
$$

the coefficients are

$$
a_i = m_i \big(1 - \mathrm{e}^{-\kappa_i/252}\big), \qquad
b_i = \mathrm{e}^{-\kappa_i/252}, \qquad
\Var(\zeta_i) = \sigma_i^2\, \frac{1 - \mathrm{e}^{-2\kappa_i/252}}{2\kappa_i},
$$

which give the parameters back:

$$
\kappa_i = -252 \log b_i, \qquad m_i = \frac{a_i}{1 - b_i}, \qquad
\sigma_i = \sqrt{\frac{2\kappa_i \Var(\zeta_i)}{1 - b_i^2}}, \qquad
\sigma_{eq,i} = \sqrt{\frac{\Var(\zeta_i)}{1 - b_i^2}}.
$$ (21)

The model needs mean reversion that is fast compared with the window: a stock is traded only
if $\tau_i$ is under half the window, 30 days, that is $\kappa_i > 252/30 = 8.4$ or
$b_i < 0.9672$ (paper §4 and appendix). Otherwise it is not traded, and an open position in it
is closed (paper §5).

## 3. Signal

The s-score is the distance of the residual from its equilibrium, in equilibrium standard
deviations (paper §4.1):

$$
s_i = \frac{X_i(t) - m_i}{\sigma_{eq,i}}.
$$ (15)

In practice the paper centres the means across stocks, since stocks should be fairly priced on
average, and found the centred means consistently better in back-tests (paper §5.1):

$$
\bar m_i = m_i - \frac{1}{N} \sum_{l=1}^{N} m_l.
$$ (18)

Read on the trade date, where $X_{i,60} = 0$, the s-score is then

$$
s_i = \frac{X_{i,60} - \bar m_i}{\sigma_{eq,i}} = -\frac{\bar m_i}{\sigma_{eq,i}}.
$$ (22)

Positions open and close on the s-score (paper eq. 16):

| position | trade | open when | close when |
|:--|:--|:--|:--|
| long | buy one dollar of stock $i$, sell $\beta_{i,j}$ dollars of each factor $j$ | $s_i < -\bar s_{bo}$ | $s_i > -\bar s_{sc}$ |
| short | sell one dollar of stock $i$, buy $\beta_{i,j}$ dollars of each factor $j$ | $s_i > \bar s_{so}$ | $s_i < \bar s_{bc}$ |

The cut-offs are $\bar s_{bo} = \bar s_{so} = 1.25$, $\bar s_{bc} = 0.75$ and
$\bar s_{sc} = 0.50$, chosen on simulations of 2000--2004 (paper §4.1). A position is all or
nothing: the full amount goes in when a signal opens it and comes out when the s-score closes
it (paper §5).

Keeping the drift gives the modified s-score (paper §4.2),

$$
s_{mod,i} = s_i - \frac{\alpha_i}{\kappa_i\, \sigma_{eq,i}} = s_i - \frac{\alpha_i\, \tau_i}{\sigma_{eq,i}},
$$ (17)

which makes a short harder to open when the residual drifts up and easier when it drifts down.
The paper finds the effect small and reports no back-tests with it.

## 4. Trading time

A variant measures mean reversion in traded volume instead of calendar time (paper §6). Each
daily return is scaled by the day's volume relative to its recent average,

$$
\hat R_{i,n} = R_{i,n}\, \frac{\bar V_{i,n}}{V_{i,n}},
$$ (20)

where $V_{i,n}$ is the number of shares traded on day $n$ and $\bar V_{i,n}$ its average over a
trailing window of ten trading days. A move on heavy volume shrinks, so the strategy is slower
to bet against it, and a move on light volume grows. The estimation of section 2 then uses
$\hat R_{i,n}$ in place of $R_{i,n}$. In the paper this improves the ETF-based strategies and
does little for the PCA-based ones.

## 5. Back-test settings

From paper §5:

- The regressions and the s-scores are recomputed every day, and every trade is done at that
  day's close, the same close that enters the s-score.
- Each trade costs 5 basis points, 10 for a round trip.
- Each position is the same fraction of equity, set for 2+2 leverage (two dollars long and two
  short per dollar of equity): 2% of equity per position with 100 stocks long and 100 short.
- PCA books are hedged daily to zero beta with SPY, the S&P 500 tracker; books built on sector
  ETFs are hedged sector by sector with the ETFs.
- The PCA back-tests start in 1997, after one year of data for the first correlation matrix;
  those with sector ETFs start in 2002, when most of the ETFs existed.

## Symbols

```notation
# Indices
index i: stock, $i = 1, \dots, N$
index l: another stock, in sums and correlations over stocks
index j: factor, $j = 1, \dots, J$
index k: trading day in the correlation window, counted back from the trade date ($S_{i,0}$ is the trade date's close)
index n: trading day in the 60-day estimation window, in date order ($n = 60$ is the trade date)
index t: time, in years

# Data
S[i,k]: closing price, $k$ trading days before the trade date
    data: daily closes, adjusted for dividends
V[i,n]: shares traded on day $n$
    data: daily share volume
N: number of stocks
    data: the U.S. stocks with a market capitalisation above USD 1 billion on the trade date

# Factors
M: length of the correlation window, in trading days
    = 252
R[i,k]: daily return, close to close
    = \frac{S_{i,k-1} - S_{i,k}}{S_{i,k}}
\bar R[i]: mean daily return over the correlation window
    = \frac{1}{M} \sum_{k=1}^{M} R_{i,k}
\bar\sigma[i]: standard deviation of daily returns over the correlation window
    = \sqrt{\frac{1}{M-1} \sum_{k=1}^{M} \big(R_{i,k} - \bar R_i\big)^2}
Y[i,k]: standardised return
    = \frac{R_{i,k} - \bar R_i}{\bar\sigma_i}
\rho[i,l]: correlation of the returns of stocks $i$ and $l$
    = \frac{1}{M-1} \sum_{k=1}^{M} Y_{i,k}\, Y_{l,k}
\lambda[j]: $j$-th largest eigenvalue of $\rho$
    = the eigenvalues of $\rho$ in decreasing order, $N \ge \lambda_1 > \lambda_2 \ge \dots \ge \lambda_N \ge 0$
v^{(j)}[i]: component $i$ of eigenvector $j$
    = the unit eigenvector of $\rho$ for the eigenvalue $\lambda_j$
J: number of factors
    = 15; in a variant, the smallest number whose eigenvalues explain 55% of the variance, $\lambda_1 + \dots + \lambda_J \ge 0.55\, N$
Q^{(j)}[i]: dollars of stock $i$ in eigenportfolio $j$
    = \frac{v^{(j)}_i}{\bar\sigma_i}
F[j,k]: return of factor $j$
    = \sum_{i=1}^{N} Q^{(j)}_i R_{i,k}
    note: with sector ETFs as factors, $J = 1$ and $F$ is the return of the stock's sector ETF
I[j]: value of factor portfolio $j$, an eigenportfolio or a sector ETF

# Residual
\beta[i,j]: loading of stock $i$ on factor $j$
    = the slope on $F_{j,n}$ in the least-squares regression of $R_{i,n}$ on $F_{1,n}, \dots, F_{J,n}$ and a constant, over $n = 1, \dots, 60$
\beta_0[i]: intercept of the regression on the factors
    = the constant in the least-squares regression of $R_{i,n}$ on the factor returns $F_{j,n}$, over $n = 1, \dots, 60$
\alpha[i]: drift of the residual, per year
    = 252\, \beta_{0,i}
\epsilon[i,n]: residual of the regression on day $n$
    = R_{i,n} - \beta_{0,i} - \sum_{j=1}^{J} \beta_{i,j} F_{j,n}
X[i,n]: residual process: the cumulated residuals, a discrete version of $X_i(t)$
    = \sum_{n'=1}^{n} \epsilon_{i,n'}
    note: $X_{i,60} = 0$, because the regression has an intercept
W[i]: standard Brownian motion, the noise in $X_i(t)$
a[i]: intercept of the regression of $X_{i,n+1}$ on $X_{i,n}$
    = the constant in the least-squares regression of $X_{i,n+1}$ on $X_{i,n}$, over $n = 1, \dots, 59$
b[i]: slope of the regression of $X_{i,n+1}$ on $X_{i,n}$
    = the slope in the least-squares regression of $X_{i,n+1}$ on $X_{i,n}$, over $n = 1, \dots, 59$
\zeta[i,n]: error of that regression on day $n$
    = X_{i,n} - a_i - b_i X_{i,n-1}
\kappa[i]: speed of mean reversion, per year
    = -252 \log b_i
    note: the stock is traded only if $\kappa_i > 252/30 = 8.4$
m[i]: equilibrium mean of $X_i(t)$
    = \frac{a_i}{1 - b_i}
\sigma[i]: volatility of $X_i(t)$, per square root of a year
    = \sqrt{\frac{2\kappa_i \Var(\zeta_i)}{1 - b_i^2}}
\sigma_{eq}[i]: equilibrium standard deviation of $X_i(t)$
    = \sqrt{\frac{\Var(\zeta_i)}{1 - b_i^2}}
    note: equal to $\sigma_i / \sqrt{2\kappa_i}$
\tau[i]: mean-reversion time, in years
    = 1/\kappa_i

# Signal
\bar m[i]: equilibrium mean, centred across stocks
    = m_i - \frac{1}{N} \sum_{l=1}^{N} m_l
s[i]: s-score on the trade date, in equilibrium standard deviations from equilibrium
    = \frac{X_{i,60} - \bar m_i}{\sigma_{eq,i}} = -\frac{\bar m_i}{\sigma_{eq,i}}
    note: uses the trade date's close, which is also the price the paper's back-test trades at
s_{mod}[i]: s-score corrected for the drift
    = s_i - \frac{\alpha_i}{\kappa_i\, \sigma_{eq,i}}
\bar s_{bo}: cut-off to buy to open a long, when $s_i < -\bar s_{bo}$
    = 1.25
\bar s_{so}: cut-off to sell to open a short, when $s_i > \bar s_{so}$
    = 1.25
\bar s_{bc}: cut-off to buy back a short, when $s_i < \bar s_{bc}$
    = 0.75
\bar s_{sc}: cut-off to sell out a long, when $s_i > -\bar s_{sc}$
    = 0.50

# Trading time
\bar V[i,n]: typical daily volume
    = the average of $V_{i,n}$ over a trailing window of ten trading days
    note: the paper does not say whether the window includes day $n$
\hat R[i,n]: return in trading time
    = R_{i,n}\, \frac{\bar V_{i,n}}{V_{i,n}}
```
