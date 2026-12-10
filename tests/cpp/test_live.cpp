// Live checks against the real server; enabled only with IFBEAM_LIVE=1.
#include <cppunit/extensions/HelperMacros.h>
#include <cstdlib>
#include <iostream>
#include "test_support.hpp"
#include "ifbeam/ifbeam_c.h"

using namespace fermi::ifbeam;

class LiveTest : public CppUnit::TestFixture {
    CPPUNIT_TEST_SUITE(LiveTest);
    CPPUNIT_TEST(live);
    CPPUNIT_TEST_SUITE_END();
public:
    void live() {
        const char* on = std::getenv("IFBEAM_LIVE");
        if (!on || std::string(on) != "1") {
            std::cout << " [skipped: set IFBEAM_LIVE=1]";
            return;
        }
        Client c(options_from_env());
        const double T = 1796934686.0;  // 2026-12-10T20:31:26Z, NuMI running
        Measurement m = c.get_variable("E:TOR101", "e,a9", format_epoch(T));
        CPPUNIT_ASSERT_EQUAL(1796934686151LL, static_cast<long long>(m.clock_ms));
        Dataset s = c.get_variable_series("E:TOR101", "e,a9", format_epoch(T), format_epoch(T + 10), 4.0);
        CPPUNIT_ASSERT_EQUAL(size_t(10), s.size());  // matches fixtures/var_interval.csv
        Dataset v = c.get_variable_series("E:HIBTGT[3]", "e,a9", format_epoch(T), format_epoch(T + 5));
        CPPUNIT_ASSERT(!v.empty());
        Dataset b = c.get_bundle_series("NuMI_Muon", format_epoch(T), format_epoch(T + 3));
        CPPUNIT_ASSERT_EQUAL(size_t(64), b.size());
        CPPUNIT_ASSERT(c.get_event_snapshot("e,a9", format_epoch(T)).size() > 100);
        CPPUNIT_ASSERT(c.last_event_time("e,a9") > 1796934686000LL);
        CPPUNIT_ASSERT_THROW(c.get_bundle("NOPE_BUNDLE_XYZ"), NotFound);
        // Naive ISO: our America/Chicago reading must match the server's own.
        Client chi = [] { ClientOptions o = options_from_env(); o.naive_zone = NaiveZone::AmericaChicago; return Client(o); }();
        Dataset server_side = parse_xml(chi.raw_get("data/data",
            {{"v", "E:TOR101"}, {"e", "e,a9"}, {"t", "2026-12-10T10:00:00"}, {"f", "xml"}}));
        CPPUNIT_ASSERT_EQUAL(size_t(1), server_side.size());
        CPPUNIT_ASSERT_EQUAL(static_cast<long long>(server_side[0].clock_ms),
                             static_cast<long long>(chi.get_variable("E:TOR101", "e,a9", "2026-12-10T10:00:00").clock_ms));
        BeamFolder bf("NuMI_Muon");
        double tr = 0, at = 0;
        bf.GetNamedData(T + 0.151, "E:TRTGTD@", &tr, &at);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(47.033327896147924, tr, 1e-9);
        // C API
        ifb_client* cc = ifb_client_new(nullptr, 30);
        CPPUNIT_ASSERT(cc);
        ifb_dataset* d = ifb_get_variable_series(cc, "E:TOR101", "e,a9", "1796934686", "1796934696");
        CPPUNIT_ASSERT(d);
        CPPUNIT_ASSERT_EQUAL(size_t(10), ifb_dataset_count(d));
        ifb_dataset_free(d);
        CPPUNIT_ASSERT(ifb_get_bundle(cc, "NOPE_BUNDLE_XYZ", nullptr) == nullptr);
        CPPUNIT_ASSERT_EQUAL(400L, ifb_last_http_status());
        ifb_client_free(cc);
    }
};
CPPUNIT_TEST_SUITE_REGISTRATION(LiveTest);
