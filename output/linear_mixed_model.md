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
levels. Two comments from different cases have zero covariance. Two
distinct comments share $C$ if they are on different videos of the same
case and $C+V$ if they are on the same video. Each comment has
covariance $C+V+E_{g(i)}$. We retain all observed components, including
those of partially labeled comments.

The two letters identify the case and video covariance structures,
respectively. S denotes spherical, D diagonal and U unstructured. We use
$\mathrm{AIC}_R = -2\ell_R + 2K$, where $K$ counts the free covariance
parameters.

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

**We select DU for the Wald tests.** Its AIC is 12.71 points below the
next best model, DD. DU uses a diagonal case covariance and an
unstructured video covariance.

## Wald tests under DU

Let $\beta_g$ contain the eight mean topic mention rates for victim
group $g$. The matrix $H=I_8-\mathbf{1}\mathbf{1}^{\top}/8$ subtracts
each group's average across topics.

- **Mean equality** $H_{01}\colon \beta_1=\beta_2=\beta_3$.
- **Profile parallelism** $H_{02}\colon H\beta_1=H\beta_2=H\beta_3$.
  This allows a common shift across all eight topics in each group,
  $\beta_g=\mu+\alpha_g\mathbf{1}_8$ with $\alpha_1=0$.

Stack the three group means in $\beta$. Compare group 1 with groups 2
and 3 using
$G=\left(\begin{smallmatrix}1&-1&0\\1&0&-1\end{smallmatrix}\right)$. The
two nulls are $L\beta=0$ with

$$
L_1=G\otimes I_8,\qquad L_2=G\otimes Q,\qquad
Q=[I_7\;\;-\mathbf{1}_7].
$$

Subtracting the eighth topic from each of the first seven gives the same
contrast space as centering. The code uses orthonormal Helmert contrasts
for that space. This change of basis leaves the Wald statistic
unchanged. The two matrices have ranks 16 and 14.

Let $y$, $X$ and $\Omega$ denote the observed responses, their design
matrix and their marginal covariance. For known $\Omega$, generalized
least squares gives

$$
K_\beta=(X^\top\Omega^{-1}X)^{-1},\qquad
\hat\beta=K_\beta X^\top\Omega^{-1}y.
$$

Under the Gaussian null, $L\hat\beta$ has mean zero and covariance
$LK_\beta L^\top$, so its squared Mahalanobis distance follows
$\chi^2_{\operatorname{rank}(L)}$ when $\Omega$ is known. We estimate
$\Omega$ by REML in the full DU model and use the plug-in statistic

$$
W=(L\hat\beta)^\top(L\widehat K_\beta L^\top)^{-1}(L\hat\beta).
$$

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
cases. The bootstrap keeps DU fixed and uses estimated null covariances,
so its calibration is approximate.

## Supplementary paired sign-flip tests

For each topic, we average the known labels within each video, then give
each video in a case equal weight. This yields an eight-dimensional
vector $X_i$ for case $i$. We use $Z_i=X_i$ for $H_{01}$ and $Z_i=HX_i$
for $H_{02}$. Neither test uses the covariance estimates or the AIC
ranking.

We sort case codes within groups 1 (Asian), 2 (Black) and 3 (White). In
the order 1--2, 1--3, 2--3, we pair the first two unused cases in each
group in order. This rule uses no topic rates. Each case appears once.

| Groups | Pair 1 | Pair 2 |
|:-------|:-------|:-------|
| 1--2   | CW-JN  | JL-NW  |
| 1--3   | MG-IZ  | TH-JV  |
| 2--3   | RH-NT  | TB-RY  |

For pair $k=(i_k,j_k)$, let $D_k=Z_{i_k}-Z_{j_k}$ and let
$a_{kg}=\mathbf{1}\{g(i_k)=g\}-\mathbf{1}\{g(j_k)=g\}$. Each difference
contributes to its two groups with opposite signs. We flip the entire
vector together and sum the squared lengths of the three group totals.

$$
T(s)=\sum_{g=1}^3\left\|\sum_{k=1}^6 a_{kg}s_kD_k\right\|_2^2,\qquad
p_{\mathrm{flip}}=\frac{1}{64}\sum_{s\in\{-1,1\}^6}
\mathbf{1}\{T(s)\geq T(\mathbf{1})\}.
$$

The count includes the observed sign pattern and all ties. For a fixed
matching, independent differences symmetric about zero are invariant
under these 64 sign changes. Under the relevant null, the Gaussian
working model with fixed video sizes and label masks implies this
symmetry even when case covariances differ. Under this invariance, each
test controls its finite-sample Type I error at the nominal level, as in
[Canay, Romano and Shaikh
(2017)](https://ivancanay.com/papers/randomization-tests-symmetry-2017.pdf).
Equality of means alone does not imply symmetry for binary labels.

| Test              | Observed T | At least as large | Patterns | Sign-flip p |
|:------------------|-----------:|------------------:|---------:|:------------|
| Mean rates        |   0.525224 |                56 |       64 | 0.8750      |
| Centered profiles |   0.504306 |                56 |       64 | 0.8750      |

Neither test rejects at 5% with the case-code matching. Since
$T(s)=T(-s)$, the smallest possible $p$ is $2/64=0.03125$. At 5%, at
most two of the 64 patterns can lead to rejection, so the Type I error
for each test is at most 3.125% under the stated assumptions.

### Sensitivity to matching

There are $\binom{4}{2}^3(2!)^3=1{,}728$ matchings. Each group splits
its four cases between its two partner groups, then each pair of groups
can match the assigned cases in two ways. We enumerate all matchings to
describe sensitivity. They reuse the same 12 cases. Neither the minimum
nor the median is a combined test $p$-value.

| Test              | Matchings | Minimum p | Median p | Maximum p | Count with p ≤ 0.05 |
|:----------------|---------:|---------:|--------:|---------:|-----------------:|
| Mean rates        |      1728 |   0.03125 |  0.75000 |         1 |                  25 |
| Centered profiles |      1728 |   0.03125 |  0.71875 |         1 |                  19 |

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
