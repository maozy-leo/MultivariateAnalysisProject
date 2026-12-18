// Gaussian observed-data marginal likelihood. The file is compiled as a local
// shared library by run.sh. C and V may be singular. Only sums of these
// matrices with positive definite sampling covariances need to be inverted.
#include <Eigen/Dense>
#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <map>
#include <random>
#include <stdexcept>
#include <vector>

namespace {
constexpr int P = 8, G = 3;
using Vec = Eigen::Matrix<double, P, 1>;
using Mat = Eigen::Matrix<double, P, P>;
const Mat I = Mat::Identity();

struct Generator {
    std::mt19937_64 engine;
    std::normal_distribution<double> gaussian;
    explicit Generator(unsigned seed) : engine(seed) {}
    double normal() { return gaussian(engine); }
    double chisq(double df) { return std::gamma_distribution<double>(df / 2, 2)(engine); }
};

enum Test { FULL, MEAN, CORRELATION, NO_CASE, HALF, PROFILE };
using Factors = std::array<Mat, G>;
constexpr double factor_scale = 0.006;
constexpr double beta_scale = 0.01;
using MapMat = Eigen::Map<Mat>;
using MapVec = Eigen::Map<Vec>;

Mat solve_logdet(const Mat& a, double& value, int weight = 1) {
    Eigen::LLT<Mat> chol(a);
    if (chol.info() != Eigen::Success)
        throw std::runtime_error("Cholesky failed");
    value += weight * chol.matrixLLT().diagonal().array().log().sum();
    return chol.solve(I);
}

struct Block {
    int n = 0, vid = 0, mask = 0;
    Vec mean = Vec::Zero();
    Mat scatter = Mat::Zero(), precision;
    void add(const Vec& row) {
        n++;
        mean += row;
        scatter.noalias() += row * row.transpose();
    }
    void finish() {
        mean /= n;
        scatter.noalias() -= n * mean * mean.transpose();
    }
    // Sufficient statistics for Gaussian rows with an unchanged missing mask.
    // For large blocks use the Bartlett representation of the scatter.
    void simulate(Generator& rng, const Vec& mu, const Mat& lower) {
        Vec noise;
        for (int k = 0; k < P; k++)
            noise(k) = rng.normal();
        mean = mu + lower * noise / std::sqrt(n);
        Mat z = Mat::Zero();
        for (int j = 0; j < std::min(P, n - 1); j++) {
            if (n - 1 >= P) {
                z(j, j) = std::sqrt(rng.chisq(n - 1 - j));
                for (int k = j + 1; k < P; k++)
                    z(k, j) = rng.normal();
            } else {
                for (int k = 0; k < P; k++)
                    z(k, j) = rng.normal();
            }
        }
        Mat t = lower * z;
        scatter.noalias() = t * t.transpose();
    }
};
struct Node {
    int parent;
    Mat info = Mat::Zero(), noise, precision, derivative;
    Vec rhs = Vec::Zero(), mean, score;
    void clear() {
        info.setZero();
        rhs.setZero();
    }
    void collapse(const Mat& covariance, double& value) {
        noise = solve_logdet(info, value);
        mean.noalias() = noise * rhs;
        precision = solve_logdet(noise + covariance, value);
    }
};

struct Model {
    std::vector<Block> blocks;
    std::vector<Node> videos, cases;
    std::array<int, G> count{};
    std::array<Vec, G> scale;
    int n = 0, dimensions = 0;
    std::vector<int> pattern_id;
    std::vector<Mat> patterns;
    explicit Model(const char* file) {
        std::ifstream in(file);
        std::map<std::pair<int, int>, int> cells, masks;
        int g, c, v;
        std::array<Vec, G> pos, obs;
        for (int h = 0; h < G; h++) {
            pos[h].setZero();
            obs[h].setZero();
        }
        while (in >> g >> c >> v) {
            if (g < 0 || g >= G || c < 0 || v < 0)
                throw std::runtime_error("Bad group IDs");
            if (int(cases.size()) <= c)
                cases.resize(c + 1);
            if (int(videos.size()) <= v)
                videos.resize(v + 1);
            cases[c].parent = g;
            videos[v].parent = c;
            int mask = 0;
            Vec row = Vec::Zero();
            for (int k = 0; k < P; k++) {
                int y;
                if (!(in >> y) || y < -1 || y > 1)
                    throw std::runtime_error("Bad label");
                if (y == -1) {
                    mask |= 1 << k;
                    continue;
                }
                row(k) = y;
                pos[g](k) += y;
                obs[g](k)++;
                dimensions++;
            }
            if (mask == (1 << P) - 1)
                continue;
            auto entry = cells.emplace(std::make_pair(v, mask), int(blocks.size()));
            if (entry.second) {
                blocks.push_back(Block{0, v, mask});
                auto id = masks.emplace(std::make_pair(g, mask), int(masks.size()));
                pattern_id.push_back(id.first->second);
            }
            blocks[entry.first->second].add(row);
            count[g]++;
            n++;
        }
        if (!n)
            throw std::runtime_error("No input");
        patterns.resize(masks.size());
        for (auto& a : blocks)
            a.finish();
        for (int h = 0; h < G; h++) {
            Vec p = pos[h].cwiseQuotient(obs[h]);
            scale[h] = (p.array() * (1 - p.array())).max(0.002).sqrt().matrix();
        }
    }
    int group(int v) const { return cases[videos[v].parent].parent; }
    void simulate(const double* est, unsigned seed) {
        Generator rng(seed);
        std::vector<Vec> by_case, by_video;
        auto normal = [&](const double* factor) {
            Vec z;
            for (int k = 0; k < P; k++)
                z(k) = rng.normal();
            return Vec(Eigen::Map<const Mat>(factor) * z);
        };
        for (auto& a : cases) {
            Vec beta = Eigen::Map<const Vec>(est + a.parent * P);
            by_case.push_back(beta + normal(est + G * P));
        }
        for (auto& a : videos)
            by_video.push_back(by_case[a.parent] + normal(est + G * P + P * P));
        for (auto& a : blocks) {
            const double* f = est + G * P + (2 + group(a.vid)) * P * P;
            a.simulate(rng, by_video[a.vid], Eigen::Map<const Mat>(f));
        }
    }
    double evaluate(int mode, const double* x, double* grad, double* est) {
        // Vector order: full case and video factors, residual parameters, then
        // (only under q = 1/2) the group means. All matrices use column order.
        Mat lc = factor_scale * Eigen::Map<const Mat>(x);
        Mat lv = factor_scale * Eigen::Map<const Mat>(x + P * P);
        if (mode == NO_CASE)
            lc.setZero();
        Vec beta[G], center = Vec::Zero();
        const int start = 2 * P * P, end = start + G * P * (P + 1) / 2;
        double ratio = 1;
        if (mode == HALF) {
            double var = 0;
            for (int g = 0; g < G; g++) {
                beta[g] = beta_scale * Eigen::Map<const Vec>(x + end + P * g);
                center += beta[g] / G;
            }
            for (auto& b : beta)
                var += (b - center).squaredNorm() / G;
            ratio = std::sqrt(var) / lc.norm();
            lc *= ratio;
        }
        Mat C = lc * lc.transpose(), V = lv * lv.transpose(), A = I;
        Factors L, E;
        std::array<Vec, G> sd;
        int idx = start;
        if (mode == CORRELATION)
            for (int i = 1; i < P; i++)
                for (int j = 0; j < i; j++)
                    A(i, j) = x[idx++] / std::sqrt(n);
        for (int g = 0; g < G; g++) {
            const double width = std::sqrt(count[g]);
            if (mode == CORRELATION) {
                for (int i = 0; i < P; i++)
                    sd[g](i) = scale[g](i) * (1 + x[idx++] / width);
                L[g] = sd[g].asDiagonal() * A;
            } else {
                L[g] = scale[g].asDiagonal();
                for (int i = 0; i < P; i++)
                    for (int j = 0; j <= i; j++)
                        L[g](i, j) += x[idx++] * scale[g](i) / width;
            }
            E[g].noalias() = L[g] * L[g].transpose();
        }

        // At each node the child likelihoods reduce to a weighted mean with
        // sampling covariance info^{-1}, plus their within-node scatter.
        double value = 0.5 * dimensions * std::log(2 * M_PI);
        for (auto& v : videos)
            v.clear();
        for (auto& c : cases)
            c.clear();
        std::vector<double> determinants(patterns.size(), INFINITY);
        for (size_t h = 0; h < blocks.size(); h++) {
            auto& a = blocks[h];
            auto& v = videos[a.vid];
            int id = pattern_id[h];
            if (!std::isfinite(determinants[id])) {
                Mat s = E[group(a.vid)];
                for (int k = 0; k < P; k++)
                    if (a.mask & (1 << k)) {
                        s.col(k).setZero();
                        s.row(k).setZero();
                        s(k, k) = 1;
                    }
                determinants[id] = 0;
                patterns[id] = solve_logdet(s, determinants[id]);
                for (int k = 0; k < P; k++)
                    if (a.mask & (1 << k))
                        patterns[id](k, k) = 0;
            }
            a.precision = patterns[id];
            v.info += a.n * a.precision;
            v.rhs.noalias() += a.n * (a.precision * a.mean);
            value += a.n * determinants[id] + 0.5 * a.precision.cwiseProduct(a.scatter).sum();
        }
        for (auto& v : videos) {
            v.collapse(V, value);
            auto& c = cases[v.parent];
            c.info += v.precision;
            c.rhs.noalias() += v.precision * v.mean;
        }
        std::array<Node, G> groups;
        for (auto& c : cases) {
            c.collapse(C, value);
            auto& g = groups[mode == MEAN ? 0 : c.parent];
            g.info += c.precision;
            g.rhs.noalias() += c.precision * c.mean;
        }
        if (mode == PROFILE) {
            // beta_g = mu + offset_g * 1. Eliminate the offsets and choose
            // the common profile mu to have zero sum for identifiability.
            Mat information = Mat::Zero();
            Vec rhs = Vec::Zero();
            for (const auto& g : groups) {
                Vec w = g.info.rowwise().sum();
                information += g.info - w * w.transpose() / w.sum();
                rhs += g.rhs - w * (g.rhs.sum() / w.sum());
            }
            information.array() += information.trace() / P;
            Vec mu = information.llt().solve(rhs);
            for (int h = 0; h < G; h++) {
                auto& g = groups[h];
                beta[h] = mu.array() + (g.rhs - g.info * mu).sum() / g.info.sum();
            }
        } else if (mode != HALF) {
            for (int h = 0; h < G; h++) {
                auto& g = groups[mode == MEAN ? 0 : h];
                beta[h] = g.info.llt().solve(g.rhs);
            }
        }
        // Analytic Gaussian score. The profile GLS solution makes the beta
        // gradient vanish, except in the constrained variance-share fit.
        Mat gc = Mat::Zero(), gv = Mat::Zero();
        Factors ge;
        std::array<Vec, G> gb;
        for (int g = 0; g < G; g++) {
            ge[g].setZero();
            gb[g].setZero();
        }
        for (auto& c : cases) {
            Vec r = c.mean - beta[c.parent];
            c.score.noalias() = c.precision * r;
            value += 0.5 * r.dot(c.score);
            gb[c.parent] -= c.score;
            gc += c.precision - c.score * c.score.transpose();
            c.derivative = C - C * c.precision * C;
        }
        for (auto& v : videos) {
            auto& c = cases[v.parent];
            Vec r = v.mean - c.mean;
            value += 0.5 * r.dot(v.precision * r);
            Vec location = beta[c.parent] + C * c.score;
            v.score.noalias() = v.precision * (v.mean - location);
            Mat p = v.precision - v.precision * c.derivative * v.precision;
            gv += p - v.score * v.score.transpose();
            v.derivative = v.noise - v.noise * p * v.noise;
            v.rhs = location + V * v.score;
        }
        for (auto& a : blocks) {
            auto& v = videos[a.vid];
            Vec r = a.mean - v.mean;
            value += 0.5 * a.n * r.dot(a.precision * r);
            Vec e = a.mean - v.rhs;
            Mat expected = a.scatter + a.n * (v.derivative + e * e.transpose());
            ge[group(a.vid)] += a.n * a.precision - a.precision * expected * a.precision;
        }
        Mat gl = gc * lc;
        if (mode == HALF) {
            double coeff = gl.cwiseProduct(lc).sum() / lc.squaredNorm();
            gl = ratio * (gl - coeff * lc);
            for (int g = 0; g < G; g++)
                MapVec(grad + end + g * P) =
                    beta_scale * (gb[g] + coeff * (beta[g] - center) / G);
        }
        MapMat(grad + 0) = factor_scale * gl;
        MapMat(grad + P * P) = factor_scale * (gv * lv);
        idx = start;
        Mat ga = Mat::Zero();
        if (mode == CORRELATION)
            idx += P * (P - 1) / 2;
        for (int g = 0; g < G; g++) {
            Mat d = ge[g] * L[g];
            const double width = std::sqrt(count[g]);
            if (mode == CORRELATION) {
                ga += sd[g].asDiagonal() * d;
                for (int i = 0; i < P; i++)
                    grad[idx++] = d.row(i).dot(A.row(i)) * scale[g](i) / width;
            } else {
                for (int i = 0; i < P; i++)
                    for (int j = 0; j <= i; j++)
                        grad[idx++] = d(i, j) * scale[g](i) / width;
            }
            MapVec(est + g * P) = beta[g];
            MapMat(est + G * P + (2 + g) * P * P) = L[g];
        }
        if (mode == CORRELATION) {
            idx = start;
            for (int i = 1; i < P; i++)
                for (int j = 0; j < i; j++)
                    grad[idx++] = ga(i, j) / std::sqrt(n);
        }
        MapMat(est + G * P) = lc;
        MapMat(est + G * P + P * P) = lv;
        return value;
    }
};
} // namespace
extern "C" {
void* ml_open(const char* path) {
    try {
        return new Model(path);
    } catch (...) {
        return nullptr;
    }
}
void ml_close(void* model) {
    delete static_cast<Model*>(model);
}
void ml_simulate(void* model, const double* est, unsigned seed) {
    static_cast<Model*>(model)->simulate(est, seed);
}
double ml_value(void* model, int mode, const double* x, double* gradient, double* est) {
    try {
        return static_cast<Model*>(model)->evaluate(mode, x, gradient, est);
    } catch (...) {
        return INFINITY;
    }
}
}
