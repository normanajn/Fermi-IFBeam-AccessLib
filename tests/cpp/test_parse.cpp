#include <cppunit/extensions/HelperMacros.h>
#include "test_support.hpp"

using namespace fermi::ifbeam;

class ParseTest : public CppUnit::TestFixture {
    CPPUNIT_TEST_SUITE(ParseTest);
    CPPUNIT_TEST(csv_split);
    CPPUNIT_TEST(schemas);
    CPPUNIT_TEST(variable_csv);
    CPPUNIT_TEST(vector_csv);
    CPPUNIT_TEST(bundle_csv);
    CPPUNIT_TEST(event_csv);
    CPPUNIT_TEST(empty_csv);
    CPPUNIT_TEST(bad_csv);
    CPPUNIT_TEST(xml);
    CPPUNIT_TEST(json);
    CPPUNIT_TEST(json_binned);
    CPPUNIT_TEST(last_event);
    CPPUNIT_TEST(encode);
    CPPUNIT_TEST_SUITE_END();
public:
    void csv_split() {
        auto f = split_csv_line("\"e,a9\",E:TOR101,1796934686151,E12,46.6\r");
        CPPUNIT_ASSERT_EQUAL(size_t(5), f.size());
        CPPUNIT_ASSERT_EQUAL(std::string("e,a9"), f[0]);
        CPPUNIT_ASSERT_EQUAL(std::string("46.6"), f[4]);
    }
    void schemas() {
        CPPUNIT_ASSERT(detect_csv_schema("Event,Variable,Clock,Units,Value(s)") == CsvSchema::Variable);
        CPPUNIT_ASSERT(detect_csv_schema("Name,Time,Clock,Units,Value(s)") == CsvSchema::BundleSnapshot);
        CPPUNIT_ASSERT(detect_csv_schema("timestamp,name,units,value(s)") == CsvSchema::BundleInterval);
        CPPUNIT_ASSERT(detect_csv_schema("name,clock,units,value(s)") == CsvSchema::EventSnapshot);
        CPPUNIT_ASSERT(detect_csv_schema("<html>") == CsvSchema::Unknown);
    }
    void variable_csv() {
        Dataset d = parse_csv(fixture("var_interval.csv"));
        CPPUNIT_ASSERT_EQUAL(size_t(10), d.size());
        CPPUNIT_ASSERT_EQUAL(std::string("e,a9"), d[0].event);
        CPPUNIT_ASSERT_EQUAL(std::string("E:TOR101"), d[0].name);
        CPPUNIT_ASSERT_EQUAL(std::string("E12"), d[0].units);
        CPPUNIT_ASSERT_EQUAL(1796934686151LL, static_cast<long long>(d[0].clock_ms));
        CPPUNIT_ASSERT_DOUBLES_EQUAL(46.636009975337515, d[0].value(), 1e-12);
        CPPUNIT_ASSERT(!d[0].is_vector());
    }
    void vector_csv() {
        Dataset d = parse_csv(fixture("vec_interval.csv"));
        CPPUNIT_ASSERT_EQUAL(size_t(5), d.size());
        CPPUNIT_ASSERT_EQUAL(std::string("E:HIBTGT[]"), d[0].name);
        CPPUNIT_ASSERT(d[0].is_vector());
        CPPUNIT_ASSERT_EQUAL(size_t(7), d[0].values.size());
        CPPUNIT_ASSERT_DOUBLES_EQUAL(8957.474609375, d[0].values[0], 1e-9);
    }
    void bundle_csv() {
        Dataset s = parse_csv(fixture("bundle_snapshot.csv"));
        CPPUNIT_ASSERT_EQUAL(size_t(16), s.size());
        CPPUNIT_ASSERT_EQUAL(std::string(""), s[0].event);
        CPPUNIT_ASSERT_EQUAL(std::string("E:MM1GPR"), s[0].name);
        CPPUNIT_ASSERT_EQUAL(1796934686150LL, static_cast<long long>(s[0].clock_ms));
        Dataset i = parse_csv(fixture("bundle_interval.csv"));
        CPPUNIT_ASSERT_EQUAL(size_t(64), i.size());
        CPPUNIT_ASSERT_EQUAL(std::string("TORR"), i[0].units);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(796.90625, i[0].value(), 1e-9);
    }
    void event_csv() {
        Dataset d = parse_csv(fixture("event_snapshot.csv"));
        CPPUNIT_ASSERT_EQUAL(size_t(576), d.size());
        CPPUNIT_ASSERT_EQUAL(std::string("E:BAFT1"), d[0].name);
        CPPUNIT_ASSERT_EQUAL(std::string("degC"), d[0].units);
    }
    void empty_csv() {
        CPPUNIT_ASSERT_EQUAL(size_t(0), parse_csv(fixture("empty_interval.csv")).size());
        CPPUNIT_ASSERT_EQUAL(size_t(0), parse_csv("").size());
    }
    void bad_csv() { CPPUNIT_ASSERT_THROW(parse_csv("<!doctype html><title>500</title>"), ParseError); }
    void xml() {
        Dataset one = parse_xml(fixture("var_single.xml"));
        CPPUNIT_ASSERT_EQUAL(size_t(1), one.size());
        CPPUNIT_ASSERT_EQUAL(std::string("E:TOR101"), one[0].name);
        CPPUNIT_ASSERT_EQUAL(std::string("e,a9"), one[0].event);
        CPPUNIT_ASSERT_EQUAL(1796934686151LL, static_cast<long long>(one[0].clock_ms));
        CPPUNIT_ASSERT_DOUBLES_EQUAL(46.636009975337515, one[0].value(), 1e-12);
        Dataset many = parse_xml(fixture("var_interval.xml"));
        CPPUNIT_ASSERT_EQUAL(size_t(10), many.size());
        Dataset vec = parse_xml(fixture("vec_interval.xml"));
        CPPUNIT_ASSERT_EQUAL(size_t(7), vec[0].values.size());
        CPPUNIT_ASSERT_EQUAL(std::string("sum"), vec[0].units);
    }
    void json() {
        Dataset j = parse_json(fixture("var_interval.json"));
        Dataset c = parse_csv(fixture("var_interval.csv"));
        CPPUNIT_ASSERT_EQUAL(c.size(), j.size());
        for (size_t k = 0; k < c.size(); ++k) {
            CPPUNIT_ASSERT_EQUAL(static_cast<long long>(c[k].clock_ms), static_cast<long long>(j[k].clock_ms));
            CPPUNIT_ASSERT_DOUBLES_EQUAL(c[k].value(), j[k].value(), 1e-9);
        }
        Dataset v = parse_json(fixture("vec_single.json"));
        CPPUNIT_ASSERT_EQUAL(size_t(7), v[0].values.size());
    }
    void json_binned() {
        Dataset b = parse_json(fixture("var_interval_binned.json"));
        CPPUNIT_ASSERT_EQUAL(size_t(6), b.size());
        // clock is reported in seconds; "time" keeps the .100 fraction
        CPPUNIT_ASSERT_EQUAL(1796931386100LL, static_cast<long long>(b[0].clock_ms));
    }
    void last_event() {
        CPPUNIT_ASSERT_EQUAL(1796938418478LL, parse_last_event_time(fixture("last_event_time.json")));  // ms from "time"
    }
    void encode() {
        CPPUNIT_ASSERT_EQUAL(std::string("E%3AHIBTGT%5B%5D"), url_encode("E:HIBTGT[]"));
        CPPUNIT_ASSERT_EQUAL(std::string("e%2Ca9"), url_encode("e,a9"));
    }
};
CPPUNIT_TEST_SUITE_REGISTRATION(ParseTest);
