#include <cppunit/extensions/HelperMacros.h>
#include <cmath>
#include <cstdlib>
#include "test_support.hpp"

using namespace fermi::ifbeam;

namespace {
const double T = 1796934686.151;  // first event in fixtures/bundle_interval.csv

double query_time(const std::string& u, const std::string& key) {
    size_t p = u.find(key + "=");
    return p == std::string::npos ? 0.0 : std::atof(u.c_str() + p + key.size() + 1);
}

// Serves fixtures/bundle_interval.csv only to requests whose (t0, t1] covers it,
// like the real server does.
std::shared_ptr<Client> fake_client(std::shared_ptr<FakeTransport>* out = nullptr) {
    auto t = std::make_shared<FakeTransport>([](const std::string& u) {
        const bool covers = query_time(u, "t0") < T + 3.3 && query_time(u, "t1") >= T;
        if (u.find("b=NuMI_Muon") != std::string::npos && covers)
            return HttpResponse{200, fixture("bundle_interval.csv")};
        return HttpResponse{200, std::string("timestamp,name,units,value(s)\n")};
    });
    if (out) *out = t;
    ClientOptions o;
    o.base_urls = {"https://fake/ifbeam"};
    return std::make_shared<Client>(o, t);
}
}

class BeamFolderTest : public CppUnit::TestFixture {
    CPPUNIT_TEST_SUITE(BeamFolderTest);
    CPPUNIT_TEST(cache_window);
    CPPUNIT_TEST(named_values);
    CPPUNIT_TEST(legacy_varargs);
    CPPUNIT_TEST(vector);
    CPPUNIT_TEST(not_found);
    CPPUNIT_TEST(lists);
    CPPUNIT_TEST(empty_throws);
    CPPUNIT_TEST(scanner);
    CPPUNIT_TEST_SUITE_END();
public:
    void cache_window() {
        std::shared_ptr<FakeTransport> t;
        BeamFolder bf("NuMI_Muon", "", 1200, fake_client(&t));
        bf.fill_cache(T);
        // width 1200 -> 900 s rounding: [floor(T/900)*900, ceil((T+1200)/900)*900]
        CPPUNIT_ASSERT_DOUBLES_EQUAL(std::floor(T / 900) * 900, bf.cache_start(), 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(std::ceil((T + 1200) / 900) * 900, bf.cache_end(), 1e-6);
        size_t n = t->urls.size();
        CPPUNIT_ASSERT(n >= 4);  // bundle chunk 300 s
        bf.fill_cache(T + 1);    // already cached
        CPPUNIT_ASSERT_EQUAL(n, t->urls.size());
        CPPUNIT_ASSERT_EQUAL(size_t(64), bf.cache().size());
    }
    void named_values() {
        BeamFolder bf("NuMI_Muon", "", 1200, fake_client());
        std::vector<double> times;
        auto v = bf.get_named_values(T, "E:TRTGTD@, E:HPTGT[1], E:MM1GPR", &times);
        CPPUNIT_ASSERT_EQUAL(size_t(3), v.size());
        CPPUNIT_ASSERT_DOUBLES_EQUAL(47.033327896147924, v[0], 1e-12);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(0.25797128677368164, v[1], 1e-12);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(796.90625, v[2], 1e-9);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934686.150, times[0], 1e-6);
        CPPUNIT_ASSERT(std::isnan(times[1]));
    }
    void legacy_varargs() {
        BeamFolder bf("NuMI_Muon", "", 1200, fake_client());
        double trtgtd = 0, t1 = 0, hp1 = 0;
        bf.GetNamedData(T + 0.05, "E:TRTGTD@,E:HPTGT[1]", &trtgtd, &t1, &hp1);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(47.033327896147924, trtgtd, 1e-12);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(1796934686.150, t1, 1e-6);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(0.25797128677368164, hp1, 1e-12);
    }
    void vector() {
        BeamFolder bf("NuMI_Muon", "", 1200, fake_client());
        double at = 0;
        auto v = bf.GetNamedVector(T, "E:HPTGT[]", &at);
        CPPUNIT_ASSERT(v.size() > 2);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(0.7092210054397583, v[0], 1e-12);
        CPPUNIT_ASSERT_DOUBLES_EQUAL(T, at, 1e-6);
        auto w = bf.get_named_vector(T, "E:HPTGT");  // "[]" added automatically
        CPPUNIT_ASSERT_EQUAL(v.size(), w.size());
    }
    void not_found() {
        BeamFolder bf("NuMI_Muon", "", 1200, fake_client());
        CPPUNIT_ASSERT_THROW(bf.get_named_values(T, "E:NOSUCH"), IFBeamError);
        // 0.5 s away from every event (events ~1.066 s apart): outside epsilon 0.125
        CPPUNIT_ASSERT_THROW(bf.get_named_values(T + 0.5, "E:TRTGTD"), IFBeamError);
        bf.set_epsilon(0.6);
        CPPUNIT_ASSERT_NO_THROW(bf.get_named_values(T + 0.5, "E:TRTGTD"));
        CPPUNIT_ASSERT_THROW(bf.get_named_values(T, "E:HPTGT[999]"), IFBeamError);
    }
    void lists() {
        BeamFolder bf("NuMI_Muon", "", 1200, fake_client());
        bf.fill_cache(T);
        auto devs = bf.GetDeviceList();
        CPPUNIT_ASSERT_EQUAL(size_t(16), devs.size());
        auto times = bf.GetTimeList("E:TRTGTD");
        CPPUNIT_ASSERT_EQUAL(size_t(4), times.size());
        CPPUNIT_ASSERT(times[0] < times[1]);
    }
    void empty_throws() {
        BeamFolder bf("Other", "", 1200, fake_client());
        CPPUNIT_ASSERT_THROW(bf.fill_cache(T), IFBeamError);
    }
    void scanner() {
        BeamFolderScanner s("NuMI_Muon", T, "", fake_client());
        double t = 0, prev = 0;
        std::string name;
        std::vector<double> vals;
        int n = 0;
        while (n < 64 && s.NextDataRow(t, name, vals)) {
            CPPUNIT_ASSERT(t >= prev);
            CPPUNIT_ASSERT(!vals.empty());
            prev = t;
            ++n;
        }
        CPPUNIT_ASSERT_EQUAL(64, n);
        // the next window is empty; the scanner walks forward to "now" and stops
        CPPUNIT_ASSERT(!s.next_row(t, name, vals));
    }
};
CPPUNIT_TEST_SUITE_REGISTRATION(BeamFolderTest);
