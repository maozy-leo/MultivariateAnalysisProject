"""Profiled maximum likelihood and parametric likelihood-ratio calibration."""

from __future__ import annotations

import argparse
import ctypes as ct
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from enum import IntEnum
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

from model_io import GROUPS, TOPICS, Array, omit_case, prepare_input, write_table

G, K = len(GROUPS), len(TOPICS)
N_FACTORS = 2 * K**2
FULL_SIZE = N_FACTORS + G * K * (K + 1) // 2
N_REPLICATES = 1999
SEED = 20261218


class FitType(IntEnum):
    """Constraints in the order used by the native likelihood routine."""

    FULL = 0
    COMMON_MEAN = 1
    COMMON_CORRELATION = 2
    NO_CASE = 3
    HALF = 4
    COMMON_PROFILE = 5


@dataclass
class Estimate:
    """One Gaussian fit. The optimizer coordinates include scaled matrix factors."""

    nll: float
    coordinates: Array  # [free factor entries, plus means for the share constraint]
    packed: Array  # [G*K means, then (2+G)*K*K factor entries in column order]
    gradient_norm: float

    @property
    def means(self) -> Array:
        """Fitted group means [groups, topics]."""
        return self.packed[:G * K].reshape(G, K)

    @property
    def covariances(self) -> Array:
        """Return B, C, V and each E in one [3 + G, topics, topics] array."""
        factors = self.packed[G * K:].reshape(2 + G, K, K).swapaxes(1, 2)
        between = np.cov(self.means.T, ddof=0)
        return np.concatenate([between[None], factors @ factors.swapaxes(1, 2)])

    @property
    def share(self) -> float:
        """Case share among within-group case and between-group variances."""
        between, case = self.covariances[:2]
        return float(np.trace(case) / np.trace(between + case))


def initial(mode: FitType, full: Estimate | None = None) -> Array:
    """Start covariance factors at full rank, including under the mean null.

    Args:
        mode: Model restriction.
        full: Unrestricted fit when initializing the equal-trace boundary.

    Returns:
        Float64 vector [optimizer coordinates] for the native routine.
    """
    if mode == FitType.HALF:
        if full is None:
            raise ValueError("The equal-trace boundary needs an initial mean vector.")
        return np.concatenate([full.coordinates, 100 * full.means.ravel()])

    length = FULL_SIZE
    if mode == FitType.COMMON_CORRELATION:
        length = N_FACTORS + K * (K - 1) // 2 + G * K
    vector = np.zeros(length)
    vector[:K**2] = 10 * np.eye(K).ravel()
    vector[K**2:N_FACTORS] = 5 * np.eye(K).ravel()
    return vector


