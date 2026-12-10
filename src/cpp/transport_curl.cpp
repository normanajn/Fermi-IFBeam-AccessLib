#include "ifbeam/transport.hpp"
#include "ifbeam/errors.hpp"

#include <curl/curl.h>
#include <mutex>

namespace fermi { namespace ifbeam {

namespace {
std::once_flag g_curl_once;

size_t write_cb(char* ptr, size_t size, size_t nmemb, void* userdata) {
    static_cast<std::string*>(userdata)->append(ptr, size * nmemb);
    return size * nmemb;
}

class CurlTransport : public Transport {
public:
    CurlTransport(std::string ca, bool verify) : ca_(std::move(ca)), verify_(verify) {
        std::call_once(g_curl_once, [] { curl_global_init(CURL_GLOBAL_DEFAULT); });
    }
    HttpResponse get(const std::string& url, double timeout, const std::string& ua) override {
        CURL* h = curl_easy_init();
        if (!h) throw TransportError("curl_easy_init failed");
        HttpResponse r;
        char err[CURL_ERROR_SIZE] = {0};
        curl_easy_setopt(h, CURLOPT_URL, url.c_str());
        curl_easy_setopt(h, CURLOPT_WRITEFUNCTION, write_cb);
        curl_easy_setopt(h, CURLOPT_WRITEDATA, &r.body);
        curl_easy_setopt(h, CURLOPT_FOLLOWLOCATION, 1L);
        curl_easy_setopt(h, CURLOPT_MAXREDIRS, 5L);
        curl_easy_setopt(h, CURLOPT_TIMEOUT_MS, static_cast<long>(timeout * 1000));
        curl_easy_setopt(h, CURLOPT_CONNECTTIMEOUT_MS, static_cast<long>(timeout < 15 ? timeout * 1000 : 15000));
        curl_easy_setopt(h, CURLOPT_USERAGENT, ua.c_str());
        curl_easy_setopt(h, CURLOPT_ACCEPT_ENCODING, "");  // gzip/deflate if offered
        curl_easy_setopt(h, CURLOPT_NOSIGNAL, 1L);
        curl_easy_setopt(h, CURLOPT_ERRORBUFFER, err);
        if (!ca_.empty()) curl_easy_setopt(h, CURLOPT_CAINFO, ca_.c_str());
        if (!verify_) {
            curl_easy_setopt(h, CURLOPT_SSL_VERIFYPEER, 0L);
            curl_easy_setopt(h, CURLOPT_SSL_VERIFYHOST, 0L);
        }
        CURLcode rc = curl_easy_perform(h);
        if (rc != CURLE_OK) {
            std::string msg = std::string(curl_easy_strerror(rc)) + (err[0] ? std::string(": ") + err : "");
            curl_easy_cleanup(h);
            throw TransportError(msg + " (" + url + ")");
        }
        curl_easy_getinfo(h, CURLINFO_RESPONSE_CODE, &r.status);
        curl_easy_cleanup(h);
        return r;
    }
private:
    std::string ca_;
    bool verify_;
};
}  // namespace

std::shared_ptr<Transport> make_curl_transport(const std::string& ca, bool verify) {
    return std::make_shared<CurlTransport>(ca, verify);
}

}} // namespace fermi::ifbeam
