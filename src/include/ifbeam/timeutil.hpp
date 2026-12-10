// Client-side time handling. The library always sends epoch seconds with
// millisecond precision to the server (see docs/API.md §3).
#ifndef IFBEAM_TIMEUTIL_HPP
#define IFBEAM_TIMEUTIL_HPP
#include <string>
#include "ifbeam/export.h"

namespace fermi { namespace ifbeam {

// Current time, epoch seconds (UTC).
IFBEAM_API double now_seconds();

// Zone used for ISO times without an offset and for "today"/"yesterday".
// The server and the IFBeam web UI use America/Chicago, so that is the default.
enum class NaiveZone { UTC, AmericaChicago };

// "UTC" | "America/Chicago" | "US/Central" (case-insensitive); anything else -> ParseError.
IFBEAM_API NaiveZone naive_zone_from_string(const std::string& name);
IFBEAM_API std::string naive_zone_name(NaiveZone z);
// $IFBEAM_NAIVE_TZ if set (ParseError if invalid), else America/Chicago.
IFBEAM_API NaiveZone default_naive_zone();

// Offset (seconds east of UTC) of `zone` at the UTC instant `utc_seconds`.
// America/Chicago: CST -6 h / CDT -5 h with US rules (2007+: 2nd Sunday of March
// 02:00 to 1st Sunday of November 02:00; 1987-2006: 1st Sunday of April to last
// Sunday of October; 1967-1986: last Sunday of April to last Sunday of October;
// no DST before 1967; the 1974-75 emergency rules are not modelled).
IFBEAM_API long utc_offset(double utc_seconds, NaiveZone zone);
// Convert a wall-clock time (seconds since 1970-01-01T00:00 *local*) to UTC.
// Times in the spring-forward gap use the offset before the change and repeated
// autumn times take the first (daylight) occurrence, as Python zoneinfo does with fold=0.
IFBEAM_API double local_to_utc(double wall_seconds, NaiveZone zone);

// Parse a time specification into epoch seconds.
//   "1796934686.5"                 epoch seconds (|value| > 1e11 is taken as milliseconds)
//   "2026-12-10T16:00:00Z"         ISO-8601 with Z
//   "2026-12-10T10:00:00-06:00"    ISO-8601 with numeric offset (also -0600, space instead of T)
//   "2026-12-10T10:00:00"          naive ISO: wall time in `zone` (default America/Chicago)
//   "2026-12-10"                   midnight in `zone`
//   "now", "today", "yesterday"    now / local midnight in `zone`
//   "-30s" "-5m" "+2h" "-1h30m" "now-10m" "now - 2 days"   relative to `reference`
//                                  (units s sec m min h hr d day w week, plural 's' allowed)
// `reference` < 0 means the current time. Throws ParseError on anything else.
IFBEAM_API double parse_time(const std::string& spec, double reference, NaiveZone zone);
IFBEAM_API double parse_time(const std::string& spec, double reference = -1.0);  // default_naive_zone()

// "1h30m" -> 5400; a bare number is seconds. ParseError if malformed.
IFBEAM_API double parse_duration(const std::string& text);

// "1796934686.500" — the form sent in query strings.
IFBEAM_API std::string format_epoch(double seconds);

// "2026-12-10T20:31:26.151Z"
IFBEAM_API std::string format_iso_utc(double seconds);

// Days since 1970-01-01 for a proleptic Gregorian date (portable timegm helper).
IFBEAM_API long long days_from_civil(long long y, unsigned m, unsigned d);

}} // namespace fermi::ifbeam
#endif