class Likelihood:
    """A single in-process dataset, including means and within-mask scatter matrices."""

    def __init__(self, source: Path) -> None:
        """Load numeric observations and the compiled likelihood kernel.

        Args:
            source: External file with group, case, video and eight labels per row.
        """
        self.lib = ct.CDLL(str(Path("ml.so").resolve()))
        vector = np.ctypeslib.ndpointer(dtype=np.float64, flags="C_CONTIGUOUS")
        self.lib.ml_open.restype = ct.c_void_p
        self.lib.ml_open.argtypes = [ct.c_char_p]
        self.lib.ml_close.argtypes = [ct.c_void_p]
        self.lib.ml_close.restype = None
        self.lib.ml_value.argtypes = [ct.c_void_p, ct.c_int, vector, vector, vector]
        self.lib.ml_value.restype = ct.c_double
        self.lib.ml_simulate.argtypes = [ct.c_void_p, vector, ct.c_uint]
        self.lib.ml_simulate.restype = None
        self.handle = self.lib.ml_open(os.fsencode(source))
        if not self.handle:
            raise ValueError(f"Invalid or missing model input {source}.")
        self.packed = np.zeros(G * K + (2 + G) * K**2)

    def __del__(self) -> None:
        if getattr(self, "handle", None):
            self.lib.ml_close(self.handle)

    def simulate(self, fitted: Array, seed: int) -> None:
        """Replace sufficient statistics under a fitted null, preserving the design.

        Args:
            fitted: Float64 means and factors [G*K + (2+G)*K*K] in Estimate order.
            seed: Independent random seed for the replicate.

        Returns:
            None. The original input file stays unchanged.
        """
        if fitted.shape != self.packed.shape:
            raise ValueError(f"Invalid packed vector shape {fitted.shape}.")
        self.lib.ml_simulate(self.handle, fitted, seed)

    def value(self, x: Array, mode: FitType) -> tuple[float, Array]:
        """Compute the exact observed-data Gaussian objective and its gradient.

        Args:
            x: Float64 [optimizer coordinates], scaled as in initial().
            mode: Model restriction.

        Returns:
            Negative log likelihood and its float64 gradient [same shape as x].
        """
        gradient = np.zeros_like(x)
        nll = self.lib.ml_value(
            self.handle,
            mode,
            x,
            gradient,
            self.packed,
        )
        return nll, gradient

    def fit(
        self,
        mode: FitType,
        full: Estimate | None = None,
        starts: int = 1,
    ) -> Estimate:
        """Minimize the negative marginal likelihood, retrying failed fits.

        Args:
            mode: Unrestricted or null model.
            full: Unrestricted fit for the equal-trace constraint.
            starts: Number of successful, differently initialized fits to compare.

        Returns:
            The converged estimate with lowest objective value.
        """
        origin = initial(mode, full)
        rng = np.random.default_rng(SEED + mode)
        candidates: list[Estimate] = []
        for attempt in range(starts + 4):
            x = origin if not attempt else origin + rng.normal(0, 1.5, origin.size)
            opt = minimize(
                self.value,
                x,
                args=(mode,),
                method="L-BFGS-B",
                jac=True,
                options={
                    "maxiter": 2500,
                    "ftol": 1e-14,
                    "gtol": 1e-6,
                    "maxcor": 20,
                    "maxls": 50,
                },
            )
            value, gradient = self.value(opt.x, mode)
            norm = float(np.max(np.abs(gradient)))
            if opt.success and np.isfinite(value) and norm < 0.002:
                result = Estimate(
                    nll=value,
                    coordinates=opt.x,
                    packed=self.packed.copy(),
                    gradient_norm=norm,
                )
                candidates.append(result)
                if len(candidates) == starts:
                    return min(candidates, key=lambda item: item.nll)
        raise RuntimeError(
            f"Failed to converge for {mode.name}: {opt.message}, norm={norm}."
        )


@lru_cache(maxsize=1)
def simulation_model() -> Likelihood:
    """Cache one independent likelihood workspace per worker process."""
    return Likelihood(Path("input.txt"))


def replicate(task: tuple[FitType, Array, int]) -> float:
    """Re-estimate both models on a single bootstrap sample under the null.

    Args:
        task: Null restriction, packed estimates [G*K + (2+G)*K*K] and seed.

    Returns:
        Nonnegative likelihood-ratio statistic. For the one-sided test use
        zero if the unrestricted estimate already lies in the null.
    """
    mode, fitted, seed = task
    model = simulation_model()
    model.simulate(fitted, seed)
    full = model.fit(FitType.FULL)
    if mode == FitType.HALF and full.share <= 0.5:
        return 0.0
    null = model.fit(mode, full)
    if null.nll < full.nll - 1e-5:
        full = model.fit(FitType.FULL, starts=3)
    if null.nll < full.nll - 1e-5:
        raise RuntimeError(f"Restricted fit better than unrestricted for seed {seed}.")
    return max(0.0, 2 * (null.nll - full.nll))


def calibrate(model: Likelihood, full: Estimate, workers: int) -> list[dict]:
    """Calibrate nested likelihood ratios under the corresponding fitted nulls.

    Args:
        model: Observed-data likelihood in the parent process.
        full: Observed unrestricted estimate.
        workers: Maximum number of concurrent bootstrap processes.

    Returns:
        One record per null including the counts used in the Monte Carlo p-value.
    """
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for mode in list(FitType)[1:]:
            null = model.fit(mode, full, starts=5)
            observed = 2 * (null.nll - full.nll)
            if mode == FitType.HALF and full.share <= 0.5:
                observed = 0.0
            if observed < -1e-5:
                raise RuntimeError(f"Observed likelihood ordering failed for {mode.name}.")
            jobs = (
                (mode, null.packed, SEED + 10000 * mode + i)
                for i in range(N_REPLICATES)
            )
            simulated = np.array(list(pool.map(replicate, jobs, chunksize=8)))
            np.savetxt(f"{mode.name}.txt", simulated)
            count = int(np.sum(simulated >= observed))
            row = {
                "null": mode.name,
                "loglik_full": -full.nll,
                "loglik_null": -null.nll,
                "lr": observed,
                "bootstrap_draws": len(simulated),
                "at_least_observed": count,
                "critical_95": np.quantile(simulated, 0.95),
                "p": (count + 1) / (len(simulated) + 1),
            }
            print(row, flush=True)
            rows.append(row)
    return rows


