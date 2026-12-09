#include "geom.h"
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <random>
int main(int argc, char** argv) {
  int n = argc > 1 ? std::atoi(argv[1]) : 3000, reps = argc > 2 ? std::atoi(argv[2]) : 5;
  std::mt19937_64 g(1); std::uniform_real_distribution<double> u(0, 1);
  long total = 0; double ws = 0;
  auto t0 = std::chrono::steady_clock::now();
  for (int r = 0; r < reps; ++r) {
    std::vector<P> a(n), b(n);              // rebuilt every repetition (allocate and free)
    for (auto& p : a) p = {u(g), u(g)};
    for (auto& p : b) p = {u(g), u(g)};
    std::vector<std::vector<double>> scratch(n, std::vector<double>(64)); // per-node scratch
    Mask m{static_cast<Shape>(r % 4), 0.01, 0.02, 0.05};
    double w; total += count_pairs(a, b, m, &w); ws += w;
  }
  auto t1 = std::chrono::steady_clock::now();
  std::printf("pairs %ld wsum %.6f wall_ms %.1f\n", total, ws, std::chrono::duration<double, std::milli>(t1 - t0).count());
}
