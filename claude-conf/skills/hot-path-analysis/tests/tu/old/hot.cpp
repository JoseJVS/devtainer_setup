#include "geom.h"
#include <omp.h>
long count_pairs(const std::vector<P>& src, const std::vector<P>& tgt, double r2, double period) {
  long n = 0;
#pragma omp parallel for reduction(+ : n) schedule(static)
  for (long i = 0; i < (long)src.size(); ++i)
    for (const P& t : tgt) {
      double dx = wrap_delta(t.x - src[i].x, period), dy = wrap_delta(t.y - src[i].y, period);
      n += dx * dx + dy * dy <= r2;
    }
  return n;
}