def summary(fit: Estimate, omitted: str) -> dict:
    """Compute plug-in variance components with equal weights on the three groups.

    Args:
        fit: Maximum-likelihood estimate for a full or reduced dataset.
        omitted: Case dropped from this sensitivity fit, empty for the main model.

    Returns:
        One row of aggregate statistics. All shares are fractions in [0, 1].
    """
    between, case, video, *residual = fit.covariances
    traces = np.trace([between, case, video, np.mean(residual, axis=0)], axis1=1, axis2=2)
    fractions = traces / traces.sum()
    projection = np.eye(K) - np.ones((K, K)) / K
    centered = np.trace(projection @ case) / np.trace(projection @ (case + between))
    identity = TOPICS.index("identity")
    action = TOPICS.index("mobilization")
    correlation = [
        matrix[identity, action]
        / np.sqrt(matrix[identity, identity] * matrix[action, action])
        for matrix in residual
    ]
    return {
        "omitted": omitted,
        "loglik": -fit.nll,
        "max_abs_scaled_gradient": fit.gradient_norm,
        "case_rank": np.linalg.matrix_rank(case, tol=1e-9),
        "video_rank": np.linalg.matrix_rank(video, tol=1e-9),
        "group": fractions[0],
        "case": fractions[1],
        "video": fractions[2],
        "comment": fractions[3],
        "case_of_case_plus_group": fit.share,
        "centered_case_of_case_plus_group": centered,
        "identity_action_white_minus_asian": correlation[2] - correlation[0],
    }


def export_estimates(fit: Estimate, output: Path) -> None:
    """Write fitted percentages and the upper triangles of estimated matrices.

    Args:
        fit: Unrestricted maximum-likelihood fit.
        output: Destination for aggregate tables.

    Returns:
        None. The observed data and bootstrap samples stay outside the project.
    """
    rates = [
        {"group": group, "topic": topic, "mean_pct": round(100 * fit.means[g, j], 6)}
        for g, group in enumerate(GROUPS)
        for j, topic in enumerate(TOPICS)
    ]
    write_table(output / "rates.csv", rates)
    rows = []
    names = ("group", "case", "video", *(f"comment_{g}" for g in GROUPS))
    for label, cov in zip(names, fit.covariances, strict=True):
        for i, j in zip(*np.triu_indices(K)):
            rows.append({
                "component": label,
                "left": TOPICS[i],
                "right": TOPICS[j],
                "covariance": cov[i, j],
                "correlation": cov[i, j] / np.sqrt(cov[i, i] * cov[j, j]),
            })
    write_table(output / "covariances.csv", rows)


def point_estimates(project: Path, output: Path) -> tuple[Likelihood, Estimate]:
    """Refit the full sample and all twelve case-deletion samples.

    Args:
        project: Project directory with source data.
        output: Staging directory for the aggregate tables.

    Returns:
        Observed data likelihood and fitted parameters, ready for null calibration.
    """
    data, codes = prepare_input(project)
    output.mkdir(exist_ok=True, parents=True)
    model = Likelihood(Path("input.txt"))
    full = model.fit(FitType.FULL, starts=5)
    export_estimates(full, output)
    summaries = [summary(full, "")]
    for i, code in enumerate(codes):
        np.savetxt("reduced.txt", omit_case(data, i), fmt="%d")
        reduced = Likelihood(Path("reduced.txt")).fit(FitType.FULL, starts=3)
        summaries.append(summary(reduced, code))
    write_table(output / "variance.csv", summaries)
    return model, full


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=min(7, os.cpu_count() or 1))
    args = parser.parse_args()
    observed_model, unrestricted = point_estimates(args.project, args.output)
    tests = calibrate(observed_model, unrestricted, args.workers)
    write_table(args.output / "tests.csv", tests)
