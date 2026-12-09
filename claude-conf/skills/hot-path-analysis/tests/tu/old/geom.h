#pragma once
#include <vector>
struct P { double x, y; };
inline double wrap_delta(double d, double period) {   // minimal image displacement
  if (d > 0.5 * period) return d - period;
  if (d < -0.5 * period) return d + period;
  return d;
}
long count_pairs(const std::vector<P>& src, const std::vector<P>& tgt, double r2, double period);
