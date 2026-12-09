#pragma once
#include <vector>
struct P { double x, y; };
double wrap_delta(double d, double period);           // moved to wrap.cpp
long count_pairs(const std::vector<P>& src, const std::vector<P>& tgt, double r2, double period);
