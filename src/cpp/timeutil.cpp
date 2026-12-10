#include "ifbeam/timeutil.hpp"
#include "ifbeam/errors.hpp"

#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>

namespace fermi { namespace ifbeam {

double now_seconds() {
    using namespace std::chrono;
    return duration_cast<microseconds>(system_clock::now().time_since_epoch()).count() / 1e6;
}

long long days_from_civil(long long y, unsigned m, unsigned d) {
    // H. Hinnant's algorithm; valid for the proleptic Gregorian calendar.
    y -= m <= 2;
    const long long era = (y >= 0 ? y : y - 399) / 400;
    const unsigned yoe = static_cast<unsigned>(y - era * 400);
    const unsigned doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
    const unsigned doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    return era * 146097 + static_cast<long long>(doe) - 719468;
}

static void civil_from_days(long long z, long long& y, unsigned& m, unsigned& d) {
    z += 719468;
    const long long era = (z >= 0 ? z : z - 146096) / 146097;
    const unsigned doe = static_cast<unsigned>(z - era * 146097);
    const unsigned yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    y = static_cast<long long>(yoe) + era * 400;
    const unsigned doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    const unsigned mp = (5 * doy + 2) / 153;
    d = doy - (153 * mp + 2) / 5 + 1;
    m = mp + (mp < 10 ? 3 : -9);
    y += (m <= 2);
}

static std::string trim(const std::string& s) {
    size_t a = 0, b = s.size();
    while (a < b && std::isspace(static_cast<unsigned char>(s[a]))) ++a;
    while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;
    return s.substr(a, b - a);
}

static bool parse_int(const std::string& s, size_t pos, size_t n, int& out) {
    if (pos + n > s.size()) return false;
    int v = 0;
    for (size_t i = pos; i < pos + n; ++i) {
        if (!std::isdigit(static_cast<unsigned char>(s[i]))) return false;
        v = v * 10 + (s[i] - '0');
    }
    out = v;
    return true;
}

// Parses ISO-8601. Returns wall-clock seconds (as if UTC) in `wall`; when the
// string carries Z or a numeric offset, has_offset is set and `wall` is already UTC.
static bool parse_iso(const std::string& s, double& wall, bool& has_offset) {
    int Y, M, D, h = 0, mi = 0, sec = 0;
    has_offset = false;
    if (!parse_int(s, 0, 4, Y) || s.size() < 10 || s[4] != '-' || !parse_int(s, 5, 2, M) ||
        s[7] != '-' || !parse_int(s, 8, 2, D))
        return false;
    size_t p = 10;
    double frac = 0.0;
    if (p < s.size() && (s[p] == 'T' || s[p] == 't' || s[p] == ' ')) {
        ++p;
        if (!parse_int(s, p, 2, h)) return false;
        p += 2;
        if (p < s.size() && s[p] == ':') {
            if (!parse_int(s, p + 1, 2, mi)) return false;
            p += 3;
            if (p < s.size() && s[p] == ':') {
                if (!parse_int(s, p + 1, 2, sec)) return false;
                p += 3;
                if (p < s.size() && (s[p] == '.' || s[p] == ',')) {
                    size_t q = p + 1;
                    double scale = 0.1;
                    while (q < s.size() && std::isdigit(static_cast<unsigned char>(s[q]))) {
                        frac += (s[q] - '0') * scale;
                        scale /= 10;
                        ++q;
                    }
                    if (q == p + 1) return false;
                    p = q;
                }
            }
        }
    }
    long offset = 0;  // seconds east of UTC
    if (p < s.size()) {
        char c = s[p];
        if (c == 'Z' || c == 'z') {
            ++p;
            has_offset = true;
        } else if (c == '+' || c == '-') {
            int oh, om = 0;
            if (!parse_int(s, p + 1, 2, oh)) return false;
            size_t q = p + 3;
            if (q < s.size() && s[q] == ':') ++q;
            if (q < s.size()) {
                if (!parse_int(s, q, 2, om)) return false;
                q += 2;
            }
            offset = (oh * 3600L + om * 60L) * (c == '-' ? -1 : 1);
            p = q;
            has_offset = true;
        } else {
            return false;
        }
    }
    if (p != s.size()) return false;
    static const int mdays[] = {31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    if (M < 1 || M > 12 || D < 1 || D > mdays[M - 1] || h > 23 || mi > 59 || sec > 60) return false;
    wall = static_cast<double>(days_from_civil(Y, M, D)) * 86400.0 + h * 3600.0 + mi * 60.0 + sec +
           frac - static_cast<double>(offset);
    return true;
}

// ------------------------------------------------------------ zones ------

static std::string lower(std::string s) {
    for (auto& c : s) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return s;
}

static std::string env_str(const char* name) {
#if defined(_MSC_VER)
    char* buf = nullptr;
    size_t len = 0;
    std::string out;
    if (_dupenv_s(&buf, &len, name) == 0 && buf) { out = buf; free(buf); }
    return out;
#else
    const char* v = std::getenv(name);
    return v ? std::string(v) : std::string();
#endif
}

NaiveZone naive_zone_from_string(const std::string& name) {
    const std::string n = lower(trim(name));
    if (n == "utc") return NaiveZone::UTC;
    if (n == "america/chicago" || n == "us/central") return NaiveZone::AmericaChicago;
    throw ParseError("unsupported naive time zone '" + name +
                     "' (use UTC, America/Chicago or US/Central)");
}

std::string naive_zone_name(NaiveZone z) {
    return z == NaiveZone::UTC ? "UTC" : "America/Chicago";
}

NaiveZone default_naive_zone() {
    const std::string v = env_str("IFBEAM_NAIVE_TZ");
    return v.empty() ? NaiveZone::AmericaChicago : naive_zone_from_string(v);
}

// Day number (days since epoch) of the n-th (n>=1) or last (n=0) Sunday of month m.
static long long sunday_of(long long y, unsigned m, int n) {
    if (n > 0) {
        long long first = days_from_civil(y, m, 1);
        long long wd = ((first % 7) + 11) % 7;  // 0 = Sunday (1970-01-01 was a Thursday)
        long long first_sun = first + (7 - wd) % 7;
        return first_sun + 7LL * (n - 1);
    }
    long long last = days_from_civil(m == 12 ? y + 1 : y, m == 12 ? 1 : m + 1, 1) - 1;
    long long wd = ((last % 7) + 11) % 7;
    return last - wd;
}

// DST start/end for year y as *standard-time wall clock* seconds of 02:00 on the
// transition days; false if the year has no DST.
static bool dst_bounds(long long y, double& start_wall, double& end_wall) {
    long long sd, ed;
    if (y >= 2007) { sd = sunday_of(y, 3, 2); ed = sunday_of(y, 11, 1); }
    else if (y >= 1987) { sd = sunday_of(y, 4, 1); ed = sunday_of(y, 10, 0); }
    else if (y >= 1967) { sd = sunday_of(y, 4, 0); ed = sunday_of(y, 10, 0); }
    else return false;
    start_wall = sd * 86400.0 + 7200.0;  // 02:00 CST
    end_wall = ed * 86400.0 + 7200.0;    // 02:00 CDT (wall)
    return true;
}

static long long year_of(double seconds) {
    long long days = static_cast<long long>(std::floor(seconds / 86400.0));
    long long y; unsigned m, d;
    civil_from_days(days, y, m, d);
    return y;
}

long utc_offset(double utc, NaiveZone zone) {
    if (zone == NaiveZone::UTC) return 0;
    double sw, ew;
    if (!dst_bounds(year_of(utc - 6 * 3600.0), sw, ew)) return -6 * 3600;
    // 02:00 CST = 08:00 UTC; 02:00 CDT = 07:00 UTC
    return (utc >= sw + 6 * 3600.0 && utc < ew + 5 * 3600.0) ? -5 * 3600 : -6 * 3600;
}

double local_to_utc(double wall, NaiveZone zone) {
    if (zone == NaiveZone::UTC) return wall;
    double sw, ew;
    bool dst = false;
    // Daylight time for wall in [start+1h, end): the gap [start, start+1h) keeps the
    // standard offset and the repeated hour [end-1h, end) takes daylight (fold=0).
    if (dst_bounds(year_of(wall), sw, ew)) dst = wall >= sw + 3600.0 && wall < ew;
    return wall + (dst ? 5 : 6) * 3600.0;
}

double parse_duration(const std::string& text_in) {
    static const std::pair<const char*, double> units[] = {
        {"s", 1}, {"sec", 1}, {"m", 60}, {"min", 60}, {"h", 3600}, {"hr", 3600},
        {"d", 86400}, {"day", 86400}, {"w", 604800}, {"week", 604800}};
    auto unit_value = [&](std::string u, double& out) {
        for (auto& kv : units) if (u == kv.first) { out = kv.second; return true; }
        while (!u.empty() && u.back() == 's') u.pop_back();
        for (auto& kv : units) if (u == kv.first) { out = kv.second; return true; }
        return false;
    };
    const std::string text = lower(trim(text_in));
    {
        char* end = nullptr;
        double v = std::strtod(text.c_str(), &end);
        if (!text.empty() && end && *end == '\0') return v;
    }
    double total = 0;
    size_t i = 0, parts = 0;
    auto skip_ws = [&] { while (i < text.size() && std::isspace(static_cast<unsigned char>(text[i]))) ++i; };
    skip_ws();
    while (i < text.size()) {
        size_t ns = i;
        while (i < text.size() && std::isdigit(static_cast<unsigned char>(text[i]))) ++i;
        if (i == ns) throw ParseError("bad duration '" + text_in + "'");
        if (i < text.size() && text[i] == '.') {
            ++i;
            size_t fs = i;
            while (i < text.size() && std::isdigit(static_cast<unsigned char>(text[i]))) ++i;
            if (i == fs) throw ParseError("bad duration '" + text_in + "'");
        }
        double num = std::strtod(text.substr(ns, i - ns).c_str(), nullptr);
        skip_ws();
        size_t us = i;
        while (i < text.size() && std::isalpha(static_cast<unsigned char>(text[i]))) ++i;
        double mult;
        if (i == us || !unit_value(text.substr(us, i - us), mult))
            throw ParseError("bad duration unit in '" + text_in + "'");
        total += num * mult;
        ++parts;
        skip_ws();
    }
    if (!parts) throw ParseError("bad duration '" + text_in + "'");
    return total;
}

double parse_time(const std::string& spec, double reference) {
    return parse_time(spec, reference, default_naive_zone());
}

double parse_time(const std::string& spec_in, double reference, NaiveZone zone) {
    const std::string s = trim(spec_in);
    const std::string low = lower(s);
    const double ref = reference >= 0 ? reference : now_seconds();
    if (low.empty()) throw ParseError("empty time specification");
    if (low == "now") return ref;
    if (low == "today" || low == "yesterday") {
        double wall = ref + utc_offset(ref, zone);
        double day = std::floor(wall / 86400.0) - (low == "yesterday" ? 1 : 0);
        return local_to_utc(day * 86400.0, zone);
    }
    // plain number: epoch seconds (or ms)
    {
        char* end = nullptr;
        double v = std::strtod(s.c_str(), &end);
        if (end && *end == '\0' && std::isfinite(v)) return std::fabs(v) > 1e11 ? v / 1000.0 : v;
    }
    // relative: [now] (+|-) duration
    {
        std::string r = low;
        if (r.compare(0, 3, "now") == 0) r = trim(r.substr(3));
        if (!r.empty() && (r[0] == '-' || r[0] == '+')) {
            bool ok = true;
            double d = 0;
            try { d = parse_duration(r.substr(1)); } catch (const ParseError&) { ok = false; }
            // a bare number after the sign is not relative (Python requires a unit)
            const std::string rest = trim(r.substr(1));
            if (ok && !rest.empty() && std::isalpha(static_cast<unsigned char>(rest.back())))
                return r[0] == '-' ? ref - d : ref + d;
        }
    }
    double wall;
    bool has_offset;
    if (parse_iso(s, wall, has_offset)) return has_offset ? wall : local_to_utc(wall, zone);
    throw ParseError("unrecognised time specification: '" + s + "'");
}

std::string format_epoch(double seconds) {
    char buf[64];
    std::snprintf(buf, sizeof buf, "%.3f", seconds);
    return buf;
}

std::string format_iso_utc(double seconds) {
    long long ms = static_cast<long long>(std::llround(seconds * 1000.0));
    long long days = ms >= 0 ? ms / 86400000LL : -((-ms + 86399999LL) / 86400000LL);
    long long rem = ms - days * 86400000LL;
    long long y; unsigned m, d;
    civil_from_days(days, y, m, d);
    char buf[64];
    std::snprintf(buf, sizeof buf, "%04lld-%02u-%02uT%02lld:%02lld:%02lld.%03lldZ", y, m, d,
                  rem / 3600000LL, (rem / 60000LL) % 60, (rem / 1000LL) % 60, rem % 1000LL);
    return buf;
}

}} // namespace fermi::ifbeam
