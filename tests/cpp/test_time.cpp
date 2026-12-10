#include <cppunit/extensions/HelperMacros.h>
#include <cmath>
#include <cstdlib>
#include "test_support.hpp"

namespace {
const fermi::ifbeam::NaiveZone CHI = fermi::ifbeam::NaiveZone::AmericaChicago;
const fermi::ifbeam::NaiveZone UTCZ = fermi::ifbeam::NaiveZone::UTC;
void set_env(const char* k, const char* v) {
#if defined(_WIN32)
    _putenv_s(k, v ? v : "");
#else
    if (v) setenv(k, v, 1); else unsetenv(k);
#endif
}
}

using namespace fermi::ifbeam;

class TimeTest : public CppUnit::TestFixture {
    CPPUNIT_TEST_SUITE(TimeTest);
    CPPUNIT_TEST(epoch);
    CPPUNIT_TEST(iso);
    CPPUNIT_TEST(relative);
    CPPUNIT_TEST(invalid);
    CPPUNIT_TEST(format);
    CPPUNIT_TEST(naive_zones);
    CPPUNIT_TEST(dst_boundaries);
    CPPUNIT_TEST(offsets);
    CPPUNIT_TEST(today_yesterday);
    CPPUNIT_TEST(durations);
    CPPUNIT_TEST(zone_names_and_env);
    CPPUNIT_TEST_SUITE_END();
public:
    void epoch() {
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934686.5, parse_time("1796934686.5"), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934686.151, parse_time("1796934686151"), 1e-6);  // ms
        CPPUNIT_ASSERT_DOUBLES_EQUAL(0.0, static_cast<double>(days_from_civil(1970, 1, 1)), 0);
    }
    void iso() {
        // 2026-12-10T20:31:26.151Z == 1796934686.151 (fixtures/var_single.xml)
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934686.151, parse_time("2026-12-10T20:31:26.151Z"), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934686.151, parse_time("2026-12-10T14:31:26.151000-06:00"), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934686.151, parse_time("2026-12-10 14:31:26.151000-0600"), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934686.151, parse_time("2026-12-10T20:31:26.151", -1, UTCZ), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796860800.0, parse_time("2026-12-10", -1, UTCZ), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934660.0, parse_time("2026-12-10T21:31+01:00"), 1e-6);
    }
    void relative() {
        const double ref = 1796934686.0;
        CPPUNIT_ASSERT_DOUBLES_EQUAL(ref, parse_time("now", ref), 1e-9);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(ref - 30, parse_time("-30s", ref), 1e-9);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(ref - 300, parse_time("-5m", ref), 1e-9);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(ref - 7200, parse_time("-2h", ref), 1e-9);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(ref - 3 * 86400, parse_time("-3d", ref), 1e-9);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(ref - 1.5 * 3600, parse_time("-1.5h", ref), 1e-9);
        // values from fermi_ifbeam.timeutil.parse_time(now=1796934686)
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934086.0, parse_time("now-10m", ref), 1e-9);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796929286.0, parse_time("-1h30m", ref), 1e-9);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796761886.0, parse_time("now - 2 days", ref), 1e-9);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934986.0, parse_time("+5m", ref), 1e-9);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796927486.0, parse_time("-2hrs", ref), 1e-9);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934086.0, parse_time("NOW-10M", ref), 1e-9);
        CPPUNIT_ASSERT(std::fabs(parse_time("now") - now_seconds()) < 5);
    }
    void invalid() {
        CPPUNIT_ASSERT_THROW(parse_time(""), ParseError);
        CPPUNIT_ASSERT_THROW(parse_time("tomorrow"), ParseError);
        CPPUNIT_ASSERT_THROW(parse_time("2026-13-10T00:00:00"), ParseError);
        CPPUNIT_ASSERT_THROW(parse_time("-5x"), ParseError);
        CPPUNIT_ASSERT_THROW(parse_time("now-5"), ParseError);        // unit required
        CPPUNIT_ASSERT_THROW(parse_time("yesterday-1h"), ParseError);  // as in Python
        CPPUNIT_ASSERT_THROW(parse_time("2026-02-30T00:00:00"), ParseError);
    }
    void format() {
        CPPUNIT_ASSERT_EQUAL(std::string("1796934686.151"), format_epoch(1796934686.151));
        CPPUNIT_ASSERT_EQUAL(std::string("2026-12-10T20:31:26.151Z"), format_iso_utc(1796934686.151));
        CPPUNIT_ASSERT_EQUAL(std::string("1970-01-01T00:00:00.000Z"), format_iso_utc(0));
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934686.151, parse_time(format_iso_utc(1796934686.151)), 1e-6);
    }

    // Expected values: Python zoneinfo America/Chicago (fold=0) via fermi_ifbeam.timeutil.
    void naive_zones() {
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934686.151, parse_time("2026-12-10T14:31:26.151", -1, CHI), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934686.151, parse_time("2026-12-10 14:31:26.151", -1, CHI), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1783184400.0, parse_time("2026-07-04T12:00:00", -1, CHI), 1e-6);  // CDT
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796882400.0, parse_time("2026-12-10", -1, CHI), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(646808400.0, parse_time("1990-07-01T00:00:00", -1, CHI), 1e-6);
        // an explicit offset ignores the naive zone
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934686.151, parse_time("2026-12-10T20:31:26.151Z", -1, CHI), 1e-6);
    }
    void dst_boundaries() {
        // 2007+ rules: 2026-03-08 and 2026-11-01
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1772956799.0, parse_time("2026-03-08T01:59:59", -1, CHI), 1e-6);  // -06:00
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1772956800.0, parse_time("2026-03-08T03:00:00", -1, CHI), 1e-6);  // -05:00
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1772958600.0, parse_time("2026-03-08T02:30:00", -1, CHI), 1e-6);  // gap: -06:00
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1793512799.0, parse_time("2026-11-01T00:59:59", -1, CHI), 1e-6);  // -05:00
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1793514600.0, parse_time("2026-11-01T01:30:00", -1, CHI), 1e-6);  // ambiguous: first (CDT)
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1793520000.0, parse_time("2026-11-01T02:00:00", -1, CHI), 1e-6);  // -06:00
        // 1987-2006 rules: 2006-04-02 and 2006-10-29
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1143964799.0, parse_time("2006-04-02T01:59:59", -1, CHI), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1143964800.0, parse_time("2006-04-02T03:00:00", -1, CHI), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1162103400.0, parse_time("2006-10-29T01:30:00", -1, CHI), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1162108800.0, parse_time("2006-10-29T02:00:00", -1, CHI), 1e-6);
    }
    void offsets() {
        CPPUNIT_ASSERT_EQUAL(-21600L, utc_offset(parse_time("2026-03-08T07:59:59Z"), CHI));
        CPPUNIT_ASSERT_EQUAL(-18000L, utc_offset(parse_time("2026-03-08T08:00:00Z"), CHI));
        CPPUNIT_ASSERT_EQUAL(-18000L, utc_offset(parse_time("2026-11-01T06:59:59Z"), CHI));
        CPPUNIT_ASSERT_EQUAL(-21600L, utc_offset(parse_time("2026-11-01T07:00:00Z"), CHI));
        CPPUNIT_ASSERT_EQUAL(0L, utc_offset(1796934686.0, UTCZ));
        CPPUNIT_ASSERT_EQUAL(-21600L, utc_offset(parse_time("1960-07-01T12:00:00Z"), CHI));  // no DST
    }
    void today_yesterday() {
        const double ref = 1796934686.0;  // 2026-12-10 14:31:26 CST
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796882400.0, parse_time("today", ref, CHI), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796796000.0, parse_time("yesterday", ref, CHI), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796860800.0, parse_time("today", ref, UTCZ), 1e-6);
        // across DST changes
        double r = parse_time("2026-03-08T12:00:00", -1, CHI);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1772949600.0, parse_time("today", r, CHI), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1772863200.0, parse_time("yesterday", r, CHI), 1e-6);
        r = parse_time("2026-11-01T00:30:00", -1, CHI);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1793509200.0, parse_time("today", r, CHI), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1793422800.0, parse_time("yesterday", r, CHI), 1e-6);
    }
    void durations() {
        CPPUNIT_ASSERT_DOUBLES_EQUAL(5400.0, parse_duration("1h30m"), 1e-9);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(90.0, parse_duration("90"), 1e-9);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1209600.0, parse_duration("2 weeks"), 1e-9);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(150.0, parse_duration("2min 30sec"), 1e-9);
        CPPUNIT_ASSERT_THROW(parse_duration("5 parsecs"), ParseError);
        CPPUNIT_ASSERT_THROW(parse_duration("h"), ParseError);
    }
    void zone_names_and_env() {
        CPPUNIT_ASSERT(naive_zone_from_string("UTC") == UTCZ);
        CPPUNIT_ASSERT(naive_zone_from_string("utc") == UTCZ);
        CPPUNIT_ASSERT(naive_zone_from_string("America/Chicago") == CHI);
        CPPUNIT_ASSERT(naive_zone_from_string("US/Central") == CHI);
        CPPUNIT_ASSERT_THROW(naive_zone_from_string("local"), ParseError);
        CPPUNIT_ASSERT_THROW(naive_zone_from_string("Europe/Zurich"), ParseError);
        CPPUNIT_ASSERT_EQUAL(std::string("America/Chicago"), naive_zone_name(CHI));
        const char* old = std::getenv("IFBEAM_NAIVE_TZ");
        std::string saved = old ? old : "";
        set_env("IFBEAM_NAIVE_TZ", nullptr);
        CPPUNIT_ASSERT(default_naive_zone() == CHI);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934686.151, parse_time("2026-12-10T14:31:26.151"), 1e-6);
        set_env("IFBEAM_NAIVE_TZ", "UTC");
        CPPUNIT_ASSERT(default_naive_zone() == UTCZ);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934686.151, parse_time("2026-12-10T20:31:26.151"), 1e-6);
        CPPUNIT_ASSERT(options_from_env().naive_zone == UTCZ);
        set_env("IFBEAM_NAIVE_TZ", "Mars/Olympus");
        CPPUNIT_ASSERT_THROW(default_naive_zone(), ParseError);
        CPPUNIT_ASSERT_THROW(options_from_env(), ParseError);
        set_env("IFBEAM_NAIVE_TZ", old ? saved.c_str() : nullptr);
    }
};
CPPUNIT_TEST_SUITE_REGISTRATION(TimeTest);
