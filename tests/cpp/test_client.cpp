#include <cppunit/extensions/HelperMacros.h>
#include <cmath>
#include "test_support.hpp"

using namespace fermi::ifbeam;

namespace {
bool has(const std::string& s, const std::string& sub) { return s.find(sub) != std::string::npos; }
ClientOptions two_hosts() {
    ClientOptions o;
    o.base_urls = {"https://a.example/ifbeam/", "https://b.example/ifbeam"};
    o.retries = 1;
    return o;
}
}

class ClientTest : public CppUnit::TestFixture {
    CPPUNIT_TEST_SUITE(ClientTest);
    CPPUNIT_TEST(single_uses_xml);
    CPPUNIT_TEST(naive_zone_option);
    CPPUNIT_TEST(element_selection);
    CPPUNIT_TEST(failover);
    CPPUNIT_TEST(retry_on_503);
    CPPUNIT_TEST(not_found);
    CPPUNIT_TEST(http_error_no_failover);
    CPPUNIT_TEST(chunking_and_dedup);
    CPPUNIT_TEST(bundle_and_event);
    CPPUNIT_TEST(split);
    CPPUNIT_TEST_SUITE_END();
public:
    void single_uses_xml() {
        auto t = std::make_shared<FakeTransport>([](const std::string&) { return HttpResponse{200, fixture("var_single.xml")}; });
        Client c(two_hosts(), t);
        Measurement m = c.get_variable("E:TOR101", "e,a9", "1796934686");
        CPPUNIT_ASSERT_EQUAL(size_t(1), t->urls.size());
        const std::string& u = t->urls[0];
        CPPUNIT_ASSERT(has(u, "https://a.example/ifbeam/data/data?v=E%3ATOR101&e=e%2Ca9&t=1796934686.000&f=xml"));
        CPPUNIT_ASSERT_DOUBLES_EQUAL(46.636009975337515, m.value(), 1e-12);
    }
    void naive_zone_option() {
        auto t = std::make_shared<FakeTransport>([](const std::string&) { return HttpResponse{200, fixture("var_single.xml")}; });
        ClientOptions o = two_hosts();
        Client chi(o, t);  // default America/Chicago
        chi.get_variable("E:TOR101", "e,a9", "2026-12-10T14:31:26");
        CPPUNIT_ASSERT(has(t->urls.back(), "t=1796934686.000"));
        o.naive_zone = NaiveZone::UTC;
        Client utc(o, t);
        utc.get_variable("E:TOR101", "e,a9", "2026-12-10T20:31:26");
        CPPUNIT_ASSERT(has(t->urls.back(), "t=1796934686.000"));
    }
    void element_selection() {
        auto t = std::make_shared<FakeTransport>([](const std::string&) { return HttpResponse{200, fixture("vec_interval.csv")}; });
        Client c(two_hosts(), t);
        Dataset d = c.get_variable_series("E:HIBTGT[2]", "e,a9", "1796934686", "1796934691");
        CPPUNIT_ASSERT(has(t->urls[0], "v=E%3AHIBTGT%5B%5D"));
        CPPUNIT_ASSERT_EQUAL(size_t(5), d.size());
        CPPUNIT_ASSERT_EQUAL(std::string("E:HIBTGT[2]"), d[0].name);
        CPPUNIT_ASSERT_EQUAL(size_t(1), d[0].values.size());
        CPPUNIT_ASSERT_DOUBLES_EQUAL(8820.76171875, d[0].values[0], 1e-9);
    }
    void failover() {
        auto t = std::make_shared<FakeTransport>([](const std::string& u) -> HttpResponse {
            if (has(u, "a.example")) throw TransportError("connection refused");
            return HttpResponse{200, fixture("last_event_time.json")};
        });
        Client c(two_hosts(), t);
        CPPUNIT_ASSERT_EQUAL(1796938418478LL, c.last_event_time("e,a9"));  // ms from "time"
        CPPUNIT_ASSERT_EQUAL(size_t(3), t->urls.size());  // a, a (retry), b
        CPPUNIT_ASSERT(has(t->urls[2], "b.example/ifbeam/data/last_event_time?event=e%2Ca9"));
    }
    void retry_on_503() {
        int n = 0;
        auto t = std::make_shared<FakeTransport>([&n](const std::string&) {
            return ++n == 1 ? HttpResponse{503, "busy"} : HttpResponse{200, fixture("last_event_time.json")};
        });
        Client c(two_hosts(), t);
        c.last_event_time("e,a9");
        CPPUNIT_ASSERT_EQUAL(2, n);
        CPPUNIT_ASSERT(has(t->urls[1], "a.example"));
    }
    void not_found() {
        auto t = std::make_shared<FakeTransport>([](const std::string&) { return HttpResponse{400, "Bundle not found"}; });
        Client c(two_hosts(), t);
        CPPUNIT_ASSERT_THROW(c.get_bundle("NOPE"), NotFound);
        CPPUNIT_ASSERT_EQUAL(size_t(1), t->urls.size());
    }
    void http_error_no_failover() {
        auto t = std::make_shared<FakeTransport>([](const std::string&) { return HttpResponse{500, "<html>500</html>"}; });
        Client c(two_hosts(), t);
        try {
            c.get_variable("E:TOR101", "e,a9");
            CPPUNIT_FAIL("expected HTTPError");
        } catch (const NotFound&) {
            CPPUNIT_FAIL("500 is not NotFound");
        } catch (const HTTPError& e) {
            CPPUNIT_ASSERT_EQUAL(500L, e.status());
        }
        CPPUNIT_ASSERT_EQUAL(size_t(1), t->urls.size());
    }
    void chunking_and_dedup() {
        auto t = std::make_shared<FakeTransport>([](const std::string&) { return HttpResponse{200, fixture("var_interval.csv")}; });
        Client c(two_hosts(), t);
        Dataset d = c.get_variable_series("E:TOR101", "e,a9", "1796934686", "1796934696", 3.0);
        CPPUNIT_ASSERT_EQUAL(size_t(4), t->urls.size());  // 3+3+3+1 s
        CPPUNIT_ASSERT(has(t->urls[0], "t0=1796934686.000&t1=1796934689.000&f=csv"));
        CPPUNIT_ASSERT(has(t->urls[3], "t0=1796934695.000&t1=1796934696.000"));
        CPPUNIT_ASSERT_EQUAL(size_t(10), d.size());  // identical chunks collapse
        CPPUNIT_ASSERT_EQUAL(size_t(0), c.get_variable_series("E:TOR101", "e,a9", "10", "5").size());
    }
    void bundle_and_event() {
        auto t = std::make_shared<FakeTransport>([](const std::string& u) {
            if (has(u, "b=NuMI_Muon")) return HttpResponse{200, fixture("bundle_snapshot.csv")};
            return HttpResponse{200, fixture("event_snapshot.csv")};
        });
        Client c(two_hosts(), t);
        CPPUNIT_ASSERT_EQUAL(size_t(16), c.get_bundle("NuMI_Muon").size());
        CPPUNIT_ASSERT(has(t->urls[0], "b=NuMI_Muon&f=csv"));
        Dataset e = c.get_event_snapshot("e,a9", "1796934686");
        CPPUNIT_ASSERT_EQUAL(std::string("e,a9"), e[0].event);
        CPPUNIT_ASSERT(has(t->urls[1], "e=e%2Ca9&t=1796934686.000&f=csv"));
    }
    void split() {
        std::string r;
        CPPUNIT_ASSERT_EQUAL(3, split_element("E:X[3]", r));
        CPPUNIT_ASSERT_EQUAL(std::string("E:X[]"), r);
        CPPUNIT_ASSERT_EQUAL(-1, split_element("E:X[]", r));
        CPPUNIT_ASSERT_EQUAL(-1, split_element("E:TOR101", r));
        CPPUNIT_ASSERT_EQUAL(std::string("E:TOR101"), r);
        CPPUNIT_ASSERT_THROW(split_element("E:X[a]", r), IFBeamError);
    }
};
CPPUNIT_TEST_SUITE_REGISTRATION(ClientTest);
