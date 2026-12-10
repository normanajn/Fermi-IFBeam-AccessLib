// Client for the public IFBeam data API (docs/API.md §3-4).
#ifndef IFBEAM_CLIENT_HPP
#define IFBEAM_CLIENT_HPP
#include <map>
#include <memory>
#include <string>
#include <vector>
#include "ifbeam/export.h"
#include "ifbeam/errors.hpp"
#include "ifbeam/measurement.hpp"
#include "ifbeam/timeutil.hpp"
#include "ifbeam/transport.hpp"

namespace fermi { namespace ifbeam {

IFBEAM_API std::vector<std::string> default_base_urls();

struct IFBEAM_API ClientOptions {
    std::vector<std::string> base_urls = default_base_urls(); // ordered failover
    double timeout_seconds = 60.0;
    int retries = 2;                       // extra attempts per host on transport errors / 502-504
    std::string user_agent = "fermi-ifbeam-accesslib/" IFBEAM_VERSION_STRING;
    double variable_chunk_seconds = 3600.0;
    double bundle_chunk_seconds = 300.0;
    std::string ca_bundle;                 // optional CA file for libcurl
    bool verify_tls = true;
    NaiveZone naive_zone = NaiveZone::AmericaChicago;  // zone of offset-less ISO times
};

// Options seeded from the environment: IFBEAM_URL (comma-separated list),
// IFBEAM_TIMEOUT, IFBEAM_RETRIES, IFBEAM_CA_BUNDLE, IFBEAM_NAIVE_TZ.
IFBEAM_API ClientOptions options_from_env(ClientOptions base = ClientOptions());

class IFBEAM_API Client {
public:
    explicit Client(ClientOptions opts = ClientOptions(),
                    std::shared_ptr<Transport> transport = nullptr);

    const ClientOptions& options() const { return opts_; }

    // Sample nearest to t (default: latest). Uses f=xml because f=csv is a server 500.
    // Throws IFBeamError when the server returns no sample.
    Measurement get_variable(const std::string& var, const std::string& event,
                             const std::string& t = "") const;

    // All samples in (t0, t1], chunked; f=csv. "E:X[2]" selects element 2 of "E:X[]".
    Dataset get_variable_series(const std::string& var, const std::string& event,
                                const std::string& t0, const std::string& t1,
                                double chunk_seconds = 0.0) const;

    // Time string -> epoch seconds with this client's naive zone.
    double resolve_time(const std::string& t, double reference = -1.0) const {
        return parse_time(t, reference, opts_.naive_zone);
    }

    // Bundle snapshot nearest t (default latest).
    Dataset get_bundle(const std::string& bundle, const std::string& t = "") const;

    // Bundle samples in (t0, t1], chunked.
    Dataset get_bundle_series(const std::string& bundle, const std::string& t0,
                              const std::string& t1, double chunk_seconds = 0.0) const;

    // Every device read on `event` at the snapshot nearest t (default latest).
    Dataset get_event_snapshot(const std::string& event, const std::string& t = "") const;

    // Clock (epoch ms) of the newest stored event.
    long long last_event_time(const std::string& event) const;

    // GET {base}/{path}?{params}; returns the body of the first host that answers 200.
    std::string raw_get(const std::string& path,
                        const std::vector<std::pair<std::string, std::string>>& params) const;

private:
    Dataset series_(const std::vector<std::pair<std::string, std::string>>& fixed,
                    double t0, double t1, double chunk) const;
    ClientOptions opts_;
    std::shared_ptr<Transport> transport_;
};

// Split "E:X[3]" into ("E:X[]", 3); returns -1 when no element index is given.
IFBEAM_API int split_element(const std::string& var, std::string& request_name);

}} // namespace fermi::ifbeam
#endif
