// One sample of one ACNET device as returned by the IFBeam data server.
#ifndef IFBEAM_MEASUREMENT_HPP
#define IFBEAM_MEASUREMENT_HPP
#include <cstdint>
#include <limits>
#include <string>
#include <vector>
#include "ifbeam/export.h"

namespace fermi { namespace ifbeam {

struct IFBEAM_API Measurement {
    std::string event;          // "e,a9"; empty when the response schema has no event column
    std::string name;           // device name, e.g. "E:TOR101" or "E:HIBTGT[]"
    std::int64_t clock_ms = 0;  // epoch milliseconds, UTC
    std::string units;
    std::vector<double> values; // one element for scalars, N for array devices

    double time_seconds() const { return static_cast<double>(clock_ms) / 1000.0; }
    // First value, or NaN when the sample carries no values.
    double value() const {
        return values.empty() ? std::numeric_limits<double>::quiet_NaN() : values.front();
    }
    bool is_vector() const { return name.size() >= 2 && name.compare(name.size() - 2, 2, "[]") == 0; }
};

using Dataset = std::vector<Measurement>;

}} // namespace fermi::ifbeam
#endif
