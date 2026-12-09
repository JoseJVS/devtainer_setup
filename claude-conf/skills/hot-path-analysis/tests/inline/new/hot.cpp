#include "geom.h"
#include <cassert>
double weight(const P& d) {
  double r = std::sqrt(d.x * d.x + d.y * d.y);
  double v = std::exp(-r);
  for (int k = 0; k < 4; ++k) v = std::fmax(v * (1.0 + 1e-9 * k), 0.0);
  if (v != v) { assert(false && "nan weight"); return 0; }
  return v;
}
long count_pairs(const std::vector<P>& src, const std::vector<P>& tgt, const Mask& m, double* wsum) {
  long n = 0; double w = 0;
  for (const P& s : src)
    for (const P& t : tgt) {
      P d{t.x - s.x, t.y - s.y};
      assert(std::isfinite(d.x));
      if (in_mask(m, d)) { ++n; w += weight(d); }
    }
  *wsum = w; return n;
}
