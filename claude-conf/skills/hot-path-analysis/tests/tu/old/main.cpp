#include "geom.h"
#include <mpi.h>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <random>
int main(int argc, char** argv) {
  MPI_Init(&argc, &argv);
  int rank; MPI_Comm_rank(MPI_COMM_WORLD, &rank);
  int n = argc > 1 ? std::atoi(argv[1]) : 4000;
  std::mt19937_64 g(rank + 1); std::uniform_real_distribution<double> u(0, 1);
  std::vector<P> a(n), b(n);
  for (auto& p : a) p = {u(g), u(g)};
  for (auto& p : b) p = {u(g), u(g)};
  auto t0 = std::chrono::steady_clock::now();
  long c = count_pairs(a, b, 0.001, 1.0), total = 0;
  auto t1 = std::chrono::steady_clock::now();
  MPI_Reduce(&c, &total, 1, MPI_LONG, MPI_SUM, 0, MPI_COMM_WORLD);
  if (rank == 0) std::printf("pairs %ld wall_ms %.1f\n", total, std::chrono::duration<double, std::milli>(t1 - t0).count());
  MPI_Finalize();
}
