#!/bin/sh
# Fit the reported model and publish tables only after all checks finish.
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
project=$(dirname "$here")
python=${PYTHON:-python3}
compiler=${CXX:-c++}
base=${CODEX_WORK_DIR:-"$HOME/.codex/analysis"}

include=${EIGEN_INCLUDE:-}
if [ -z "$include" ]; then
    for candidate in /usr/include/eigen3 /usr/local/include/eigen3 /opt/homebrew/include/eigen3; do
        if [ -f "$candidate/Eigen/Dense" ]; then
            include=$candidate
            break
        fi
    done
fi
if [ -z "$include" ] && command -v Rscript >/dev/null 2>&1; then
    include=$(Rscript --vanilla -e 'cat(system.file("include",package="RcppEigen"))')
fi
if [ ! -f "$include/Eigen/Dense" ]; then
    echo 'Set EIGEN_INCLUDE to the directory containing Eigen/Dense.' >&2
    exit 1
fi

base=$("$python" -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve())' "$base")
case "$base" in
    "$project"|"$project"/*) echo 'Choose a CODEX_WORK_DIR outside this project.' >&2; exit 1 ;;
esac
mkdir -p "$base"
scratch=$(mktemp -d "$base/multivariate.XXXXXXXX")
echo "Working directory: $scratch"
export PYTHONDONTWRITEBYTECODE=1 TMPDIR="$scratch"
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1
cd "$scratch"

"$compiler" -O3 -march=native -std=c++17 -DEIGEN_MPL2_ONLY -DNDEBUG \
    -I"$include" -shared -fPIC "$here/ml.cpp" -o ml.so
"$python" "$here/ml_fit.py" "$project" "$scratch/tables"
"$python" "$here/case_similarity.py" "$scratch/tables"

mkdir -p "$project/output/tables"
cp "$scratch/tables/"*.csv "$project/output/tables/"
echo "Tables saved to $project/output/tables"
