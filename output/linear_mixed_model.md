# Discussion topics across victim groups

We compare eight discussion topics across three victim groups in 12
public transit cases. The analysis treats top-level comments and replies
alike. It uses 297,018 observed labels from 37,297 comments on 28
videos.

## Covariance selection

We fit nine multivariate linear mixed models by REML using the modular
interface of `lme4`. Each comment has a vector of topic indicators
$Y_{ijk}=\beta_{g(i)}+u_i+v_{ij}+\varepsilon_{ijk}$. Case and video
random intercepts have covariances $C$ and $V$. Residuals have a
separate unstructured covariance $E_g$ in each group. The Gaussian
working model treats these random terms as independent across units and
levels. We use the known components of each response, including
partially labeled comments. The two letters identify the case and video
covariance structures, respectively. S denotes spherical, D diagonal and
U unstructured. We use $\mathrm{AIC}_R = -2\ell_R + 2K$, where $K$
counts the free covariance parameters.

| Model | Covariance parameters | REML logLik |      AIC |  ΔAIC |
|:------|----------------------:|------------:|---------:|------:|
| DU    |                   152 |   -48207.89 | 96719.77 |  0.00 |
| DD    |                   124 |   -48242.24 | 96732.48 | 12.71 |
| UU    |                   180 |   -48187.88 | 96735.76 | 15.99 |
| SU    |                   145 |   -48226.73 | 96743.46 | 23.69 |
| UD    |                   152 |   -48223.22 | 96750.45 | 30.67 |
| SD    |                   117 |   -48260.44 | 96754.87 | 35.10 |
| DS    |                   117 |   -48268.28 | 96770.56 | 50.79 |
| US    |                   145 |   -48249.68 | 96789.36 | 69.59 |
| SS    |                   110 |   -48288.76 | 96797.51 | 77.74 |

**We select DU for subsequent analyses.** Its AIC is 12.71 points below
the next best model, DD. DU uses a diagonal case covariance and an
unstructured video covariance.

## Wald tests under DU

Let $\beta_g$ contain the eight mean topic mention rates for victim
group $g$. The matrix $H=I_8-\mathbf{1}\mathbf{1}^{\top}/8$ subtracts
each group's average across topics.

- **Mean rates** $H_{01}\colon \beta_1=\beta_2=\beta_3$.
- **Centered profiles** $H_{02}\colon H\beta_1=H\beta_2=H\beta_3$.

Stack the three vectors in $\beta$. For each null, let $L$ contain
independent contrasts comparing group 1 with groups 2 and 3. With
$\widehat V=\widehat{\mathrm{Var}}(\hat\beta)$ from the full DU fit,

$$
W=(L\hat\beta)^\top(L\widehat V L^\top)^{-1}(L\hat\beta),
\qquad \mathrm{df}=\mathrm{rank}(L).
$$

Centering leaves seven independent topic contrasts per group comparison,
so the degrees of freedom fall from $2\times8=16$ to $2\times7=14$.

For each null, we simulated $B=9{,}999$ Gaussian samples from its
constrained REML fit, preserving the case and video structure and
missing labels. We refit the full DU model by REML to each sample and
counted how often $W_b^*\ge W_{\mathrm{obs}}$.

$$
p_{\mathrm{boot}}=\frac{1+\sum_{b=1}^{B}\mathbf{1}\{W_b^*\ge W_{\mathrm{obs}}\}}{B+1}.
$$

| Test              |  Wald W |  df | Exceedances | Bootstrap p |
|:------------------|--------:|----:|------------:|------------:|
| Mean rates        | 17.7701 |  16 |        5431 |      0.5432 |
| Centered profiles | 11.9651 |  14 |        7207 |      0.7208 |

At the 5% level, neither test detected a group difference in the 12
cases.

## Exact sample variance decomposition

We use the 35,982 comments with all eight topic labels observed. Let $N$
be their total count. We compare two ways to weight comment $r$ in case
$i$.

- **Equal comment weights** assign $w_r=1/N$ to each comment.
- **Equal case weights** assign $w_r=1/(12n_i)$ to each of the $n_i$
  complete comments in case $i$. Each case receives weight $1/12$. Since
  each ethnic group has four cases, equal case weights give each group
  the same total weight of $4/12=1/3$.

For comment $r$, let $m_{r,0},\ldots,m_{r,4}$ be the weighted overall
mean $\bar y_w$, its group mean, case mean, video mean and observed
vector $y_r$. Write $d_{r,\ell}=m_{r,\ell}-m_{r,\ell-1}$. Each change
sums to zero within its parent unit under the same weights, so the cross
terms vanish exactly.

$$
S_T = \sum_r w_r(y_r-\bar y_w)(y_r-\bar y_w)^\top
= \sum_{\ell=1}^4 S_\ell,
\qquad S_\ell = \sum_r w_r d_{r,\ell}d_{r,\ell}^\top.
$$

Each share is $\operatorname{tr}(S_\ell)/\operatorname{tr}(S_T)$.

| Source | Equal comment weights (trace) | Share (%) | Equal case weights (trace) | Share (%) |
|:----------------|--------------------:|-------:|------------------:|-------:|
| Between victim groups | 0.00670 | 0.76 | 0.00604 | 0.67 |
| Cases within groups | 0.01804 | 2.06 | 0.04026 | 4.48 |
| Videos within cases | 0.00716 | 0.82 | 0.00693 | 0.77 |
| Comments within videos | 0.84559 | 96.37 | 0.84463 | 94.07 |
| Total | 0.87748 | 100.00 | 0.89786 | 100.00 |

Most variation occurs among comments on the same video. Of the combined
group and case variation, cases account for 72.93% with equal comment
weights and 86.96% with equal case weights.
