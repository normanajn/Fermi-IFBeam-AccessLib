#ifndef IFBEAM_TEST_SUPPORT_HPP
#define IFBEAM_TEST_SUPPORT_HPP
#include <fstream>
#include <functional>
#include <sstream>
#include <string>
#include <vector>
#include "ifbeam/ifbeam.hpp"

#ifndef IFBEAM_FIXTURE_DIR
#error "IFBEAM_FIXTURE_DIR must be defined"
#endif

inline std::string fixture(const std::string& name) {
    std::ifstream in(std::string(IFBEAM_FIXTURE_DIR) + "/" + name, std::ios::binary);
    if (!in) throw std::runtime_error("missing fixture " + name);
    std::ostringstream ss;
    ss << in.rdbuf();
    return ss.str();
}

// Transport that answers from a user-supplied function and records every URL.
class FakeTransport : public fermi::ifbeam::Transport {
public:
    using Handler = std::function<fermi::ifbeam::HttpResponse(const std::string&)>;
    explicit FakeTransport(Handler h) : h_(std::move(h)) {}
    fermi::ifbeam::HttpResponse get(const std::string& url, double, const std::string&) override {
        urls.push_back(url);
        return h_(url);
    }
    std::vector<std::string> urls;
private:
    Handler h_;
};
#endif
