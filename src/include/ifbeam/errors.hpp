#ifndef IFBEAM_ERRORS_HPP
#define IFBEAM_ERRORS_HPP
#include <stdexcept>
#include <string>
#include "ifbeam/export.h"

namespace fermi { namespace ifbeam {

// Base class of every error thrown by the library.
class IFBEAM_API IFBeamError : public std::runtime_error {
public:
    explicit IFBeamError(const std::string& msg) : std::runtime_error(msg) {}
};

// Transport-level failure (DNS, TLS, timeout) on every configured host.
class IFBEAM_API TransportError : public IFBeamError {
public:
    explicit TransportError(const std::string& msg) : IFBeamError(msg) {}
};

// Non-200 HTTP response.
class IFBEAM_API HTTPError : public IFBeamError {
public:
    HTTPError(long status, std::string body, const std::string& url)
        : IFBeamError("HTTP " + std::to_string(status) + " from " + url + ": " + body.substr(0, 200)),
          status_(status), body_(std::move(body)), url_(url) {}
    long status() const { return status_; }
    const std::string& body() const { return body_; }
    const std::string& url() const { return url_; }
private:
    long status_;
    std::string body_;
    std::string url_;
};

// HTTP 400 "Bundle not found" (or another 400 naming a missing object).
class IFBEAM_API NotFound : public HTTPError {
public:
    NotFound(long status, std::string body, const std::string& url)
        : HTTPError(status, std::move(body), url) {}
};

// Malformed response body or malformed time string.
class IFBEAM_API ParseError : public IFBeamError {
public:
    explicit ParseError(const std::string& msg) : IFBeamError(msg) {}
};

}} // namespace fermi::ifbeam
#endif
