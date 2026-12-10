// HTTP transport abstraction; the default implementation uses libcurl.
// Inject a different Transport into Client for tests or custom TLS setups.
#ifndef IFBEAM_TRANSPORT_HPP
#define IFBEAM_TRANSPORT_HPP
#include <memory>
#include <string>
#include "ifbeam/export.h"

namespace fermi { namespace ifbeam {

struct HttpResponse {
    long status = 0;
    std::string body;
};

class IFBEAM_API Transport {
public:
    virtual ~Transport() = default;
    // Perform a GET. Throw TransportError on a network-level failure;
    // return any HTTP status (including errors) normally.
    virtual HttpResponse get(const std::string& url, double timeout_seconds,
                             const std::string& user_agent) = 0;
};

IFBEAM_API std::shared_ptr<Transport> make_curl_transport(const std::string& ca_bundle = "",
                                                          bool verify_tls = true);

}} // namespace fermi::ifbeam
#endif
